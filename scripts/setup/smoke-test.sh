#!/bin/bash
# =============================================================================
# Quick Smoke Test — Orbital SIGINT Systems
#
# Lightweight test that can be run anytime to verify system health.
# Only requires HTTP access to the API — no SSH needed.
#
# Usage:
#   bash scripts/setup/smoke-test.sh
#   API_URL=http://localhost:8768 bash scripts/setup/smoke-test.sh
# =============================================================================
set -euo pipefail

API="${API_URL:-http://10.0.20.5:30768}"

echo ""
echo "=== Orbital SIGINT — Smoke Test ==="
echo "API: $API"
echo ""

# ---- Health ----
echo "--- System Health ---"
curl -sf "$API/health" | python3 -m json.tool 2>/dev/null || echo "  FAILED to reach API"
echo ""

# ---- Observations ----
echo "--- Observations ---"
curl -sf "$API/api/v1/observations?limit=5" | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
    print(f'  {len(d)} observation(s) returned')
    for o in d[:3]:
        src = o.get('source_type', '?')
        ts = o.get('timestamp_start', '?')[:19]
        conf = o.get('confidence_raw')
        conf_str = f' conf={conf:.2f}' if conf else ''
        print(f'    [{src}] {ts}{conf_str}')
except: print('  No observations or parse error')
" 2>/dev/null
echo ""

# ---- Events ----
echo "--- Candidate Events ---"
curl -sf "$API/api/v1/events?limit=5" | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
    print(f'  {len(d)} event(s)')
    for e in d[:3]:
        tier = e.get('alert_tier', '?')
        etype = e.get('event_type_candidate', '?')
        conf = e.get('confidence_score', 0)
        print(f'    [{tier}] {etype} (conf={conf:.2f})')
except: print('  No events or parse error')
" 2>/dev/null
echo ""

# ---- Nodes ----
echo "--- Sensor Nodes ---"
curl -sf "$API/api/v1/nodes" | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
    print(f'  {len(d)} node(s)')
    for n in d:
        status = n.get('health_status', '?')
        hb = (n.get('last_heartbeat') or '?')[:19]
        print(f'    {n[\"node_id\"]}: {status} (heartbeat: {hb})')
except: print('  No nodes or parse error')
" 2>/dev/null
echo ""

# ---- Rules ----
echo "--- Rules Engine ---"
curl -sf "$API/api/v1/rules" | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
    enabled = sum(1 for r in d if r.get('enabled', False))
    print(f'  {len(d)} rules ({enabled} enabled)')
except: print('  No rules or parse error')
" 2>/dev/null
echo ""

# ---- Source distribution ----
echo "--- Source Distribution ---"
curl -sf "$API/api/v1/geojson/observations?limit=5000" | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
    types = {}
    for f in d.get('features', []):
        t = f.get('properties', {}).get('source_type', '?')
        types[t] = types.get(t, 0) + 1
    total = sum(types.values())
    print(f'  {total} observations across {len(types)} source type(s)')
    for t, c in sorted(types.items(), key=lambda x: -x[1]):
        print(f'    {t}: {c}')
except: print('  No data or parse error')
" 2>/dev/null
echo ""

# ---- Cluster health ----
echo "--- Cluster Health ---"
curl -sf "$API/api/v1/health/cluster" | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
    for k, v in d.items():
        if k.startswith('_'):
            sys_info = v
            db = 'OK' if sys_info.get('db_connection') else 'FAIL'
            redis = 'OK' if sys_info.get('redis_connection') else 'FAIL'
            nfs = 'OK' if sys_info.get('nfs_mounted') else 'FAIL'
            print(f'  System: db={db} redis={redis} nfs={nfs}')
            ls = sys_info.get('last_sweep', 'never')
            if ls: print(f'  Last sweep: {ls[:19]}')
        else:
            health = v.get('health', '?')
            svcs = v.get('services', {})
            svc_str = ', '.join(f'{s}=OK' if info.get('healthy') else f'{s}=DOWN' for s, info in svcs.items())
            print(f'  {k}: {health}' + (f' ({svc_str})' if svc_str else ''))
except: print('  Cluster monitor not available')
" 2>/dev/null
echo ""

# ---- SDR Status ----
echo "--- SDR Status ---"
curl -sf "$API/api/v1/sdr/status" | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
    devices = d.get('devices', {})
    queue = d.get('queue_length', 0)
    print(f'  {len(devices)} device(s), {queue} queued tasks')
    for dev, status in devices.items():
        print(f'    {dev}: {status}')
except: print('  SDR not available')
" 2>/dev/null
echo ""

echo "=== Smoke Test Complete ==="
