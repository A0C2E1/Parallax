"""Orbital SIGINT Systems — FastAPI application entry point (Layer E)."""

from __future__ import annotations

import asyncio
import logging
import os
import platform
from contextlib import asynccontextmanager

import time as _time

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest

from services.api.auth import Role, get_auth_manager
from services.api.deps import close_redis, get_redis
from services.api.routers import archive, audit, auth_keys, correlation, csi, evaluation, events, flights, geojson, health, historical, keys, maritime, models, nodes, observations, patterns, rules, search, sdr, source_config, sources, sweeps, workflow
from services.db.engine import async_engine

load_dotenv()

logger = logging.getLogger("orbital.api")


# ---------------------------------------------------------------------------
# CORS — restrict to known origins in production
# ---------------------------------------------------------------------------

_cors_env = os.getenv("CORS_ORIGINS", "")
if _cors_env:
    ALLOWED_ORIGINS = [o.strip() for o in _cors_env.split(",") if o.strip()]
else:
    # Default: cluster nodes + local dev
    ALLOWED_ORIGINS = [
        "http://10.0.20.5",         # nexus-admin HTTP
        "http://10.0.20.5:30080",   # nexus-admin NodePort
        "http://10.0.20.5:3000",    # dev server on nexus-admin
        "http://localhost:3000",     # local Vite dev server
        "http://localhost:8768",     # local API (Swagger UI)
    ]


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ---- Startup ----
    logger.info(
        "Starting Orbital SIGINT API on %s (%s)",
        platform.node(),
        platform.platform(),
    )

    # Verify database connectivity
    from sqlalchemy import text as sa_text
    async with async_engine.connect() as conn:
        await conn.execute(sa_text("SELECT 1"))
    logger.info("Database connection established")

    # Verify Redis connectivity
    r = await get_redis()
    await r.ping()
    logger.info("Redis connection established")

    # Start Redis consumer for live sensor data (CSI + Flipper)
    from services.api.redis_consumer import get_consumer

    consumer = get_consumer()
    consumer_task = asyncio.create_task(consumer.start())
    logger.info("Redis observation consumer started")

    # Start CSI intelligence pipeline
    from services.inference.csi_pipeline import CSIPipeline

    csi_pipeline = CSIPipeline()
    csi_task = asyncio.create_task(csi_pipeline.start())
    app.state.csi_pipeline = csi_pipeline
    logger.info("CSI intelligence pipeline started")

    # Start cluster health monitor
    from services.node_health.monitor import get_monitor

    cluster_monitor = get_monitor()
    monitor_task = asyncio.create_task(cluster_monitor.start())
    app.state.cluster_monitor = cluster_monitor
    logger.info("Cluster health monitor started")

    # Initialize response cache
    from services.api.cache import get_cache

    response_cache = get_cache()
    await response_cache.connect()
    app.state.cache = response_cache
    logger.info("Response cache initialized")

    yield

    # ---- Shutdown ----
    logger.info("Shutting down Orbital SIGINT API")
    consumer.stop()
    consumer_task.cancel()
    csi_pipeline.stop()
    csi_task.cancel()
    cluster_monitor.stop()
    monitor_task.cancel()
    try:
        await consumer_task
    except asyncio.CancelledError:
        pass
    try:
        await csi_task
    except asyncio.CancelledError:
        pass
    try:
        await monitor_task
    except asyncio.CancelledError:
        pass
    await response_cache.close()
    await close_redis()
    await async_engine.dispose()
    logger.info("All connections closed")


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Orbital SIGINT Systems API",
    version="0.1.0",
    description="""
## Distributed Multi-Source Anomaly Detection & Event Correlation Platform

This API serves the Orbital SIGINT Systems operator dashboard and provides
programmatic access to all platform capabilities.

### Data Model
- **Observations**: Raw data records from 15+ source types (RF, WiFi CSI, conflict, thermal, flight, maritime, orbital, radiation, environmental)
- **Candidate Events**: Fused hypotheses from rules, ML anomaly detection, and spatiotemporal correlation
- **Historical Reference Events**: Ground truth records for training, replay, and evaluation
- **Sensor Nodes**: Device health tracking for the distributed Pi cluster

### Analytics Pipeline
1. **Deterministic Rules**: 10 rules including cross-domain correlation (always runs)
2. **Anomaly Detection**: Isolation forest, one-class SVM, autoencoder ensemble
3. **WiFi CSI Intelligence**: Presence detection, motion anomaly, environment fingerprinting
4. **Spatiotemporal Correlation**: HDBSCAN clustering + Bayesian fusion + graph linking

### Alert Tiers
- **FLASH** (red): Multi-domain correlation with high confidence. Immediate review required.
- **PRIORITY** (yellow): Strong single-domain or moderate cross-domain. Warrants attention.
- **ROUTINE** (blue): Single source, low-moderate confidence. Pattern analysis.

### Source Types
`rf_flipper`, `wifi_csi`, `historical_conflict`, `iss_ephemeris`, `sdr_hackrf`, `sdr_kraken`,
`api_acled`, `api_gdelt`, `api_firms`, `api_adsb`, `api_ais`, `api_gps_jamming`,
`api_radiation`, `api_noaa`, `api_external`
    """,
    openapi_tags=[
        {"name": "observations", "description": "Raw multi-source observation data. Core data layer ingested from 15+ sources every 15-minute sweep cycle."},
        {"name": "events", "description": "Candidate events generated by rules engine, ML anomaly detection, and spatiotemporal correlation. Tiered as FLASH/PRIORITY/ROUTINE."},
        {"name": "historical", "description": "Historical reference events (ground truth) for model training, replay evaluation, and ISS observability analysis."},
        {"name": "geojson", "description": "Map-optimized GeoJSON endpoints. Server-side geometry construction with raw SQL for minimal latency on the dashboard hot path."},
        {"name": "rules", "description": "Deterministic rules engine — 10 cross-domain rules with enable/disable toggle and evaluation statistics."},
        {"name": "correlation", "description": "Spatiotemporal correlation analysis — HDBSCAN clustering, Bayesian confidence fusion, and graph-based cross-domain linking."},
        {"name": "csi", "description": "WiFi Channel State Information intelligence — presence detection, motion anomaly, and environment fingerprinting via ESP32-S3 sensors."},
        {"name": "sdr", "description": "Software-defined radio management — HackRF One spectrum capture, KrakenSDR direction finding, SDR orchestrator status."},
        {"name": "nodes", "description": "Cluster node health and heartbeat tracking for the 5-node Pi 5 deployment."},
        {"name": "sweeps", "description": "Ingestion sweep cycle management — history, delta analysis, and manual trigger."},
        {"name": "models", "description": "ML model registry — version tracking, deployment status, and inference service health."},
        {"name": "evaluation", "description": "System performance evaluation — replay metrics, historical comparison, and trend analysis."},
        {"name": "health", "description": "System health checks — database, Redis, cluster nodes, pipeline latency."},
        {"name": "workflow", "description": "Operator review workflow — acknowledge, review, audit trail, and review queue management."},
        {"name": "archive", "description": "IPFS archival management — content-addressed sweep storage, replay archives, pin lifecycle, and disaster recovery."},
        {"name": "auth", "description": "API key authentication — create, list, revoke keys, and check current identity (whoami)."},
        {"name": "audit", "description": "Audit log — query and summarize all security-relevant and state-changing operations."},
    ],
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Middleware classes
# ---------------------------------------------------------------------------


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to every response.

    - X-Content-Type-Options: nosniff — prevent MIME type sniffing
    - X-Frame-Options: DENY — prevent clickjacking
    - X-XSS-Protection: 1; mode=block — legacy XSS filter
    - Content-Security-Policy: default-src 'none' — strict CSP for API
    - Referrer-Policy: strict-origin-when-cross-origin — limit referrer leakage
    - Cache-Control: no-store — for authenticated responses (prevent caching secrets)
    """

    async def dispatch(self, request: StarletteRequest, call_next):
        response = await call_next(request)

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'"
        )
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # Prevent browsers from caching authenticated API responses
        if request.headers.get("X-API-Key") or request.query_params.get("api_key"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"

        return response


class TimingMiddleware(BaseHTTPMiddleware):
    """Add X-Response-Time header and log slow requests."""

    async def dispatch(self, request: StarletteRequest, call_next):
        start = _time.monotonic()
        response = await call_next(request)
        duration_ms = (_time.monotonic() - start) * 1000
        response.headers["X-Response-Time"] = f"{duration_ms:.1f}ms"
        if duration_ms > 1000:
            logger.warning(
                "Slow request: %s %s took %.0fms",
                request.method, request.url.path, duration_ms,
            )
        return response


# ---------------------------------------------------------------------------
# Middleware stack
# ---------------------------------------------------------------------------
#
# Starlette processes middleware in REVERSE registration order: the LAST
# middleware added with add_middleware() wraps the outermost layer and runs
# first.  The ordering below therefore reads bottom-to-top:
#
#   Request flow:
#   Client → SecurityHeaders → CORS → GZip → Timing → RequestSize
#          → RateLimit → Audit → Auth injection → Route handler
#
#   Response flow:
#   Route handler → Auth injection → Audit → RateLimit
#          → RequestSize → Timing → GZip → CORS → SecurityHeaders → Client
#
# We register from innermost (closest to the route handler) to outermost.
# ---------------------------------------------------------------------------

# 8 (innermost). Auth state injection — set request.state.user for all
#    downstream middleware and route Depends() to consume.
@app.middleware("http")
async def inject_auth_state(request: StarletteRequest, call_next):
    """Authenticate every request and attach user context to request.state.

    If authentication fails (invalid key, expired, revoked), the user context
    is set to anonymous.  Route-level ``Depends(require_role(...))`` will then
    enforce the actual permission check and raise 401/403 as needed.
    """
    try:
        manager = get_auth_manager()
        user = await manager.authenticate(request)
        request.state.user = user
    except HTTPException:
        request.state.user = {
            "user": "anonymous",
            "role": Role.VIEWER,
            "authenticated": False,
            "key_id": None,
            "key_prefix": "",
        }
    return await call_next(request)

# 7. Audit — record all state-changing requests (POST/PUT/PATCH/DELETE)
if os.getenv("AUDIT_LOGGING_ENABLED", "true").lower() == "true":
    from services.api.audit import AuditMiddleware

    app.add_middleware(AuditMiddleware)

# 6. Rate limiting — per-key / per-IP sliding window (reads request.state.user)
if os.getenv("RATE_LIMITING_ENABLED", "true").lower() == "true":
    from services.api.rate_limit import RateLimitMiddleware

    app.add_middleware(RateLimitMiddleware)

# 5. Request size — reject oversized bodies before parsing
from services.api.validation import RequestSizeMiddleware
app.add_middleware(RequestSizeMiddleware)

# 4. Timing — X-Response-Time header, slow request logging
app.add_middleware(TimingMiddleware)

# 3. GZip — compress responses > 1 KB (70-85% reduction for GeoJSON)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# 2. CORS — restrict to known origins, expose rate-limit headers
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=[
        "X-RateLimit-Limit",
        "X-RateLimit-Remaining",
        "X-RateLimit-Reset",
        "X-Response-Time",
        "X-Cache",
        "X-Total-Count",
    ],
)

# 1 (outermost). Security headers — nosniff, frame-deny, CSP, XSS protection
app.add_middleware(SecurityHeadersMiddleware)


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

app.include_router(observations.router)
app.include_router(csi.router)
app.include_router(events.router)
app.include_router(historical.router)
app.include_router(nodes.router)
app.include_router(sweeps.router)
app.include_router(geojson.router)
app.include_router(flights.router)
app.include_router(maritime.router)
app.include_router(sources.router)
app.include_router(source_config.router)
app.include_router(rules.router)
app.include_router(models.router)
app.include_router(correlation.router)
app.include_router(patterns.router)
app.include_router(evaluation.router)
app.include_router(sdr.router)
app.include_router(search.router)
app.include_router(workflow.router)
app.include_router(archive.router)
app.include_router(auth_keys.router)
app.include_router(keys.router)
app.include_router(audit.router)
app.include_router(health.router)

# Also mount health at root for Docker/K8s probes
app.include_router(health.root_router)
