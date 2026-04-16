#!/bin/bash
# =============================================================================
# TLS Certificate Generation for Orbital SIGINT Cluster
#
# Creates a self-signed Certificate Authority and issues per-service
# certificates with Subject Alternative Names (SANs) for both IP
# addresses and hostnames.
#
# The CA has a 10-year lifetime; service certificates expire after 1 year
# and should be rotated annually via this same script (the CA is reused).
#
# Usage:
#   bash infra/security/generate-certs.sh
#
# Output: infra/security/certs/
#   ca.crt, ca.key           — Certificate Authority
#   api.crt, api.key         — FastAPI service
#   postgres.crt, postgres.key — PostgreSQL
#   redis.crt, redis.key     — Redis
#   inference.crt, inference.key — ML inference service
#   ipfs.crt, ipfs.key       — Kubo IPFS daemon
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CERT_DIR="${SCRIPT_DIR}/certs"
CA_DAYS=3650    # 10 years for CA
CERT_DAYS=365   # 1 year for service certs
KEY_SIZE=4096   # CA key size
SVC_KEY_SIZE=2048  # Service key size (faster handshake on Pi 5)

mkdir -p "$CERT_DIR"

echo "============================================================"
echo "  Orbital SIGINT — TLS Certificate Generation"
echo "============================================================"
echo ""
echo "  Output:   ${CERT_DIR}"
echo "  CA life:  ${CA_DAYS} days"
echo "  Cert life: ${CERT_DAYS} days"
echo ""


# ---------------------------------------------------------------------------
# 1. Certificate Authority
# ---------------------------------------------------------------------------

if [ -f "${CERT_DIR}/ca.key" ] && [ -f "${CERT_DIR}/ca.crt" ]; then
    echo "[1/3] CA already exists — reusing"
    echo "      $(openssl x509 -in "${CERT_DIR}/ca.crt" -noout -enddate 2>/dev/null)"
else
    echo "[1/3] Creating Certificate Authority..."

    openssl genrsa -out "${CERT_DIR}/ca.key" ${KEY_SIZE} 2>/dev/null

    openssl req -x509 -new -nodes \
        -key "${CERT_DIR}/ca.key" \
        -sha256 -days ${CA_DAYS} \
        -out "${CERT_DIR}/ca.crt" \
        -subj "/C=US/ST=Local/L=Cluster/O=Orbital SIGINT Systems/CN=Orbital SIGINT CA"

    chmod 600 "${CERT_DIR}/ca.key"
    echo "      CA key:  ${CERT_DIR}/ca.key"
    echo "      CA cert: ${CERT_DIR}/ca.crt"
fi
echo ""


# ---------------------------------------------------------------------------
# 2. Service certificates
# ---------------------------------------------------------------------------

# Format: SERVICE_NAME="IP1,DNS1,DNS2,..."
# IPs get IP.N SANs, hostnames get DNS.N SANs.
declare -A SERVICES
SERVICES[api]="10.0.20.5,nexus-admin,localhost"
SERVICES[postgres]="10.0.20.3,nexus-master,localhost"
SERVICES[redis]="10.0.20.3,nexus-master,localhost"
SERVICES[inference]="10.0.20.4,nexus-ai,localhost"
SERVICES[ipfs]="10.0.20.11,nexus-storage,localhost"

echo "[2/3] Generating service certificates..."
echo ""

for service in "${!SERVICES[@]}"; do
    echo "  --- ${service} ---"

    IFS=',' read -ra SANS <<< "${SERVICES[$service]}"

    # Build SAN config file
    SAN_CONF="${CERT_DIR}/${service}_san.cnf"
    cat > "${SAN_CONF}" <<SANEOF
[req]
req_extensions = v3_req
distinguished_name = req_dn

[req_dn]

[v3_req]
basicConstraints = CA:FALSE
keyUsage = digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth, clientAuth
subjectAltName = @alt_names

[alt_names]
SANEOF

    ip_idx=1
    dns_idx=1
    for san in "${SANS[@]}"; do
        if [[ ${san} =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
            echo "IP.${ip_idx} = ${san}" >> "${SAN_CONF}"
            ((ip_idx++))
        else
            echo "DNS.${dns_idx} = ${san}" >> "${SAN_CONF}"
            ((dns_idx++))
        fi
    done

    # Generate key
    openssl genrsa -out "${CERT_DIR}/${service}.key" ${SVC_KEY_SIZE} 2>/dev/null

    # Generate CSR
    openssl req -new \
        -key "${CERT_DIR}/${service}.key" \
        -out "${CERT_DIR}/${service}.csr" \
        -subj "/C=US/ST=Local/O=Orbital SIGINT Systems/CN=${service}" \
        -config "${SAN_CONF}" \
        2>/dev/null

    # Sign with CA
    openssl x509 -req \
        -in "${CERT_DIR}/${service}.csr" \
        -CA "${CERT_DIR}/ca.crt" \
        -CAkey "${CERT_DIR}/ca.key" \
        -CAcreateserial \
        -out "${CERT_DIR}/${service}.crt" \
        -days ${CERT_DAYS} \
        -sha256 \
        -extensions v3_req \
        -extfile "${SAN_CONF}" \
        2>/dev/null

    # Cleanup CSR and config
    rm -f "${CERT_DIR}/${service}.csr" "${SAN_CONF}"
    chmod 600 "${CERT_DIR}/${service}.key"

    echo "    cert: ${CERT_DIR}/${service}.crt"
    echo "    key:  ${CERT_DIR}/${service}.key"
    echo "    SANs: ${SERVICES[$service]}"
    echo ""
done


# ---------------------------------------------------------------------------
# 3. Verification
# ---------------------------------------------------------------------------

echo "[3/3] Verifying certificates..."
echo ""

ALL_GOOD=true
for service in "${!SERVICES[@]}"; do
    if openssl verify -CAfile "${CERT_DIR}/ca.crt" "${CERT_DIR}/${service}.crt" > /dev/null 2>&1; then
        EXPIRY=$(openssl x509 -in "${CERT_DIR}/${service}.crt" -noout -enddate 2>/dev/null | sed 's/notAfter=//')
        echo "  ${service}: OK (expires ${EXPIRY})"
    else
        echo "  ${service}: VERIFICATION FAILED"
        ALL_GOOD=false
    fi
done

echo ""

if [ "${ALL_GOOD}" = true ]; then
    echo "============================================================"
    echo "  All certificates generated and verified"
    echo "============================================================"
else
    echo "ERROR: Some certificates failed verification"
    exit 1
fi

echo ""
echo "Next steps:"
echo "  1. Deploy to cluster: bash infra/security/deploy-certs.sh"
echo "  2. Configure services with TLS_CERT_PATH, TLS_KEY_PATH, TLS_CA_PATH"
echo "  3. Restart services"
echo ""
echo "IMPORTANT:"
echo "  - Private keys (*.key) must NOT be committed to git"
echo "  - Rotate service certificates annually"
echo "  - CA key loss = regenerate everything"
