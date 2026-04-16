"""Security test conftest — mock heavy native dependencies."""

import sys
from unittest.mock import MagicMock

# hdbscan C extensions may be blocked by system policy
if "hdbscan" not in sys.modules:
    sys.modules["hdbscan"] = MagicMock()

# redis.asyncio may not be installed in test environments
if "redis" not in sys.modules:
    mock_redis = MagicMock()
    mock_redis.asyncio = MagicMock()
    sys.modules["redis"] = mock_redis
    sys.modules["redis.asyncio"] = mock_redis.asyncio
