"""Sweep runner — long-lived service that orchestrates periodic parallel ingestion.

This is the operational heart of Layer A. It initialises all configured source
modules, runs them in parallel at a configurable interval via the
:class:`SweepOrchestrator`, persists results to PostgreSQL, and handles
graceful shutdown.

Run as::

    python -m services.sources.runner
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()

import httpx

from services.db.engine import async_engine, async_session_factory
from services.db.repository import (
    complete_sweep_record,
    insert_candidate_event,
    insert_observations_batch,
    insert_sweep_record,
)
from services.shared.schemas import AlertTier, CandidateEventCreate, ObservationRead
from services.sources.acled import ACLEDSource
from services.sources.ais import AISSource
from services.sources.base import BaseSource
from services.sources.celestrak import CelesTrakSource
from services.sources.firms import FIRMSSource
from services.sources.gdelt import GDELTSource
from services.sources.gps_jamming import GPSJammingSource
from services.sources.noaa import NOAASource
from services.sources.opensky import OpenSkySource
from services.sources.radiation import RadiationSource
from services.sources.sweep import SweepOrchestrator

logger = logging.getLogger("sweep_runner")


class SweepRunner:
    """Long-running service that executes periodic sweep cycles.

    Initialises all configured source modules, runs parallel sweeps,
    persists results to the database, evaluates the rules engine, and
    handles graceful shutdown.
    """

    def __init__(self) -> None:
        self.interval: int = int(os.environ.get("SWEEP_INTERVAL_SECONDS", "900"))
        self.running: bool = True
        self.orchestrator: SweepOrchestrator | None = None
        self.rules_pipeline = None  # Initialised in start()
        self._shutdown_event: asyncio.Event = asyncio.Event()

        # ML scoring (remote inference service)
        self.inference_url: str = os.environ.get(
            "INFERENCE_URL", "http://10.0.20.4:8501"
        )
        self.ml_scoring_enabled: bool = (
            os.environ.get("ML_SCORING_ENABLED", "false").lower() == "true"
        )
        self.ml_threshold: float = float(
            os.environ.get("ML_ANOMALY_THRESHOLD", "0.6")
        )
        self._scorer_client: httpx.AsyncClient | None = None

    # ------------------------------------------------------------------
    # Source initialisation
    # ------------------------------------------------------------------

    @staticmethod
    def _build_sources() -> list[BaseSource]:
        """Instantiate every source whose required config is present.

        Sources with missing credentials are skipped with a warning — they
        never crash the runner.
        """
        sources: list[BaseSource] = []

        # -- ACLED (requires API key + email) --
        acled_key = os.environ.get("ACLED_API_KEY")
        acled_email = os.environ.get("ACLED_EMAIL")
        if acled_key and acled_email:
            sources.append(
                ACLEDSource(
                    config={
                        "api_key": acled_key,
                        "email": acled_email,
                        "days_lookback": int(
                            os.environ.get("ACLED_LOOKBACK_DAYS", "7")
                        ),
                    }
                )
            )
            logger.info("Source enabled: ACLED")
        else:
            logger.warning("Source disabled: ACLED (missing ACLED_API_KEY or ACLED_EMAIL)")

        # -- GDELT (no auth) --
        sources.append(
            GDELTSource(
                config={
                    "timespan": os.environ.get("GDELT_TIMESPAN", "15min"),
                    "max_records": int(os.environ.get("GDELT_MAX_RECORDS", "250")),
                }
            )
        )
        logger.info("Source enabled: GDELT (no auth required)")

        # -- NASA FIRMS (requires MAP_KEY) --
        firms_key = os.environ.get("FIRMS_MAP_KEY")
        if firms_key:
            sources.append(
                FIRMSSource(
                    config={
                        "map_key": firms_key,
                        "day_range": int(os.environ.get("FIRMS_DAY_RANGE", "1")),
                        "min_confidence": os.environ.get(
                            "FIRMS_MIN_CONFIDENCE", "nominal"
                        ),
                    }
                )
            )
            logger.info("Source enabled: NASA FIRMS")
        else:
            logger.warning("Source disabled: NASA FIRMS (missing FIRMS_MAP_KEY)")

        # -- CelesTrak (no auth) --
        groups_raw = os.environ.get("CELESTRAK_GROUPS", "iss")
        sources.append(
            CelesTrakSource(
                config={
                    "groups": [g.strip() for g in groups_raw.split(",")],
                    "compute_positions": os.environ.get(
                        "CELESTRAK_POSITIONS", "true"
                    ).lower()
                    == "true",
                    "lookahead_minutes": int(
                        os.environ.get("CELESTRAK_LOOKAHEAD_MIN", "90")
                    ),
                }
            )
        )
        logger.info("Source enabled: CelesTrak (no auth required)")

        # -- OpenSky ADS-B (optional auth, anonymous works with rate limits) --
        opensky_user = os.environ.get("OPENSKY_USERNAME")
        opensky_pass = os.environ.get("OPENSKY_PASSWORD")
        sources.append(
            OpenSkySource(
                config={
                    "username": opensky_user,
                    "password": opensky_pass,
                    "bbox": json.loads(
                        os.environ.get(
                            "OPENSKY_BBOX",
                            '{"lamin":25,"lamax":42,"lomin":30,"lomax":55}',
                        )
                    ),
                }
            )
        )
        logger.info(
            "Source enabled: OpenSky ADS-B (auth=%s)",
            "yes" if opensky_user else "anonymous",
        )

        # -- Maritime AIS (requires AISStream API key) --
        aisstream_key = os.environ.get("AISSTREAM_API_KEY")
        if aisstream_key:
            sources.append(
                AISSource(
                    config={
                        "api_key": aisstream_key,
                        "collection_seconds": int(
                            os.environ.get("AIS_COLLECTION_SECONDS", "30")
                        ),
                    }
                )
            )
            logger.info("Source enabled: AIS (AISStream)")
        else:
            logger.warning("Source disabled: AIS (missing AISSTREAM_API_KEY)")

        # -- Radiation monitoring (Safecast, no auth) --
        sources.append(
            RadiationSource(
                config={
                    "days_lookback": int(
                        os.environ.get("RADIATION_LOOKBACK_DAYS", "1")
                    ),
                }
            )
        )
        logger.info("Source enabled: Radiation (Safecast, no auth)")

        # -- NOAA / USGS environmental (no auth) --
        sources.append(
            NOAASource(
                config={
                    "fetch_alerts": os.environ.get("NOAA_ALERTS", "true").lower()
                    == "true",
                    "fetch_earthquakes": os.environ.get(
                        "NOAA_EARTHQUAKES", "true"
                    ).lower()
                    == "true",
                    "min_earthquake_magnitude": float(
                        os.environ.get("NOAA_MIN_MAGNITUDE", "4.0")
                    ),
                }
            )
        )
        logger.info("Source enabled: NOAA/USGS (no auth)")

        # -- HackRF One — no auth, hardware optional --
        hackrf_enabled = os.environ.get("HACKRF_ENABLED", "true").lower() == "true"
        if hackrf_enabled:
            from services.sources.hackrf import HackRFSource

            hackrf_config = {
                "sample_rate": float(os.environ.get("HACKRF_SAMPLE_RATE", 2e6)),
                "archive_dir": os.environ.get(
                    "HACKRF_ARCHIVE_DIR",
                    "/mnt/nexus-nas/orbital-sigint/raw/hackrf",
                ),
            }
            # Custom scan plan from env (JSON)
            scan_plan_json = os.environ.get("HACKRF_SCAN_PLAN")
            if scan_plan_json:
                hackrf_config["scan_plan"] = json.loads(scan_plan_json)

            sources.append(HackRFSource(config=hackrf_config))
            logger.info("Source enabled: HackRF One (hardware=detecting...)")

        # -- KrakenSDR — no auth, hardware optional --
        kraken_enabled = os.environ.get("KRAKENSDR_ENABLED", "false").lower() == "true"
        if kraken_enabled:
            from services.sources.kraken import KrakenSDRSource

            stations_json = os.environ.get("KRAKENSDR_STATIONS", "[]")
            sources.append(
                KrakenSDRSource(
                    config={
                        "api_url": os.environ.get(
                            "KRAKENSDR_API_URL", "http://localhost:8081"
                        ),
                        "stations": json.loads(stations_json),
                        "frequencies": [
                            float(f)
                            for f in os.environ.get(
                                "KRAKENSDR_FREQUENCIES", "433920000"
                            ).split(",")
                        ],
                    }
                )
            )
            logger.info("Source enabled: KrakenSDR")

        return sources

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    async def start(self) -> None:
        """Start the sweep runner and block until shutdown."""
        logger.info("=== Orbital SIGINT Sweep Runner starting ===")

        sources = self._build_sources()
        self.orchestrator = SweepOrchestrator(sources)

        logger.info(
            "Configured %d source(s), sweep interval %ds",
            len(sources),
            self.interval,
        )

        # Initialise rules pipeline
        from services.rules_engine.pipeline import RulesPipeline

        rules_config = {
            "conflict_thermal_radius_km": float(os.environ.get("RULE_CONFLICT_THERMAL_RADIUS_KM", "30")),
            "conflict_thermal_time_hours": float(os.environ.get("RULE_CONFLICT_THERMAL_TIME_HOURS", "6")),
            "frp_threshold_mw": float(os.environ.get("RULE_FRP_THRESHOLD_MW", "500")),
            "frp_flash_threshold_mw": float(os.environ.get("RULE_FRP_FLASH_THRESHOLD_MW", "1000")),
            "fatality_threshold": int(os.environ.get("RULE_FATALITY_THRESHOLD", "10")),
            "agreement_min_sources": int(os.environ.get("RULE_AGREEMENT_MIN_SOURCES", "3")),
            "agreement_radius_km": float(os.environ.get("RULE_AGREEMENT_RADIUS_KM", "50")),
            "triple_radius_km": float(os.environ.get("RULE_TRIPLE_RADIUS_KM", "75")),
            "proximity_radius_km": float(os.environ.get("RULE_PROXIMITY_RADIUS_KM", "50")),
            "timing_window_seconds": float(os.environ.get("RULE_TIMING_WINDOW_SECONDS", "300")),
            "rate_spike_multiplier": float(os.environ.get("RULE_RATE_SPIKE_MULTIPLIER", "3.0")),
        }
        self.rules_pipeline = RulesPipeline(config=rules_config)
        logger.info(
            "Rules pipeline initialised with %d rules",
            len(self.rules_pipeline.engine.rules),
        )

        # Start SDR orchestrator if any SDR sources are active
        self._sdr_orchestrator = None
        sdr_sources = [
            s for s in sources if s.source_name in ("hackrf_one", "krakensdr_doa")
        ]
        if sdr_sources:
            from services.sources.sdr_orchestrator import SDROrchestrator

            self._sdr_orchestrator = SDROrchestrator()
            for s in sdr_sources:
                self._sdr_orchestrator.register_device(
                    device_id=s.source_name,
                    device_type=s.source_type.value,
                    capabilities={"hardware": getattr(s, "hardware_available", False)},
                )
            # Load routine scan plan into orchestrator from HackRF
            for s in sdr_sources:
                if s.source_name == "hackrf_one":
                    self._sdr_orchestrator.schedule_routine_scan(
                        s.scan_plan, device="hackrf_one"
                    )
            logger.info(
                "SDR orchestrator started with %d device(s)", len(sdr_sources)
            )

        # Startup health check
        await self._health_check_sources()

        # Sweep loop
        while self.running:
            try:
                await self._execute_sweep()
            except Exception:
                logger.error("Sweep cycle error", exc_info=True)

            if not self.running:
                break

            logger.info("Next sweep in %ds", self.interval)
            try:
                await asyncio.wait_for(
                    self._shutdown_event.wait(), timeout=self.interval
                )
                # If we reach here the event was set → shutdown
                break
            except asyncio.TimeoutError:
                # Normal: interval elapsed, run next sweep
                pass

        await self._cleanup()
        logger.info("=== Sweep Runner stopped ===")

    # ------------------------------------------------------------------
    # Single sweep cycle
    # ------------------------------------------------------------------

    async def _execute_sweep(self) -> None:
        """Run one complete sweep cycle and persist results."""
        logger.info("--- Starting sweep cycle ---")
        t0 = datetime.now(timezone.utc)

        result = await self.orchestrator.run_sweep()

        # Persist
        async with async_session_factory() as session:
            await insert_sweep_record(
                session,
                sweep_id=result.sweep_id,
                sources_queried=result.sources_queried,
            )

            if result.observations:
                for obs in result.observations:
                    obs.sweep_id = result.sweep_id

                ids = await insert_observations_batch(session, result.observations)
                logger.info("Persisted %d observations", len(ids))

            await complete_sweep_record(
                session,
                sweep_id=result.sweep_id,
                sources_succeeded=result.sources_succeeded,
                sources_failed=result.sources_failed,
                observation_count=result.observation_count,
            )

            # Source quality monitoring
            try:
                from services.sources.quality_monitor import get_quality_monitor
                qm = get_quality_monitor()
                # Record success/failure per source
                for src_name in result.sources_succeeded:
                    src_obs = [o for o in result.observations
                               if (o.source_type if isinstance(o.source_type, str) else o.source_type.value) in src_name
                               or o.source_name == src_name]
                    qm.record_sweep(src_name, success=True, observation_count=len(src_obs))
                    if src_obs:
                        qm.analyze_observations(src_name, src_obs)
                for src_name in result.sources_failed:
                    qm.record_sweep(src_name, success=False, observation_count=0)
            except Exception:
                logger.debug("Quality monitoring failed", exc_info=True)

            # Data gap detection
            try:
                from services.sources.backfill import get_backfill_manager
                bm = get_backfill_manager()
                for obs in result.observations:
                    st = obs.source_type if isinstance(obs.source_type, str) else obs.source_type.value
                    bm.check_for_gaps(st, obs.timestamp_start)
                pending = bm.get_pending_backfills()
                if pending:
                    logger.info("Data gaps: %d pending backfills", len(pending))
            except Exception:
                logger.debug("Gap detection failed", exc_info=True)

            # GPS jamming detection (derived from ADS-B data in this sweep)
            adsb_obs = [
                o
                for o in result.observations
                if (
                    o.source_type
                    if isinstance(o.source_type, str)
                    else o.source_type.value
                )
                == "api_adsb"
            ]
            if adsb_obs:
                try:
                    jamming = GPSJammingSource(
                        config={"_adsb_observations": adsb_obs}
                    )
                    jam_obs = await jamming.fetch()
                    if jam_obs:
                        for o in jam_obs:
                            o.sweep_id = result.sweep_id
                        jam_ids = await insert_observations_batch(session, jam_obs)
                        logger.info(
                            "GPS jamming: %d zone(s) detected", len(jam_ids)
                        )
                except Exception:
                    logger.error("GPS jamming analysis failed", exc_info=True)

                # Flight tracking (builds trails, detects anomalies)
                try:
                    from services.sources.flight_tracker import get_flight_tracker
                    tracker = get_flight_tracker()
                    flight_result = tracker.update_from_observations(adsb_obs)
                    if flight_result["emergency_squawks"]:
                        logger.warning(
                            "EMERGENCY SQUAWK: %s",
                            flight_result["emergency_squawks"],
                        )
                    if flight_result["anomalies"]:
                        logger.info(
                            "Flight anomalies: %d detected",
                            len(flight_result["anomalies"]),
                        )
                    logger.info(
                        "Flight tracker: %d active, %d new, %d lost",
                        flight_result["active_aircraft"],
                        flight_result["new_aircraft"],
                        len(flight_result["lost_aircraft"]),
                    )
                except Exception:
                    logger.debug("Flight tracking failed", exc_info=True)

            # Maritime vessel tracking (builds routes, detects anomalies)
            ais_obs = [
                o for o in result.observations
                if (o.source_type if isinstance(o.source_type, str) else o.source_type.value) == "api_ais"
            ]
            if ais_obs:
                try:
                    from services.sources.vessel_tracker import get_vessel_tracker
                    vt = get_vessel_tracker()
                    vt_result = vt.update_from_observations(ais_obs)
                    logger.info(
                        "Vessel tracker: %d active, %d new",
                        vt_result["active_vessels"],
                        vt_result["new_vessels"],
                    )
                except Exception:
                    logger.debug("Vessel tracking failed", exc_info=True)

            # Push SDR data to API router for frontend consumption
            if self._sdr_orchestrator:
                self._push_sdr_data_to_api(result.observations)

            await session.commit()

            # Evaluate rules on the new observations
            if self.rules_pipeline and result.observation_count > 0:
                try:
                    rules_result = await self.rules_pipeline.evaluate_sweep(
                        session, result.sweep_id
                    )
                    logger.info(
                        "Rules: %d matches → %d candidate events",
                        rules_result["stats"]["matches_found"],
                        rules_result["stats"]["events_created"],
                    )
                except Exception:
                    logger.error("Rules evaluation failed", exc_info=True)

            # ML anomaly scoring (remote inference service)
            if self.ml_scoring_enabled and result.observation_count > 0:
                await self._score_with_ml(session, result.sweep_id)

            # Correlation analysis (runs every N sweeps, not every one)
            if not hasattr(self, "_corr_counter"):
                self._corr_counter = 0
            self._corr_counter += 1

            corr_interval = int(
                os.environ.get("CORRELATION_INTERVAL_SWEEPS", "4")
            )
            if (
                self._corr_counter >= corr_interval
                and result.observation_count > 0
            ):
                self._corr_counter = 0
                try:
                    from services.correlation.pipeline import CorrelationPipeline

                    if not hasattr(self, "_corr_pipeline"):
                        self._corr_pipeline = CorrelationPipeline(
                            config={
                                "min_cluster_size": int(os.environ.get("CORR_MIN_CLUSTER", "3")),
                                "time_scale_hours": float(os.environ.get("CORR_TIME_SCALE_HOURS", "24")),
                                "spatial_scale_km": float(os.environ.get("CORR_SPATIAL_SCALE_KM", "100")),
                                "graph_spatial_km": float(os.environ.get("CORR_GRAPH_SPATIAL_KM", "50")),
                            }
                        )

                    corr_result = await self._corr_pipeline.evaluate(
                        session,
                        time_window_hours=float(
                            os.environ.get("CORR_WINDOW_HOURS", "48")
                        ),
                    )
                    logger.info(
                        "Correlation: %d clusters, %d events",
                        corr_result["stats"]["clusters_found"],
                        corr_result["stats"]["events_created"],
                    )
                except Exception:
                    logger.error("Correlation analysis failed", exc_info=True)

            # Refresh materialized views (dashboard aggregation cache)
            try:
                from services.db.repository import refresh_materialized_views
                await refresh_materialized_views(session)
                logger.info("Materialized views refreshed")
            except Exception:
                logger.debug("Materialized view refresh failed (views may not exist yet)", exc_info=True)

            # IPFS archival (post-sweep, non-blocking)
            if os.environ.get("IPFS_ARCHIVAL_ENABLED", "false").lower() == "true":
                try:
                    from services.archival.archiver import SweepArchiver

                    if not hasattr(self, "_archiver"):
                        self._archiver = SweepArchiver()

                    sweep_dict = {
                        "sweep_id": result.sweep_id,
                        "started_at": result.started_at.isoformat()
                        if hasattr(result.started_at, "isoformat")
                        else str(result.started_at),
                        "completed_at": result.completed_at.isoformat()
                        if hasattr(result.completed_at, "isoformat")
                        else str(result.completed_at or ""),
                    }
                    obs_dicts = [
                        o.model_dump(mode="json")
                        if hasattr(o, "model_dump")
                        else (
                            {k: v for k, v in o.__dict__.items() if not k.startswith("_")}
                            if hasattr(o, "__dict__")
                            else o
                        )
                        for o in result.observations
                    ]

                    cid = await self._archiver.archive_sweep(
                        sweep_dict, obs_dicts, [], session=session,
                    )
                    if cid:
                        logger.info("IPFS archival: CID %s…", cid[:20])
                except Exception:
                    logger.debug("IPFS archival failed (non-fatal)", exc_info=True)

        # Invalidate Redis response cache (stale data from previous sweep)
        try:
            from services.api.cache import get_cache
            cache = get_cache()
            if cache.redis:
                await cache.invalidate_sweep()
                logger.info("Response cache invalidated")
        except Exception:
            logger.debug("Cache invalidation failed", exc_info=True)

        elapsed = (datetime.now(timezone.utc) - t0).total_seconds()
        logger.info(
            "--- Sweep complete: %d obs, %d/%d sources OK, %.1fs ---",
            result.observation_count,
            len(result.sources_succeeded),
            len(result.sources_queried),
            elapsed,
        )

    # ------------------------------------------------------------------
    # SDR data forwarding
    # ------------------------------------------------------------------

    def _push_sdr_data_to_api(self, observations) -> None:
        """Forward latest SDR observations to the API router for frontend display."""
        try:
            from services.api.routers.sdr import push_spectrum, push_bearings

            # Find the latest HackRF spectrum observation
            for obs in reversed(observations):
                st = obs.source_type if isinstance(obs.source_type, str) else obs.source_type.value
                summary = obs.signal_summary or {}
                if st == "sdr_hackrf" and summary.get("observation_type") != "spectrum_baseline":
                    push_spectrum({
                        "psd_db": summary.get("psd_db", []),
                        "freq_hz": summary.get("freq_hz", []),
                        "center_freq": summary.get("center_frequency_hz", 0),
                        "sample_rate": (obs.metadata or {}).get("sample_rate", 2e6),
                        "timestamp": obs.timestamp_start.isoformat() if obs.timestamp_start else "",
                        "noise_floor_dbm": summary.get("noise_floor_dbm"),
                        "peak_power_dbm": summary.get("peak_power_dbm"),
                    })
                    break

            # Collect KrakenSDR bearing + triangulation observations
            bearings = []
            triangulations = []
            for obs in observations:
                st = obs.source_type if isinstance(obs.source_type, str) else obs.source_type.value
                summary = obs.signal_summary or {}
                if st != "sdr_kraken":
                    continue
                if summary.get("observation_type") == "bearing":
                    bearings.append({
                        "station_lat": obs.lat or 0,
                        "station_lon": obs.lon or 0,
                        "bearing_deg": summary.get("bearing_deg", 0),
                        "frequency_hz": summary.get("frequency_hz", 0),
                        "confidence": obs.confidence_raw or 0,
                        "power_dbm": summary.get("power_dbm", -100),
                        "algorithm": summary.get("algorithm", "MUSIC"),
                    })
                elif summary.get("observation_type") == "triangulation":
                    triangulations.append({
                        "lat": obs.lat or 0,
                        "lon": obs.lon or 0,
                        "error_km": summary.get("error_km", 10),
                        "frequency_hz": summary.get("frequency_hz", 0),
                        "avg_confidence": obs.confidence_raw or 0,
                        "n_bearings": summary.get("n_bearings", 0),
                    })

            if bearings or triangulations:
                push_bearings(bearings, triangulations)

        except Exception as exc:
            logger.debug("SDR data push to API failed: %s", exc)

    # ------------------------------------------------------------------
    # ML scoring
    # ------------------------------------------------------------------

    async def _score_with_ml(
        self, session, sweep_id: str
    ) -> dict:
        """Send sweep observations to the inference service for ML scoring.

        Anomalies above ``ml_threshold`` are persisted as Candidate Events.
        Gracefully returns an empty result if the service is unreachable.
        """
        from services.db.repository import get_observations

        try:
            if self._scorer_client is None:
                self._scorer_client = httpx.AsyncClient(timeout=30.0)

            # Fetch ORM observations and convert to JSON-serialisable dicts
            orm_obs = await get_observations(
                session, sweep_id=sweep_id, limit=5000
            )
            obs_dicts: list[dict] = []
            for obj in orm_obs:
                try:
                    obs_dicts.append(
                        ObservationRead(
                            observation_id=obj.observation_id,
                            source_type=obj.source_type,
                            source_name=obj.source_name,
                            timestamp_start=obj.timestamp_start,
                            timestamp_end=obj.timestamp_end,
                            lat=obj.lat,
                            lon=obj.lon,
                            altitude_m=obj.altitude_m,
                            raw_payload_ref=obj.raw_payload_ref,
                            signal_summary=obj.signal_summary,
                            confidence_raw=obj.confidence_raw,
                            metadata=obj.metadata_,
                            sweep_id=obj.sweep_id,
                            ingested_at=obj.ingested_at,
                        ).model_dump(mode="json")
                    )
                except Exception:
                    continue

            if not obs_dicts:
                return {"anomalies": [], "total_scored": 0}

            resp = await self._scorer_client.post(
                f"{self.inference_url}/score/anomalies",
                json={
                    "observations": obs_dicts,
                    "threshold": self.ml_threshold,
                },
            )
            resp.raise_for_status()
            result = resp.json()

            events_created = 0
            for anomaly in result.get("anomalies", []):
                od = anomaly["observation"]
                sd = anomaly["score"]
                combined = sd["combined_score"]

                tier = (
                    "flash"
                    if combined > 0.85
                    else "priority"
                    if combined > 0.7
                    else "routine"
                )

                ts_start = datetime.fromisoformat(od["timestamp_start"])
                ts_end_raw = od.get("timestamp_end")
                ts_end = (
                    datetime.fromisoformat(ts_end_raw)
                    if ts_end_raw
                    else ts_start
                )

                event = CandidateEventCreate(
                    event_type_candidate=f"ml_anomaly_{od.get('source_type', 'unknown')}",
                    alert_tier=AlertTier(tier),
                    time_window_start=ts_start,
                    time_window_end=ts_end,
                    lat=od.get("lat"),
                    lon=od.get("lon"),
                    source_count=1,
                    domain_count=1,
                    confidence_score=combined,
                    model_version=result.get("model_version", "anomaly_v0.1"),
                    explanation_summary=f"ML anomaly: combined score {combined:.2f}",
                    explanation_detail=sd,
                )
                await insert_candidate_event(session, event)
                events_created += 1

            logger.info(
                "ML scoring: %d scored, %d anomalies, %d events",
                result.get("total_scored", 0),
                result.get("anomaly_count", 0),
                events_created,
            )
            return result

        except httpx.ConnectError:
            logger.warning(
                "Inference service not reachable at %s — ML scoring skipped",
                self.inference_url,
            )
            return {"anomalies": [], "total_scored": 0}
        except Exception as exc:
            logger.error("ML scoring error: %s", exc)
            return {"anomalies": [], "total_scored": 0}

    # ------------------------------------------------------------------
    # Health checks
    # ------------------------------------------------------------------

    async def _health_check_sources(self) -> None:
        """Run a health check on every registered source at startup."""
        logger.info("Running source health checks …")
        for source in self.orchestrator.sources:
            try:
                healthy = await source.health_check()
                tag = "OK" if healthy else "FAIL"
                logger.info("  %-25s %s", source.source_name, tag)
            except Exception as exc:
                logger.warning("  %-25s ERROR (%s)", source.source_name, exc)

    # ------------------------------------------------------------------
    # Shutdown
    # ------------------------------------------------------------------

    async def _cleanup(self) -> None:
        """Release HTTP clients and database connections."""
        if self.orchestrator:
            await self.orchestrator.close_all()
        if self._scorer_client:
            await self._scorer_client.aclose()
        await async_engine.dispose()

    def request_shutdown(self) -> None:
        """Signal the runner to stop after the current cycle finishes."""
        logger.info("Shutdown requested")
        self.running = False
        self._shutdown_event.set()


# ======================================================================
# Entry point
# ======================================================================

def main() -> None:
    """CLI entry point — configures logging and starts the runner."""
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stderr,
    )

    runner = SweepRunner()

    loop = asyncio.new_event_loop()

    # Register signal handlers for graceful shutdown (Unix only)
    if sys.platform != "win32":
        import signal as _signal

        for sig in (_signal.SIGTERM, _signal.SIGINT):
            loop.add_signal_handler(sig, runner.request_shutdown)
    else:
        # On Windows asyncio.run handles KeyboardInterrupt
        pass

    try:
        loop.run_until_complete(runner.start())
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt — shutting down")
        runner.request_shutdown()
        loop.run_until_complete(runner._cleanup())
    finally:
        loop.close()


if __name__ == "__main__":
    main()
