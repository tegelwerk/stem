"""Phase 1 benchmark; same as ``stem bench``. See stem/bench.py."""

import sys

from tegel_stem.cli import main

if __name__ == "__main__":
    sys.exit(main(["bench", *sys.argv[1:]]))
