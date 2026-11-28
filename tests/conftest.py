"""Test configuration.

LEGACY: test modules that still target the OLD mock contract are excluded while the
migration to the real sandbox API (docs/07) is in progress.
"""
collect_ignore = [
    "test_gateway.py",        # rewritten in step C
    "test_run_invariants.py", # rewritten in step D
]
