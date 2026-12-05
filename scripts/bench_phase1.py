"""Phase 1 benchmark; same as ``glossy bench``. See glossy/bench.py."""

import sys

from glossy.cli import main

if __name__ == "__main__":
    sys.exit(main(["bench", *sys.argv[1:]]))
