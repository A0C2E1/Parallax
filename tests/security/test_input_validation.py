"""Tests for input validation and sanitisation."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services.api.validation import (
    sanitize_jsonb,
    sanitize_string,
    validate_latitude,
    validate_longitude,
    validate_path_ref,
)
from services.shared.schemas import ObservationCreate, SourceType


class TestCoordinateValidation:

    def test_invalid_latitude(self):
        """Latitude 200 is rejected by Pydantic validator."""
        with pytest.raises(Exception, match="[Ll]atitude"):
            ObservationCreate(
                source_type=SourceType.API_ACLED,
                source_name="acled",
                timestamp_start=datetime(2024, 1, 1, tzinfo=timezone.utc),
                lat=200.0,
            )

    def test_invalid_longitude(self):
        """Longitude -300 is rejected."""
        with pytest.raises(Exception, match="[Ll]ongitude"):
            ObservationCreate(
                source_type=SourceType.API_ACLED,
                source_name="acled",
                timestamp_start=datetime(2024, 1, 1, tzinfo=timezone.utc),
                lon=-300.0,
            )

    def test_confidence_range(self):
        """confidence_raw=1.5 is rejected by Pydantic Field(ge=0, le=1)."""
        with pytest.raises(Exception):
            ObservationCreate(
                source_type=SourceType.API_ACLED,
                source_name="acled",
                timestamp_start=datetime(2024, 1, 1, tzinfo=timezone.utc),
                confidence_raw=1.5,
            )

    def test_valid_coordinates_accepted(self):
        """Valid lat/lon passes."""
        obs = ObservationCreate(
            source_type=SourceType.API_ACLED,
            source_name="acled",
            timestamp_start=datetime(2024, 1, 1, tzinfo=timezone.utc),
            lat=50.0,
            lon=30.0,
            confidence_raw=0.85,
        )
        assert obs.lat == 50.0
        assert obs.lon == 30.0


class TestHTMLSanitization:

    def test_script_tag_stripped(self):
        """<script> tags are removed from signal_summary values."""
        obs = ObservationCreate(
            source_type=SourceType.API_ACLED,
            source_name="acled",
            timestamp_start=datetime(2024, 1, 1, tzinfo=timezone.utc),
            signal_summary={
                "event_type": '<script>alert("xss")</script>Battles',
            },
        )
        assert "<script>" not in obs.signal_summary["event_type"]
        assert "Battles" in obs.signal_summary["event_type"]

    def test_html_tags_stripped(self):
        """Generic HTML tags are removed from metadata."""
        obs = ObservationCreate(
            source_type=SourceType.API_ACLED,
            source_name="acled",
            timestamp_start=datetime(2024, 1, 1, tzinfo=timezone.utc),
            metadata={"note": "<b>bold</b> <i>italic</i> text"},
        )
        assert "<b>" not in obs.metadata["note"]
        assert "bold" in obs.metadata["note"]
        assert "text" in obs.metadata["note"]

    def test_null_byte_removal(self):
        """Null bytes are stripped from strings."""
        result = sanitize_string("hello\x00world")
        assert "\x00" not in result
        assert result == "helloworld"


class TestPathTraversal:

    def test_path_traversal_blocked(self):
        """raw_payload_ref with .. is rejected."""
        with pytest.raises(Exception):
            ObservationCreate(
                source_type=SourceType.API_ACLED,
                source_name="acled",
                timestamp_start=datetime(2024, 1, 1, tzinfo=timezone.utc),
                raw_payload_ref="../../etc/passwd",
            )

    def test_etc_path_blocked(self):
        with pytest.raises(ValueError, match="blocked"):
            validate_path_ref("/etc/shadow")

    def test_allowed_path_accepted(self):
        result = validate_path_ref("/mnt/nexus-nas/orbital-sigint/raw/test.json")
        assert result is not None

    def test_s3_path_accepted(self):
        result = validate_path_ref("s3://orbital-raw/acled/2024/test.json")
        assert result is not None


class TestJSONDepth:

    def test_deep_json_truncated(self):
        """Deeply nested JSON is truncated at depth limit."""
        deep = {"level": None}
        current = deep
        for _ in range(20):
            current["level"] = {"next": None}
            current = current["level"]

        result = sanitize_jsonb(deep)
        assert result is not None
        # Verify it doesn't go to full depth
        depth = 0
        node = result
        while isinstance(node, dict) and "level" in node and node["level"] is not None:
            node = node["level"]
            depth += 1
        assert depth <= 10

    def test_large_list_truncated(self):
        """Lists longer than 1000 items are truncated."""
        big_list = list(range(2000))
        result = sanitize_jsonb(big_list)
        assert len(result) == 1000

    def test_none_passthrough(self):
        assert sanitize_jsonb(None) is None

    def test_string_sanitized(self):
        assert sanitize_jsonb("<script>bad</script>ok") == "ok"
