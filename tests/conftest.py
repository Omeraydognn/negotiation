import os
import tempfile

# Tests must never write into the real shared experience pool (data/experience_pool.db).
os.environ.setdefault("GC_POOL_PATH", os.path.join(tempfile.mkdtemp(prefix="gc_pool_test_"), "pool.db"))
