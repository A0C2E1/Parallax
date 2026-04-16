"""Tests for the historical conflict dataset ETL pipeline."""

from __future__ import annotations

import csv
import json
import tempfile
from pathlib import Path

import pytest

from services.sources.historical_etl import (
    HistoricalETL,
    _auto_detect_columns,
    _infer_target_class,
    _infer_weapon_class,
    _map_acled_event_class,
    _normalize,
    _parse_flexible_datetime,
    _VALID_EVENT_CLASSES,
    _VALID_TARGET_CLASSES,
    _VALID_WEAPON_CLASSES,
)


@pytest.fixture
def etl() -> HistoricalETL:
    return HistoricalETL()


# ======================================================================
# ACLED CSV parsing
# ======================================================================


class TestAcledCsv:
    def _write_acled_csv(self, path: Path, rows: list[dict]) -> None:
        fieldnames = [
            "data_id", "event_date", "event_type", "sub_event_type",
            "actor1", "actor2", "country", "admin1", "location",
            "latitude", "longitude", "fatalities", "notes",
            "source", "source_scale", "geo_precision",
        ]
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)

    def test_parse_valid(self, etl: HistoricalETL, tmp_path: Path):
        csv_path = tmp_path / "acled.csv"
        self._write_acled_csv(csv_path, [
            {
                "data_id": "1", "event_date": "2024-02-15",
                "event_type": "Explosions/Remote violence",
                "sub_event_type": "Shelling/artillery/missile attack",
                "actor1": "Russia", "actor2": "Ukraine",
                "country": "Ukraine", "admin1": "Kharkiv",
                "location": "Kharkiv", "latitude": "49.99",
                "longitude": "36.23", "fatalities": "2",
                "notes": "Cruise missile strike on energy infrastructure",
                "source": "UGS", "source_scale": "Other", "geo_precision": "1",
            },
        ])

        events, skipped = etl.import_file(
            str(csv_path), "acled_csv", "test_provenance"
        )
        assert len(events) == 1
        assert skipped == 0
        assert events[0].lat == pytest.approx(49.99)
        assert events[0].event_class == "missile_impact"
        assert events[0].weapon_class == "cruise"
        assert events[0].source_provenance == "test_provenance"

    def test_skips_zero_coords(self, etl: HistoricalETL, tmp_path: Path):
        csv_path = tmp_path / "acled.csv"
        self._write_acled_csv(csv_path, [
            {
                "data_id": "1", "event_date": "2024-01-01",
                "event_type": "Battles", "sub_event_type": "Armed clash",
                "actor1": "", "actor2": "", "country": "X",
                "admin1": "", "location": "", "latitude": "0",
                "longitude": "0", "fatalities": "0", "notes": "",
                "source": "", "source_scale": "", "geo_precision": "3",
            },
        ])
        events, skipped = etl.import_file(str(csv_path), "acled_csv", "test")
        assert len(events) == 0
        assert skipped == 1


# ======================================================================
# Kaggle missile CSV parsing
# ======================================================================


class TestKaggleMissile:
    def test_auto_detect_and_parse(self, etl: HistoricalETL, tmp_path: Path):
        csv_path = tmp_path / "missiles.csv"
        with open(csv_path, "w", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=["date", "latitude", "longitude", "location", "weapon_type", "target"]
            )
            writer.writeheader()
            writer.writerow({
                "date": "2024-03-10",
                "latitude": "48.86",
                "longitude": "2.35",
                "location": "Test City",
                "weapon_type": "ballistic",
                "target": "military",
            })

        events, skipped = etl.import_file(
            str(csv_path), "kaggle_missile", "test_kaggle"
        )
        assert len(events) == 1
        assert events[0].weapon_class == "ballistic"
        assert events[0].target_class == "military"


# ======================================================================
# Column auto-detection
# ======================================================================


class TestAutoDetectColumns:
    @pytest.mark.parametrize(
        "headers,key,expected_col",
        [
            (["latitude", "longitude", "date"], "lat", "latitude"),
            (["lat", "lon", "timestamp"], "lat", "lat"),
            (["y", "x", "event_date"], "lat", "y"),
            (["LAT", "LON", "Date"], "lat", "LAT"),
            (["date", "lat", "lon"], "date", "date"),
            (["attack_date", "lat", "lon"], "date", "attack_date"),
        ],
    )
    def test_detects(self, headers: list[str], key: str, expected_col: str):
        result = _auto_detect_columns(headers)
        assert result.get(key) == expected_col


# ======================================================================
# Flexible datetime parsing
# ======================================================================


class TestFlexibleDatetime:
    @pytest.mark.parametrize(
        "input_str",
        [
            "2024-02-15",
            "2024-02-15 08:30:00",
            "2024-02-15 08:30",
            "15/02/2024",
            "02/15/2024",
            "20240215",
            "15-02-2024",
        ],
    )
    def test_known_formats(self, input_str: str):
        result = _parse_flexible_datetime(input_str)
        assert result is not None
        assert result.year == 2024

    def test_with_time(self):
        result = _parse_flexible_datetime("2024-02-15", "08:30:00")
        assert result is not None
        assert result.hour == 8
        assert result.minute == 30

    def test_empty_returns_none(self):
        assert _parse_flexible_datetime("") is None

    def test_garbage_returns_none(self):
        assert _parse_flexible_datetime("not-a-date") is None


# ======================================================================
# Enum normalization
# ======================================================================


class TestNormalization:
    @pytest.mark.parametrize(
        "val,expected",
        [
            ("missile_launch", "missile_launch"),
            ("AIRSTRIKE", "airstrike"),
            ("  Drone  ", "drone"),
            ("unknown_type", "other"),
            ("", "other"),
        ],
    )
    def test_event_class(self, val: str, expected: str):
        assert _normalize(val, _VALID_EVENT_CLASSES, "other") == expected

    @pytest.mark.parametrize(
        "val,expected",
        [
            ("ballistic", "ballistic"),
            ("UAV", "uav"),
            ("phaser", "unknown"),
        ],
    )
    def test_weapon_class(self, val: str, expected: str):
        assert _normalize(val, _VALID_WEAPON_CLASSES, "unknown") == expected

    @pytest.mark.parametrize(
        "val,expected",
        [
            ("military", "military"),
            ("CIVILIAN_INFRA", "civilian_infra"),
            ("spaceship", "unknown"),
        ],
    )
    def test_target_class(self, val: str, expected: str):
        assert _normalize(val, _VALID_TARGET_CLASSES, "unknown") == expected


# ======================================================================
# ACLED event class mapping
# ======================================================================


class TestMapAcledEventClass:
    @pytest.mark.parametrize(
        "event_type,sub_event,expected",
        [
            ("Explosions/Remote violence", "airstrike", "airstrike"),
            ("Explosions/Remote violence", "drone strike", "drone"),
            ("Explosions/Remote violence", "missile attack", "missile_impact"),
            ("Explosions/Remote violence", "shelling", "artillery"),
            ("Explosions/Remote violence", "remote explosive", "explosion"),
            ("Battles", "armed clash", "artillery"),
            ("Protests", "peaceful protest", "other"),
        ],
    )
    def test_mapping(self, event_type: str, sub_event: str, expected: str):
        assert _map_acled_event_class(event_type.lower(), sub_event.lower()) == expected


class TestInferWeaponClass:
    @pytest.mark.parametrize(
        "text,expected",
        [
            ("ballistic missile launched from Iran", "ballistic"),
            ("cruise missile Kalibr hit the port", "cruise"),
            ("Shahed-136 drone struck overnight", "uav"),
            ("artillery shelling resumed", "artillery_shell"),
            ("rocket attack from Gaza", "rocket"),
            ("unknown explosion reported", "unknown"),
        ],
    )
    def test_inference(self, text: str, expected: str):
        assert _infer_weapon_class("", text) == expected


class TestInferTargetClass:
    @pytest.mark.parametrize(
        "text,expected",
        [
            ("struck military base near border", "military"),
            ("residential building collapsed", "civilian_infra"),
            ("power plant damaged in attack", "dual_use"),
            ("location unclear", "unknown"),
        ],
    )
    def test_inference(self, text: str, expected: str):
        assert _infer_target_class(text) == expected
