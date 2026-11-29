#!/usr/bin/env python3
"""Keeps the live stack up on this Mac: agent worker + Cloudflare quick tunnel + keep-awake.

The Vercel dashboard (web/) is only a frontend; it reaches this Mac through the tunnel. This supervisor
makes that link survive the things that broke it before:

* the worker crashes or was never started      -> start it again (reuses a healthy worker already on the port)
* the tunnel process dies                       -> start it again
* the tunnel has no edge connection             -> after ~2 min without one (cloudflared /ready), replace it
* the tunnel URL changes (new quick tunnel)     -> update WORKER_URL on Vercel and redeploy production
* the Mac wants to sleep                        -> caffeinate

Run directly (foreground) or install as a launchd agent with scripts/live_install.sh.
Status: data/live/status.json   Logs: data/live/*.log
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE = ROOT / "data" / "live"
PORT = int(os.getenv("WORKER_PORT", "8787"))
PY = str(ROOT / ".venv" / "bin" / "python")
WEB = ROOT / "web"

CHECK_EVERY = 15            # seconds between checks
PUBLIC_FAILS_TO_REPLACE = 8  # 8 x 15 s = 2 min without a registered edge connection before a new tunnel
METRICS = os.getenv("TUNNEL_METRICS", "127.0.0.1:20241")
URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def log(msg: str) -> None:
    line = f"{now()} {msg}"
    print(line, flush=True)
    with (LIVE / "supervisor.log").open("a") as f:
        f.write(line + "\n")


def healthy(url: str, timeout: float = 8.0) -> bool:
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/health", timeout=timeout) as r:
            return r.status == 200 and b'"ok":true' in r.read().replace(b" ", b"")
    except Exception:
        return False


def find_bin(name: str) -> str | None:
    extra = [str(p) for p in sorted((Path.home() / ".nvm" / "versions" / "node").glob("*/bin"))[-1:]]
    path = os.pathsep.join(extra + ["/opt/homebrew/bin", "/usr/local/bin", os.environ.get("PATH", "")])
    return shutil.which(name, path=path)


def child_env() -> dict:
    env = dict(os.environ)
    extra = [str(p) for p in sorted((Path.home() / ".nvm" / "versions" / "node").glob("*/bin"))[-1:]]
    env["PATH"] = os.pathsep.join(extra + ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", env.get("PATH", "")])
    return env


class Supervisor:
    def __init__(self) -> None:
        LIVE.mkdir(parents=True, exist_ok=True)
        self.worker: subprocess.Popen | None = None
        self.tunnel: subprocess.Popen | None = None
        self.awake: subprocess.Popen | None = None
        self.url: str | None = None
        self.public_fails = 0
        self.synced_url = (LIVE / "vercel_synced_url").read_text().strip() if (LIVE / "vercel_synced_url").exists() else None
        self.last_sync_error: str | None = None
        self.stopping = False

    # ---- worker -------------------------------------------------------------------------------
    def ensure_worker(self) -> bool:
        local = f"http://127.0.0.1:{PORT}"
        if healthy(local, 5):
            return True
        if self.worker and self.worker.poll() is None:
            # ours, but not answering: give it one more round, then restart
            time.sleep(5)
            if healthy(local, 5):
                return True
            log("worker not answering -> restart")
            self.worker.terminate()
            try:
                self.worker.wait(10)
            except subprocess.TimeoutExpired:
                self.worker.kill()
        log("starting worker")
        subprocess.run([PY, "-c", "from gc_agent.server import worker_token; worker_token()"], cwd=ROOT, check=False)
        self.worker = subprocess.Popen(
            [PY, "-m", "uvicorn", "gc_agent.server:app", "--host", "127.0.0.1", "--port", str(PORT)],
            cwd=ROOT, env=child_env(), stdout=(LIVE / "worker.log").open("a"), stderr=subprocess.STDOUT)
        for _ in range(40):
            if healthy(local, 3):
                log("worker up")
                return True
            time.sleep(1)
        log("worker failed to start (see data/live/worker.log)")
        return False

    # ---- tunnel -------------------------------------------------------------------------------
    def start_tunnel(self) -> None:
        cf = find_bin("cloudflared")
        if not cf:
            log("cloudflared not found")
            return
        tlog = LIVE / "tunnel.log"
        tlog.write_text("")
        log("starting tunnel")
        # http2 over TCP: venue/hotel networks often block the default QUIC/UDP edge connection
        self.tunnel = subprocess.Popen(
            [cf, "tunnel", "--no-autoupdate", "--protocol", "http2", "--metrics", METRICS,
             "--url", f"http://127.0.0.1:{PORT}"],
            stdout=tlog.open("a"), stderr=subprocess.STDOUT, env=child_env())
        self.url = None
        for _ in range(60):
            m = URL_RE.search(tlog.read_text(errors="ignore"))
            if m:
                self.url = m.group(0)
                break
            time.sleep(1)
        if not self.url:
            log("tunnel gave no URL -> retry next round")
            self.stop_tunnel()
            return
        (LIVE / "tunnel_url").write_text(self.url + "\n")
        self.public_fails = 0
        log(f"tunnel URL {self.url}")
        for _ in range(30):
            if self.tunnel_ready():
                log("tunnel connected to the Cloudflare edge")
                break
            time.sleep(1)

    def tunnel_ready(self) -> bool:
        # cloudflared's own readiness probe: 200 once at least one edge connection is registered.
        # Deliberately not a public DNS lookup: a stale local DNS cache must never kill a working tunnel.
        try:
            with urllib.request.urlopen(f"http://{METRICS}/ready", timeout=5) as r:
                return r.status == 200
        except Exception:
            return False

    def stop_tunnel(self) -> None:
        if self.tunnel and self.tunnel.poll() is None:
            self.tunnel.terminate()
            try:
                self.tunnel.wait(10)
            except subprocess.TimeoutExpired:
                self.tunnel.kill()
        self.tunnel = None

    def ensure_tunnel(self) -> None:
        if not self.tunnel or self.tunnel.poll() is not None or not self.url:
            if self.tunnel:
                log("tunnel process exited")
            self.start_tunnel()
            return
        if self.tunnel_ready():
            if self.public_fails:
                log("tunnel edge connection back")
            self.public_fails = 0
            return
        self.public_fails += 1
        log(f"tunnel not ready ({self.public_fails}/{PUBLIC_FAILS_TO_REPLACE}) for {self.url}")
        if self.public_fails >= PUBLIC_FAILS_TO_REPLACE:
            log("no edge connection for too long -> new tunnel")
            self.stop_tunnel()
            self.start_tunnel()

    # ---- vercel -------------------------------------------------------------------------------
    def sync_vercel(self) -> None:
        f = LIVE / "vercel_synced_url"
        self.synced_url = f.read_text().strip() if f.exists() else None  # delete the file to force a resync
        if not self.url or self.url == self.synced_url:
            return
        vc = find_bin("vercel")
        if not vc:
            self.last_sync_error = "vercel CLI not found"
            return
        if not (WEB / ".vercel" / "project.json").exists():
            self.last_sync_error = "web/ is not linked to a Vercel project (run: cd web && vercel link)"
            return
        token_file = ROOT / "data" / "vercel_token"
        token = os.getenv("VERCEL_TOKEN") or (token_file.read_text().strip() if token_file.exists() else None)
        auth = ["--token", token] if token else []

        def run(args: list[str], stdin: str | None = None) -> subprocess.CompletedProcess:
            return subprocess.run([vc, *args, *auth], cwd=WEB, input=stdin, text=True, capture_output=True,
                                  timeout=600, env=child_env())

        log(f"syncing WORKER_URL to Vercel: {self.url}")
        run(["env", "rm", "WORKER_URL", "production", "--yes"])
        add = run(["env", "add", "WORKER_URL", "production"], stdin=self.url)
        if add.returncode != 0:
            self.last_sync_error = (add.stderr or add.stdout).strip()[-300:]
            log(f"vercel env add failed: {self.last_sync_error}")
            return
        dep = run(["deploy", "--prod", "--yes"])
        if dep.returncode != 0:
            self.last_sync_error = (dep.stderr or dep.stdout).strip()[-300:]
            log(f"vercel deploy failed: {self.last_sync_error}")
            return
        self.synced_url = self.url
        self.last_sync_error = None
        (LIVE / "vercel_synced_url").write_text(self.url + "\n")
        log("vercel production redeployed with the new WORKER_URL")

    # ---- loop ---------------------------------------------------------------------------------
    def write_status(self, worker_ok: bool) -> None:
        (LIVE / "status.json").write_text(json.dumps({
            "at": now(), "worker_ok": worker_ok, "tunnel_url": self.url,
            "tunnel_public_ok": self.public_fails == 0 and bool(self.url),
            "vercel_synced_url": self.synced_url,
            "vercel_in_sync": bool(self.url) and self.url == self.synced_url,
            "vercel_sync_error": self.last_sync_error,
        }, indent=2))

    def stop(self, *_: object) -> None:
        self.stopping = True

    def run(self) -> None:
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        self.awake = subprocess.Popen(["caffeinate", "-dimsu"])
        log("supervisor started")
        try:
            while not self.stopping:
                ok = self.ensure_worker()
                if ok:
                    self.ensure_tunnel()
                    self.sync_vercel()
                self.write_status(ok)
                for _ in range(CHECK_EVERY):
                    if self.stopping:
                        break
                    time.sleep(1)
        finally:
            log("supervisor stopping")
            self.stop_tunnel()
            for p in (self.worker, self.awake):
                if p and p.poll() is None:
                    p.terminate()


if __name__ == "__main__":
    sys.exit(Supervisor().run())
