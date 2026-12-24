"""Remove the output archive before the verified archiver runs."""

import sys
from pathlib import Path


Path(sys.argv[1]).unlink(missing_ok=True)
