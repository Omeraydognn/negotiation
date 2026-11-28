"""Test configuration.

LEGACY: test modules that still target the OLD mock contract are excluded while the
migration to the real sandbox API (docs/07) is in progress. Each entry is removed in
the step that rewrites it (B: mock sandbox, C: gateway, D: run invariants).
"""
collect_ignore = [
    "test_mock_sandbox.py",   # rewritten in step B
    "test_gateway.py",        # rewritten in step C
    "test_run_invariants.py", # rewritten in step D
]
