"""Bitaqa Desk: local ID card registration for a cyber cafe."""

import os

VERSION = "1.3.0"  # the installer and the tag of a release take it from here

# numpy reserves about 30 MB per processor thread for matrix maths this app doesn't do. Set before numpy loads.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
