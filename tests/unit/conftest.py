"""Unit test conftest — mock heavy native dependencies before collection."""

import sys
from unittest.mock import MagicMock

# hdbscan requires compiled C extensions that may be blocked by system policy.
# Since none of our unit tests exercise clustering directly, mock it out.
if "hdbscan" not in sys.modules:
    sys.modules["hdbscan"] = MagicMock()
