"""Allow ``python -m youtube_free``."""

import sys

from .main import main

if __name__ == "__main__":
    sys.exit(main())
