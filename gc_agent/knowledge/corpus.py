"""Research corpus: every source, every section, verbatim, with stable ids.

Nothing is summarised away here. Each section becomes a chunk with an id like
`ilk-teklif#07`. Knowledge cards (knowledge/cards/*.json) reference these ids, and the
coverage test proves that every chunk is covered by at least one card or explicitly
marked as context-only with a reason.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path

from gc_agent.config import PROJECT_ROOT

KNOWLEDGE_DIR = PROJECT_ROOT / "knowledge"
CORPUS_PATH = KNOWLEDGE_DIR / "corpus.jsonl"
CARDS_DIR = KNOWLEDGE_DIR / "cards"

# slug -> (path relative to project root, title). Paths are matched after Unicode NFC normalisation
# because macOS stores Turkish file names in NFD.
SOURCES: dict[str, tuple[str, str]] = {
    "ana-rapor": ("research/Pazarlık ve Satışta Ustalaşma  Kanıta Dayalı Kapsamlı Araştırma/pazarlik-ve-satis-arastirmasi.md",
                  "Pazarlık ve Satışta Ustalaşma: Kanıta Dayalı Kapsamlı Araştırma"),
    "deger-odakli": ("research/Değer Odaklı Müzakere Rehberi.md", "Değer Odaklı Müzakere Rehberi"),
    "yazili-kanallar": ("research/Yazılı Kanallarda Pazarlık ve Satış Müzakere Rehberi.md",
                        "Yazılı Kanallarda Pazarlık ve Satış Müzakere Rehberi"),
    "indirim-istemeyen": ("research/İndirim Talep Etmeyen Müşteride Müzakere Rehberi.md",
                          "İndirim Talep Etmeyen Müşteride Müzakere Rehberi"),
    "ilk-teklif": ("research/İlk Teklifi Vermek  Avantajlar, Riskler ve Karar Rehberi.md",
                   "İlk Teklifi Vermek: Avantajlar, Riskler ve Karar Rehberi"),
    "butcem-yok": ("research/Bütçem Yok  İtirazı İçin Üç Paket Simülasyonu.md", "Bütçem Yok İtirazı İçin Üç Paket Simülasyonu"),
    "dusuk-teklif": ("research/Çok Düşük Tekliflerle Baş Etme Kılavuzu.md", "Çok Düşük Tekliflerle Baş Etme Kılavuzu"),
    "oyun-kitabi": ("research/Müzakere Oyun Kitabı ve Karar Matrisi.md", "Müzakere Oyun Kitabı ve Karar Matrisi"),
    "butce-deger": ("knowledge/extracted/butce-itirazini-degere-cevirmek.md",
                    "Bütçe İtirazını Değere Çevirmek (PDF)"),
    "sessizlik": ("knowledge/extracted/sessizlik-karar-matrisi.md", "Sessizlik Karar Matrisi (web aracı)"),
}

_HEADING = re.compile(r"^(#{1,4})\s+(.*\S)\s*$")
MIN_CHUNK_CHARS = 40


@dataclass
class Chunk:
    id: str
    source: str
    title: str
    heading_path: list[str]
    text: str
    sha: str


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def resolve(rel: str) -> Path:
    """Find a file whose NFC-normalised relative path equals `rel`."""
    direct = PROJECT_ROOT / rel
    if direct.exists():
        return direct
    target = _nfc(rel)
    for p in PROJECT_ROOT.rglob("*"):
        if ".venv" in p.parts or ".git" in p.parts:
            continue
        if _nfc(str(p.relative_to(PROJECT_ROOT))) == target:
            return p
    raise FileNotFoundError(rel)


_PAGE = re.compile(r"^<!-- page (\d+) -->$")
_JS_CONST = re.compile(r"^const (\w+)")


def _rewrite_markers(slug: str, text: str) -> str:
    """Turn PDF page markers and JS data blocks into headings so they chunk like markdown."""
    out = []
    for line in text.splitlines():
        m = _PAGE.match(line.strip())
        if m:
            out.append(f"## Sayfa {m.group(1)}")
            continue
        m = _JS_CONST.match(line)
        if slug == "sessizlik" and m:
            out.append("```")
            out.append(f"### Veri: {m.group(1)}")
            out.append("```js")
        out.append(line)
    return "\n".join(out)


def chunk_source(slug: str, text: str) -> list[Chunk]:
    """Split by markdown headings; text before the first heading is its own chunk."""
    lines = _rewrite_markers(slug, _nfc(text)).splitlines()
    chunks: list[Chunk] = []
    path: list[str] = []
    buf: list[str] = []
    title = SOURCES[slug][1]
    in_code = False

    def flush():
        body = "\n".join(buf).strip()
        if len(body) >= MIN_CHUNK_CHARS:
            cid = f"{slug}#{len(chunks) + 1:02d}"
            chunks.append(Chunk(cid, slug, title, list(path), body, hashlib.sha1(body.encode()).hexdigest()[:12]))
        elif chunks and body:
            chunks[-1].text += "\n" + body  # tiny remainder: keep it, attach to previous chunk
        buf.clear()

    for line in lines:
        if line.strip().startswith("```"):
            in_code = not in_code
        m = None if in_code else _HEADING.match(line)
        if m and len(m.group(1)) <= 3:
            flush()
            level = len(m.group(1))
            path[:] = path[: level - 1] + [m.group(2).strip("* ")]
            buf.append(line)
        else:
            buf.append(line)
    flush()
    return chunks


def build_corpus() -> list[Chunk]:
    all_chunks: list[Chunk] = []
    for slug, (rel, _title) in SOURCES.items():
        all_chunks.extend(chunk_source(slug, resolve(rel).read_text(encoding="utf-8", errors="replace")))
    return all_chunks


def write_corpus(chunks: list[Chunk]) -> None:
    KNOWLEDGE_DIR.mkdir(exist_ok=True)
    with CORPUS_PATH.open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(asdict(c), ensure_ascii=False) + "\n")


def load_corpus() -> list[Chunk]:
    return [Chunk(**json.loads(l)) for l in CORPUS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]


def source_char_counts() -> dict[str, int]:
    return {slug: len(_nfc(resolve(rel).read_text(encoding="utf-8", errors="replace")).strip())
            for slug, (rel, _t) in SOURCES.items()}


if __name__ == "__main__":
    cs = build_corpus()
    write_corpus(cs)
    from collections import Counter
    print(len(cs), "chunks", dict(Counter(c.source for c in cs)))
