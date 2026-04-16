#!/usr/bin/env bash
#
# run_initial_import.sh — Run the full initial data import workflow.
#
# 1. Sweep: GDELT + CelesTrak (always), ACLED + FIRMS (if configured)
# 2. Import historical CSV/JSON files from data/reference/
# 3. Compute ISS orbital geometry for imported historical events
# 4. Print database summary
#
# Usage:
#   ./scripts/import/run_initial_import.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }

cd "$PROJECT_ROOT"

# Activate venv if available
if [ -f .venv/bin/activate ]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
fi

echo ""
echo "  ╔══════════════════════════════════════════╗"
echo "  ║   ORBITAL SIGINT — Initial Data Import   ║"
echo "  ╚══════════════════════════════════════════╝"
echo ""

# -------------------------------------------------------------------
# Step 1: Run a single source sweep
# -------------------------------------------------------------------
info "[1/4] Running source sweep..."

python3 -c "
import asyncio, logging, os, sys
sys.path.insert(0, '.')
from dotenv import load_dotenv
load_dotenv()
logging.basicConfig(level='INFO', format='%(levelname)-5s [%(name)s] %(message)s')

async def run_once():
    from services.sources.runner import SweepRunner
    from services.sources.sweep import SweepOrchestrator
    from services.db.engine import async_session_factory
    from services.db.repository import insert_observations_batch, insert_sweep_record, complete_sweep_record

    runner = SweepRunner()
    sources = runner._build_sources()
    orch = SweepOrchestrator(sources)
    result = await orch.run_sweep()

    async with async_session_factory() as session:
        await insert_sweep_record(session, result.sweep_id, result.sources_queried)
        if result.observations:
            for obs in result.observations:
                obs.sweep_id = result.sweep_id
            await insert_observations_batch(session, result.observations)
        await complete_sweep_record(
            session, result.sweep_id,
            result.sources_succeeded, result.sources_failed,
            result.observation_count
        )
        await session.commit()

    print(f'  Sweep complete: {result.observation_count} observations from {len(result.sources_succeeded)}/{len(result.sources_queried)} sources')
    await orch.close_all()

asyncio.run(run_once())
"

# -------------------------------------------------------------------
# Step 2: Import historical datasets
# -------------------------------------------------------------------
info "[2/4] Importing historical datasets from data/reference/..."

IMPORTED=0
for f in data/reference/*.csv data/reference/*.json; do
    [ -f "$f" ] || continue
    BASENAME=$(basename "$f")
    PROVENANCE="${BASENAME%.*}"
    EXT="${BASENAME##*.}"

    if [ "$EXT" = "csv" ]; then
        FORMAT="generic_csv"
    else
        FORMAT="sipri"
    fi

    info "  Importing $BASENAME (format=$FORMAT, provenance=$PROVENANCE)..."
    python3 scripts/import/import_historical.py \
        --file "$f" \
        --format "$FORMAT" \
        --provenance "$PROVENANCE" \
        --certainty reported \
        --columns date=date lat=latitude lon=longitude event_type=event_type \
        2>/dev/null || warn "  Failed to import $BASENAME (check column names)"
    IMPORTED=$((IMPORTED + 1))
done

if [ "$IMPORTED" -eq 0 ]; then
    warn "No files found in data/reference/. Place CSV/JSON files there for import."
fi

# -------------------------------------------------------------------
# Step 3: Compute ISS orbital geometry
# -------------------------------------------------------------------
info "[3/4] Computing ISS orbital geometry for historical events..."

python3 scripts/import/compute_iss_geometry.py --batch-size 200 2>/dev/null || warn "ISS geometry computation failed (sgp4 required)"

# -------------------------------------------------------------------
# Step 4: Database summary
# -------------------------------------------------------------------
info "[4/4] Database summary:"

python3 -c "
import asyncio, sys
sys.path.insert(0, '.')
from dotenv import load_dotenv
load_dotenv()

async def summary():
    from services.db.engine import async_session_factory
    from sqlalchemy import text

    async with async_session_factory() as s:
        tables = ['observations', 'historical_reference_events', 'candidate_events', 'sensor_nodes', 'sweep_records']
        for table in tables:
            r = await s.execute(text(f'SELECT count(*) FROM {table}'))
            print(f'  {table}: {r.scalar()} rows')

        r = await s.execute(text('SELECT source_type, count(*) c FROM observations GROUP BY source_type ORDER BY c DESC'))
        rows = r.all()
        if rows:
            print('  Observations by source:')
            for row in rows:
                print(f'    {row[0]}: {row[1]}')

        r = await s.execute(text(
            \"SELECT count(*) FROM historical_reference_events WHERE iss_geometry IS NOT NULL AND iss_geometry != '{}'::jsonb\"
        ))
        print(f'  Historical events with ISS geometry: {r.scalar()}')

asyncio.run(summary())
"

echo ""
echo "  ╔══════════════════════════════════════════╗"
echo "  ║   Import complete                        ║"
echo "  ╠══════════════════════════════════════════╣"
echo "  ║   Start the dashboard:                   ║"
echo "  ║   ./scripts/setup/dev-start.sh           ║"
echo "  ╚══════════════════════════════════════════╝"
echo ""
