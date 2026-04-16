#!/usr/bin/env python3
"""Performance benchmarking suite for Orbital SIGINT Systems.

Measures:
- Database query latency for common patterns
- API endpoint response times (with compression, caching)
- GeoJSON generation throughput
- Batch ingestion throughput
- End-to-end latency (observation creation to API availability)

Usage:
    python scripts/evaluation/benchmark.py --all
    python scripts/evaluation/benchmark.py --db-queries
    python scripts/evaluation/benchmark.py --api-endpoints
    python scripts/evaluation/benchmark.py --ingestion-throughput
    python scripts/evaluation/benchmark.py --runs 50 --output-dir docs/evaluation/benchmarks
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import httpx


# ---------------------------------------------------------------------------
# Database query benchmarks
# ---------------------------------------------------------------------------


async def benchmark_db_queries(session, n_runs: int = 20) -> dict:
    """Benchmark common database query patterns."""
    from services.db.repository import (
        count_observations,
        get_candidate_events,
        get_observations,
        get_observations_geojson,
    )

    results = {}

    # 1. List observations — no filters
    results["get_observations_500"] = await _time_async(
        n_runs, get_observations, session, limit=500,
    )

    # 2. List observations — source type filter
    results["get_observations_filtered"] = await _time_async(
        n_runs, get_observations, session, source_type="api_acled", limit=200,
    )

    # 3. List observations — bounding box
    results["get_observations_bbox"] = await _time_async(
        n_runs, get_observations, session, bbox=(30.0, 25.0, 55.0, 42.0), limit=500,
    )

    # 4. Count observations
    results["count_observations"] = await _time_async(
        n_runs, count_observations, session,
    )

    # 5. GeoJSON — server-side construction (hot path)
    results["geojson_2000"] = await _time_async(
        n_runs, get_observations_geojson, session, limit=2000,
    )

    # 6. GeoJSON — filtered
    results["geojson_filtered"] = await _time_async(
        n_runs,
        get_observations_geojson,
        session,
        source_types=["api_acled", "api_gdelt", "api_firms"],
        bbox=(30.0, 25.0, 55.0, 42.0),
        limit=1000,
    )

    # 7. Candidate events
    results["get_events_100"] = await _time_async(
        n_runs, get_candidate_events, session, limit=100,
    )

    return results


# ---------------------------------------------------------------------------
# API endpoint benchmarks
# ---------------------------------------------------------------------------


async def benchmark_api_endpoints(api_url: str, n_runs: int = 20) -> dict:
    """Benchmark API endpoint response times including network + compression."""
    results = {}

    endpoints = [
        ("GET /health", "/health"),
        ("GET /observations?limit=100", "/api/v1/observations?limit=100"),
        ("GET /observations?limit=500", "/api/v1/observations?limit=500"),
        ("GET /events?limit=50", "/api/v1/events?limit=50"),
        ("GET /geojson/observations", "/api/v1/geojson/observations?limit=2000"),
        ("GET /geojson/events", "/api/v1/geojson/events?limit=500"),
        ("GET /geojson/historical", "/api/v1/geojson/historical?limit=1000"),
        ("GET /geojson/iss-track", "/api/v1/geojson/iss-track"),
        ("GET /geojson/heatmap/thermal", "/api/v1/geojson/heatmap/thermal?limit=5000"),
        ("GET /nodes", "/api/v1/nodes"),
        ("GET /sweeps?limit=5", "/api/v1/sweeps?limit=5"),
        ("GET /rules", "/api/v1/rules"),
        ("GET /health/cluster", "/api/v1/health/cluster"),
        ("GET /sdr/status", "/api/v1/sdr/status"),
    ]

    async with httpx.AsyncClient(base_url=api_url, timeout=30.0) as client:
        for name, path in endpoints:
            times = []
            sizes = []
            compressed_sizes = []
            cache_hits = 0
            status = 0

            for _ in range(n_runs):
                start = time.monotonic()
                resp = await client.get(path)
                elapsed = (time.monotonic() - start) * 1000
                times.append(elapsed)
                status = resp.status_code
                sizes.append(len(resp.content))

                # Track compression
                content_encoding = resp.headers.get("content-encoding", "")
                if "gzip" in content_encoding:
                    compressed_sizes.append(len(resp.content))

                # Track cache hits
                if resp.headers.get("x-cache") == "HIT":
                    cache_hits += 1

            results[name] = {
                **_summarize(times),
                "avg_size_kb": round(statistics.mean(sizes) / 1024, 1),
                "compressed": len(compressed_sizes) > 0,
                "cache_hit_rate": round(cache_hits / n_runs, 2),
                "status": status,
            }

    return results


# ---------------------------------------------------------------------------
# Ingestion throughput benchmarks
# ---------------------------------------------------------------------------


async def benchmark_ingestion_throughput(session) -> dict:
    """Benchmark observation insertion throughput at various batch sizes."""
    from services.db.repository import insert_observations_batch
    from services.shared.schemas import ObservationCreate, SourceType

    results = {}

    for batch_size in [100, 500, 1000, 2000]:
        observations = [
            ObservationCreate(
                source_type=SourceType.API_GDELT,
                source_name="benchmark",
                timestamp_start=datetime.now(timezone.utc) - timedelta(seconds=i),
                lat=33.0 + (i % 100) * 0.01,
                lon=35.0 + (i % 100) * 0.01,
                signal_summary={"benchmark": True, "index": i},
                confidence_raw=0.5,
            )
            for i in range(batch_size)
        ]

        start = time.monotonic()
        ids = await insert_observations_batch(session, observations)
        await session.commit()
        elapsed_ms = (time.monotonic() - start) * 1000

        ops_per_sec = batch_size / (elapsed_ms / 1000) if elapsed_ms > 0 else 0
        results[f"batch_{batch_size}"] = {
            "batch_size": batch_size,
            "elapsed_ms": round(elapsed_ms, 1),
            "ops_per_sec": round(ops_per_sec, 0),
            "ms_per_record": round(elapsed_ms / batch_size, 2),
            "records_inserted": len(ids),
        }

    return results


# ---------------------------------------------------------------------------
# End-to-end latency benchmark
# ---------------------------------------------------------------------------


async def benchmark_e2e_latency(api_url: str, n_runs: int = 10) -> dict:
    """Measure end-to-end latency: POST observation → GET it back via API."""
    results = []

    async with httpx.AsyncClient(base_url=api_url, timeout=30.0) as client:
        for _ in range(n_runs):
            obs = {
                "source_type": "api_external",
                "source_name": "benchmark_e2e",
                "timestamp_start": datetime.now(timezone.utc).isoformat(),
                "lat": 33.5,
                "lon": 35.5,
                "signal_summary": {"benchmark": True},
                "confidence_raw": 0.5,
            }

            start = time.monotonic()

            # Create observation
            resp = await client.post("/api/v1/observations", json=obs)
            if resp.status_code != 201:
                continue
            created = resp.json()
            obs_id = created.get("observation_id")
            if not obs_id:
                continue

            # Immediately try to read it back
            resp2 = await client.get(f"/api/v1/observations/{obs_id}")
            elapsed = (time.monotonic() - start) * 1000

            if resp2.status_code == 200:
                results.append(elapsed)

    if not results:
        return {"error": "No successful e2e runs"}

    return {
        **_summarize(results),
        "description": "POST observation + GET by ID (round-trip)",
    }


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------


async def _time_async(n_runs: int, func, *args, **kwargs) -> dict:
    """Time an async function over n_runs and return summary stats."""
    times = []
    for _ in range(n_runs):
        start = time.monotonic()
        await func(*args, **kwargs)
        times.append((time.monotonic() - start) * 1000)
    return _summarize(times)


def _summarize(times: list[float]) -> dict:
    """Compute summary statistics from a list of timings (ms)."""
    if not times:
        return {"mean_ms": 0, "runs": 0}

    sorted_times = sorted(times)
    n = len(sorted_times)

    return {
        "mean_ms": round(statistics.mean(times), 1),
        "median_ms": round(statistics.median(times), 1),
        "p95_ms": round(sorted_times[int(n * 0.95)] if n >= 20 else sorted_times[-1], 1),
        "p99_ms": round(sorted_times[int(n * 0.99)] if n >= 100 else sorted_times[-1], 1),
        "min_ms": round(min(times), 1),
        "max_ms": round(max(times), 1),
        "std_ms": round(statistics.stdev(times), 1) if n > 1 else 0,
        "runs": n,
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


async def main(args):
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )
    logger = logging.getLogger("benchmark")

    from dotenv import load_dotenv

    load_dotenv()

    results = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "config": {"runs": args.runs, "api_url": args.api_url},
        "benchmarks": {},
    }

    # Database queries
    if args.db_queries or args.all:
        logger.info("=== Database Query Benchmarks ===")
        from services.db.engine import async_session_factory

        async with async_session_factory() as session:
            db_results = await benchmark_db_queries(session, n_runs=args.runs)
            results["benchmarks"]["db_queries"] = db_results
            for name, stats in db_results.items():
                logger.info(
                    "  %-30s %6.0fms avg  %6.0fms p95",
                    name, stats["mean_ms"], stats["p95_ms"],
                )

    # API endpoints
    if args.api_endpoints or args.all:
        logger.info("=== API Endpoint Benchmarks ===")
        api_results = await benchmark_api_endpoints(args.api_url, n_runs=args.runs)
        results["benchmarks"]["api_endpoints"] = api_results
        for name, stats in api_results.items():
            cache = " (cached)" if stats.get("cache_hit_rate", 0) > 0.5 else ""
            logger.info(
                "  %-35s %6.0fms avg  %5.1fKB%s",
                name, stats["mean_ms"], stats.get("avg_size_kb", 0), cache,
            )

    # Ingestion throughput
    if args.ingestion or args.all:
        logger.info("=== Ingestion Throughput Benchmarks ===")
        from services.db.engine import async_session_factory

        async with async_session_factory() as session:
            ing_results = await benchmark_ingestion_throughput(session)
            results["benchmarks"]["ingestion"] = ing_results
            for name, stats in ing_results.items():
                logger.info(
                    "  %-20s %6.0f ops/sec  %5.2fms/record",
                    name, stats["ops_per_sec"], stats["ms_per_record"],
                )

    # End-to-end latency
    if args.e2e or args.all:
        logger.info("=== End-to-End Latency ===")
        e2e_results = await benchmark_e2e_latency(args.api_url, n_runs=min(args.runs, 10))
        results["benchmarks"]["e2e_latency"] = e2e_results
        if "mean_ms" in e2e_results:
            logger.info(
                "  POST+GET round-trip: %.0fms avg, %.0fms p95",
                e2e_results["mean_ms"], e2e_results.get("p95_ms", 0),
            )

    # Save results
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = output_dir / f"benchmark_{ts}.json"
    with open(output_path, "w") as f:
        json.dump(results, f, indent=2, default=str)
    logger.info(f"Results saved: {output_path}")

    # Print summary table
    print(f"\n{'=' * 70}")
    print("BENCHMARK SUMMARY")
    print(f"{'=' * 70}")
    for category, benchmarks in results["benchmarks"].items():
        print(f"\n  {category}:")
        for name, stats in benchmarks.items():
            if "mean_ms" in stats:
                p95 = stats.get("p95_ms", stats.get("max_ms", 0))
                print(f"    {name:35s} {stats['mean_ms']:7.0f}ms avg | {p95:7.0f}ms p95")
            elif "ops_per_sec" in stats:
                print(f"    {name:35s} {stats['ops_per_sec']:7.0f} ops/sec | {stats['ms_per_record']:.2f}ms/rec")
    print(f"{'=' * 70}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Performance benchmarking suite")
    parser.add_argument("--all", action="store_true", help="Run all benchmarks")
    parser.add_argument("--db-queries", action="store_true", help="Database query benchmarks")
    parser.add_argument("--api-endpoints", action="store_true", help="API endpoint benchmarks")
    parser.add_argument("--ingestion", action="store_true", help="Ingestion throughput benchmarks")
    parser.add_argument("--e2e", action="store_true", help="End-to-end latency benchmark")
    parser.add_argument("--runs", type=int, default=20, help="Runs per benchmark (default 20)")
    parser.add_argument("--api-url", default="http://localhost:8768", help="API base URL")
    parser.add_argument("--output-dir", default="docs/evaluation/benchmarks", help="Output directory")
    args = parser.parse_args()

    if not any([args.all, args.db_queries, args.api_endpoints, args.ingestion, args.e2e]):
        args.all = True

    asyncio.run(main(args))
