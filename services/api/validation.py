"""Input validation and sanitization for Orbital SIGINT Systems.

Defence-in-depth layer that complements SQLAlchemy's parameterised queries
and Pydantic's type validation:

- **Request size limits**: reject oversized payloads before parsing.
- **HTML/script stripping**: remove ``<script>``, ``<img onerror>``, etc.
  from text fields stored in JSONB (signal_summary, metadata).
- **Path traversal prevention**: block ``..`` and restrict raw_payload_ref
  to allowed directory prefixes.
- **Coordinate validation**: lat in [-90, 90], lon in [-180, 180].
- **JSON depth limits**: prevent deeply nested JSONB from consuming memory.
- **Null byte removal**: strip ``\\x00`` which can confuse C-backed libraries.

All sanitisation functions are importable for use in Pydantic validators
and direct calls from route handlers.
"""

from __future__ import annotations

import logging
import os
import re

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("validation")

# ---------------------------------------------------------------------------
# Limits (configurable via environment)
# ---------------------------------------------------------------------------

MAX_REQUEST_BODY_MB: float = float(
    os.environ.get("MAX_REQUEST_BODY_MB", "10"),
)
MAX_STRING_LENGTH: int = 10_000
MAX_JSON_DEPTH: int = 10
MAX_JSON_LIST_ITEMS: int = 1_000

# Pre-compiled patterns
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(
    r"<\s*script[^>]*>.*?<\s*/\s*script\s*>", re.IGNORECASE | re.DOTALL,
)
_EVENT_HANDLER_RE = re.compile(r"\bon\w+\s*=", re.IGNORECASE)

# Allowed path prefixes for raw_payload_ref
_ALLOWED_PATH_PREFIXES = (
    "/mnt/nexus-nas/",
    "/mnt/nfs/",
    "s3://orbital-raw/",
    "s3://orbital-",
    "data/",
)

# Blocked path components
_BLOCKED_PATH_SEGMENTS = ("..", "/etc/", "/proc/", "/sys/", "/dev/")


# ---------------------------------------------------------------------------
# Request size middleware
# ---------------------------------------------------------------------------


class RequestSizeMiddleware(BaseHTTPMiddleware):
    """Reject request bodies that exceed the configured size limit.

    Checked via the ``Content-Length`` header before the body is read,
    so oversized payloads never allocate memory.
    """

    async def dispatch(self, request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                size = int(content_length)
            except ValueError:
                raise HTTPException(400, "Invalid Content-Length header")

            limit = int(MAX_REQUEST_BODY_MB * 1024 * 1024)
            if size > limit:
                raise HTTPException(
                    413,
                    f"Request body too large ({size / 1e6:.1f} MB > "
                    f"{MAX_REQUEST_BODY_MB:.0f} MB limit)",
                )

        return await call_next(request)


# ---------------------------------------------------------------------------
# String sanitisation
# ---------------------------------------------------------------------------


def sanitize_string(value: str | None, max_length: int = MAX_STRING_LENGTH) -> str | None:
    """Strip HTML tags, event handlers, null bytes, and truncate.

    Safe to call on any user-supplied text before storage.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        return value

    # Remove <script>...</script> blocks first (before generic tag strip)
    cleaned = _SCRIPT_RE.sub("", value)
    # Remove remaining HTML tags
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    # Remove inline event handlers (onerror=, onclick=, etc.)
    cleaned = _EVENT_HANDLER_RE.sub("", cleaned)
    # Remove null bytes
    cleaned = cleaned.replace("\x00", "")
    # Truncate
    return cleaned[:max_length]


# ---------------------------------------------------------------------------
# Coordinate validation
# ---------------------------------------------------------------------------


def validate_latitude(v: float | None) -> float | None:
    """Validate that latitude is within [-90, 90]."""
    if v is not None and (v < -90 or v > 90):
        raise ValueError(f"Latitude {v} out of range [-90, 90]")
    return v


def validate_longitude(v: float | None) -> float | None:
    """Validate that longitude is within [-180, 180]."""
    if v is not None and (v < -180 or v > 180):
        raise ValueError(f"Longitude {v} out of range [-180, 180]")
    return v


# ---------------------------------------------------------------------------
# Path reference validation
# ---------------------------------------------------------------------------


def validate_path_ref(path: str | None) -> str | None:
    """Validate a raw_payload_ref to prevent path traversal.

    Only allows paths under known-safe prefixes (NFS, S3, data/).
    Blocks ``..``, ``/etc``, ``/proc``, etc.
    """
    if path is None:
        return None

    for blocked in _BLOCKED_PATH_SEGMENTS:
        if blocked in path:
            raise ValueError(
                f"Path reference contains blocked segment: {blocked!r}",
            )

    if not any(path.startswith(p) for p in _ALLOWED_PATH_PREFIXES):
        raise ValueError(
            "Path reference must start with an allowed prefix "
            f"(e.g. {_ALLOWED_PATH_PREFIXES[0]}...)",
        )

    return sanitize_string(path, max_length=500)


# ---------------------------------------------------------------------------
# JSONB sanitisation
# ---------------------------------------------------------------------------


def sanitize_jsonb(
    obj: dict | list | None,
    *,
    depth: int = 0,
) -> dict | list | None:
    """Recursively sanitise a JSONB-bound dict or list.

    - Strips HTML from string values
    - Truncates lists to ``MAX_JSON_LIST_ITEMS``
    - Limits nesting to ``MAX_JSON_DEPTH``
    - Sanitises dict keys
    """
    if obj is None:
        return None

    if depth > MAX_JSON_DEPTH:
        return None  # Truncate deeply nested structures

    if isinstance(obj, dict):
        return {
            sanitize_string(str(k), 200): sanitize_jsonb(v, depth=depth + 1)
            for k, v in obj.items()
        }

    if isinstance(obj, list):
        return [
            sanitize_jsonb(item, depth=depth + 1)
            for item in obj[:MAX_JSON_LIST_ITEMS]
        ]

    if isinstance(obj, str):
        return sanitize_string(obj)

    # int, float, bool, None — pass through
    return obj
