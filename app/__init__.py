"""Bitaqa Desk: local ID card registration for a cyber cafe."""

import os

# numpy reserves about 30 MB per processor thread for matrix maths this app doesn't do. Set before numpy loads.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
