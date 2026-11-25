"""Process-wide test setup. Runs before any test module is imported."""

import os

# torch (FinBERT tests) and LightGBM each ship their own OpenMP runtime. With
# both loaded in one process and multi-threaded OpenMP, the process segfaults
# on macOS. One OpenMP thread avoids it; production keeps the two libraries in
# separate processes instead (sentiment scoring vs the signal job).
os.environ.setdefault("OMP_NUM_THREADS", "1")
