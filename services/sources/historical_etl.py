"""Batch ETL for historical conflict datasets.

Parses CSV/JSON files from ACLED exports, Kaggle missile datasets, SIPRI
arms data, and generic conflict CSVs into ``HistoricalReferenceEventCreate``
records ready for database insertion via the repository layer.

Supported formats:

1. ``acled_csv``      — ACLED bulk-export CSV (data_id, event_date, …)
2. ``kaggle_missile`` — Kaggle missile/conflict datasets (auto-detects columns)
3. ``sipri``          — SIPRI JSON (records or data array)
4. ``generic_csv``    — Any CSV with a user-supplied column mapping
"""

from __future__ import annotations

import csv
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from services.shared.schemas import HistoricalReferenceEventCreate

# ---------------------------------------------------------------------------
# Date formats tried (in order) by the flexible parser
# ---------------------------------------------------------------------------
_DATE_FORMATS = [
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y",
    "%Y%m%d",
    "%d-%m-%Y",
    "%B %d, %Y",
]

# Valid enum values (kept as sets for O(1) lookup)
_VALID_EVENT_CLASSES = frozenset(
    {"missile_launch", "missile_impact", "airstrike", "artillery",
     "drone", "explosion", "fire", "other"}
)
_VALID_WEAPON_CLASSES = frozenset(
    {"ballistic", "cruise", "hypersonic", "rocket",
     "artillery_shell", "uav", "unknown"}
)
_VALID_TARGET_CLASSES = frozenset(
    {"military", "civilian_infra", "dual_use", "unknown"}
)


class HistoricalETL:
    """Parse historical conflict datasets into ``HistoricalReferenceEventCreate`` records."""

    def __init__(self) -> None:
        self.logger = logging.getLogger("historical_etl")

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def import_file(
        self,
        file_path: str,
        format_type: str,
        source_provenance: str,
        default_certainty: str = "reported",
        column_mapping: dict | None = None,
    ) -> tuple[list[HistoricalReferenceEventCreate], int]:
        """Parse a dataset file and return ``(events, skipped_count)``.

        Args:
            file_path: Path to the CSV or JSON file.
            format_type: One of ``acled_csv``, ``kaggle_missile``, ``sipri``,
                         ``generic_csv``.
            source_provenance: Provenance tag stored with every record
                               (e.g. ``"kaggle_ukraine_missile_attacks"``).
            default_certainty: Default ``certainty_grade`` value.
            column_mapping: Required for ``generic_csv``; optional override
                            for ``kaggle_missile``.

        Returns:
            ``(list_of_events, skipped_count)``
        """
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Dataset file not found: {file_path}")

        parsers = {
            "acled_csv": self._parse_acled_csv,
            "kaggle_missile": self._parse_kaggle_missile,
            "sipri": self._parse_sipri,
            "generic_csv": self._parse_generic_csv,
        }

        parser = parsers.get(format_type)
        if parser is None:
            raise ValueError(
                f"Unknown format_type: {format_type!r}. "
                f"Choose from: {', '.join(parsers)}"
            )

        if format_type == "generic_csv" and not column_mapping:
            raise ValueError(
                "generic_csv format requires column_mapping dict with at "
                "least keys: date, lat, lon"
            )

        events, skipped = parser(
            path, source_provenance, default_certainty, column_mapping
        )
        self.logger.info(
            "Parsed %d events, skipped %d from %s", len(events), skipped, path.name
        )
        return events, skipped

    # ------------------------------------------------------------------
    # ACLED CSV
    # ------------------------------------------------------------------

    def _parse_acled_csv(
        self,
        path: Path,
        provenance: str,
        certainty: str,
        _mapping: dict | None,
    ) -> tuple[list[HistoricalReferenceEventCreate], int]:
        events: list[HistoricalReferenceEventCreate] = []
        skipped = 0

        with open(path, "r", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                try:
                    lat = float(row.get("latitude", 0))
                    lon = float(row.get("longitude", 0))
                    if lat == 0.0 and lon == 0.0:
                        skipped += 1
                        continue

                    dt = _parse_flexible_datetime(row.get("event_date", ""))
                    if dt is None:
                        skipped += 1
                        continue

                    event_type = (row.get("event_type") or "other").lower()
                    sub_event_type = (row.get("sub_event_type") or "").lower()
                    notes = row.get("notes") or ""

                    event_class = _map_acled_event_class(event_type, sub_event_type)
                    weapon_class = _infer_weapon_class(sub_event_type, notes)
                    target_class = _infer_target_class(notes)

                    label = (
                        f"{row.get('country', 'Unknown')} - "
                        f"{row.get('location', 'Unknown')} - "
                        f"{row.get('event_date', '')}"
                    )

                    events.append(
                        HistoricalReferenceEventCreate(
                            event_label=label[:500],
                            datetime=dt,
                            lat=lat,
                            lon=lon,
                            event_class=event_class,
                            target_class=target_class,
                            weapon_class=weapon_class,
                            source_provenance=provenance,
                            certainty_grade=certainty,
                            metadata={
                                "acled_data_id": row.get("data_id"),
                                "actor1": row.get("actor1"),
                                "actor2": row.get("actor2"),
                                "fatalities": _safe_int(row.get("fatalities")),
                                "country": row.get("country"),
                                "notes": notes[:1000],
                            },
                        )
                    )
                except Exception as exc:
                    self.logger.debug("Skipped ACLED row: %s", exc)
                    skipped += 1

        return events, skipped

    # ------------------------------------------------------------------
    # Kaggle missile datasets
    # ------------------------------------------------------------------

    def _parse_kaggle_missile(
        self,
        path: Path,
        provenance: str,
        certainty: str,
        mapping: dict | None,
    ) -> tuple[list[HistoricalReferenceEventCreate], int]:
        events: list[HistoricalReferenceEventCreate] = []
        skipped = 0

        with open(path, "r", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            headers = reader.fieldnames or []
            col = mapping or _auto_detect_columns(headers)

            lat_col = col.get("lat", "lat")
            lon_col = col.get("lon", "lon")
            date_col = col.get("date", "date")
            time_col = col.get("time", "time")
            loc_col = col.get("location", "location")
            event_col = col.get("event_class", "")
            weapon_col = col.get("weapon_class", "weapon_type")
            target_col = col.get("target_class", "target")

            for row in reader:
                try:
                    lat = float(row.get(lat_col, 0))
                    lon = float(row.get(lon_col, 0))
                    if lat == 0.0 and lon == 0.0:
                        skipped += 1
                        continue

                    dt = _parse_flexible_datetime(
                        row.get(date_col, ""), row.get(time_col, "")
                    )
                    if dt is None:
                        skipped += 1
                        continue

                    location = row.get(loc_col, "Unknown")
                    date_str = row.get(date_col, "")

                    events.append(
                        HistoricalReferenceEventCreate(
                            event_label=f"{location} - {date_str}"[:500],
                            datetime=dt,
                            lat=lat,
                            lon=lon,
                            event_class=_normalize(
                                row.get(event_col, "other"), _VALID_EVENT_CLASSES, "other"
                            ),
                            target_class=_normalize(
                                row.get(target_col, "unknown"), _VALID_TARGET_CLASSES, "unknown"
                            ),
                            weapon_class=_normalize(
                                row.get(weapon_col, "unknown"), _VALID_WEAPON_CLASSES, "unknown"
                            ),
                            source_provenance=provenance,
                            certainty_grade=certainty,
                            metadata={
                                k: v
                                for k, v in row.items()
                                if k not in {lat_col, lon_col}
                            },
                        )
                    )
                except Exception as exc:
                    self.logger.debug("Skipped Kaggle row: %s", exc)
                    skipped += 1

        return events, skipped

    # ------------------------------------------------------------------
    # SIPRI JSON
    # ------------------------------------------------------------------

    def _parse_sipri(
        self,
        path: Path,
        provenance: str,
        certainty: str,
        _mapping: dict | None,
    ) -> tuple[list[HistoricalReferenceEventCreate], int]:
        events: list[HistoricalReferenceEventCreate] = []
        skipped = 0

        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)

        records: list[dict] = (
            data
            if isinstance(data, list)
            else data.get("records", data.get("data", []))
        )

        for record in records:
            try:
                lat = float(record.get("lat", record.get("latitude", 0)))
                lon = float(record.get("lon", record.get("longitude", 0)))
                if lat == 0.0 and lon == 0.0:
                    skipped += 1
                    continue

                dt = _parse_flexible_datetime(
                    record.get("date", record.get("event_date", "")),
                    record.get("time", ""),
                )
                if dt is None:
                    skipped += 1
                    continue

                label = record.get(
                    "label",
                    record.get("description", f"SIPRI-{dt.isoformat()}"),
                )

                events.append(
                    HistoricalReferenceEventCreate(
                        event_label=str(label)[:500],
                        datetime=dt,
                        lat=lat,
                        lon=lon,
                        event_class=_normalize(
                            record.get("event_type", "other"),
                            _VALID_EVENT_CLASSES,
                            "other",
                        ),
                        target_class=_normalize(
                            record.get("target_type", "unknown"),
                            _VALID_TARGET_CLASSES,
                            "unknown",
                        ),
                        weapon_class=_normalize(
                            record.get("weapon_type", "unknown"),
                            _VALID_WEAPON_CLASSES,
                            "unknown",
                        ),
                        source_provenance=provenance,
                        certainty_grade=certainty,
                        metadata=record,
                    )
                )
            except Exception as exc:
                self.logger.debug("Skipped SIPRI record: %s", exc)
                skipped += 1

        return events, skipped

    # ------------------------------------------------------------------
    # Generic CSV
    # ------------------------------------------------------------------

    def _parse_generic_csv(
        self,
        path: Path,
        provenance: str,
        certainty: str,
        mapping: dict | None,
    ) -> tuple[list[HistoricalReferenceEventCreate], int]:
        if not mapping:
            return [], 0

        events: list[HistoricalReferenceEventCreate] = []
        skipped = 0

        lat_col = mapping["lat"]
        lon_col = mapping["lon"]
        date_col = mapping["date"]
        time_col = mapping.get("time", "")
        label_col = mapping.get("label", "")
        event_col = mapping.get("event_type", "")

        with open(path, "r", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                try:
                    lat = float(row[lat_col])
                    lon = float(row[lon_col])

                    dt = _parse_flexible_datetime(
                        row[date_col], row.get(time_col, "")
                    )
                    if dt is None:
                        skipped += 1
                        continue

                    label = row.get(label_col) or f"{lat},{lon}-{row[date_col]}"

                    events.append(
                        HistoricalReferenceEventCreate(
                            event_label=str(label)[:500],
                            datetime=dt,
                            lat=lat,
                            lon=lon,
                            event_class=_normalize(
                                row.get(event_col, "other"),
                                _VALID_EVENT_CLASSES,
                                "other",
                            ),
                            source_provenance=provenance,
                            certainty_grade=certainty,
                            metadata=dict(row),
                        )
                    )
                except (KeyError, ValueError) as exc:
                    self.logger.debug("Skipped generic row: %s", exc)
                    skipped += 1

        return events, skipped


# ======================================================================
# Module-level helpers (pure functions)
# ======================================================================

def _parse_flexible_datetime(
    date_str: str, time_str: str = ""
) -> datetime | None:
    """Try multiple date formats. Returns UTC datetime or None."""
    combined = f"{date_str} {time_str}".strip() if time_str else date_str.strip()
    if not combined:
        return None

    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(combined, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _auto_detect_columns(headers: list[str]) -> dict[str, str]:
    """Heuristic column-name detection for common CSV schemas."""
    lower_map = {h.lower().strip(): h for h in headers}
    result: dict[str, str] = {}

    _pick = [
        ("lat", ["latitude", "lat", "y", "event_latitude"]),
        ("lon", ["longitude", "lon", "lng", "x", "event_longitude"]),
        ("date", ["date", "event_date", "datetime", "timestamp", "attack_date"]),
        ("time", ["time", "event_time", "attack_time"]),
        ("location", ["location", "city", "place", "admin1"]),
        ("weapon_class", ["weapon_type", "weapon", "missile_type"]),
        ("target_class", ["target", "target_type", "target_class"]),
        ("event_class", ["event_type", "event_class", "attack_type"]),
    ]

    for key, candidates in _pick:
        for c in candidates:
            if c in lower_map:
                result[key] = lower_map[c]
                break

    return result


def _normalize(value: str, valid: frozenset[str], default: str) -> str:
    """Lowercase-strip a value and return it if valid, else *default*."""
    v = value.lower().strip()
    return v if v in valid else default


def _safe_int(val: str | None) -> int:
    if not val:
        return 0
    try:
        return int(val)
    except (ValueError, TypeError):
        return 0


# ---------------------------------------------------------------------------
# ACLED-specific classification helpers
# ---------------------------------------------------------------------------

def _map_acled_event_class(event_type: str, sub_event_type: str) -> str:
    """Map ACLED event_type + sub_event_type to our event_class enum."""
    if "air" in sub_event_type or "airstrike" in sub_event_type:
        return "airstrike"
    if "drone" in sub_event_type:
        return "drone"
    if "missile" in sub_event_type or "rocket" in sub_event_type:
        return "missile_impact"
    if "artillery" in sub_event_type or "shelling" in sub_event_type:
        return "artillery"

    static_map = {
        "explosions/remote violence": "explosion",
        "battles": "artillery",
        "violence against civilians": "airstrike",
    }
    return static_map.get(event_type, "other")


def _infer_weapon_class(sub_event_type: str, notes: str) -> str:
    """Best-effort weapon classification from ACLED free-text fields."""
    text = f"{sub_event_type} {notes}".lower()
    if "ballistic" in text:
        return "ballistic"
    if "cruise" in text:
        return "cruise"
    if "hypersonic" in text:
        return "hypersonic"
    if "rocket" in text:
        return "rocket"
    if "artillery" in text or "shell" in text:
        return "artillery_shell"
    if "drone" in text or "uav" in text or "shahed" in text:
        return "uav"
    return "unknown"


def _infer_target_class(notes: str) -> str:
    """Best-effort target classification from ACLED notes."""
    text = notes.lower()
    if any(w in text for w in ("military", "army", "base", "barracks")):
        return "military"
    if any(w in text for w in ("civilian", "residential", "hospital", "school")):
        return "civilian_infra"
    if any(w in text for w in ("power", "energy", "port", "bridge", "infrastructure")):
        return "dual_use"
    return "unknown"
