# WireGuard Mesh — 10.42.0.0/24

The cluster uses a WireGuard mesh VPN for encrypted inter-node communication.
This overlays on top of the physical VLAN 20 network and provides:

- Encrypted service-to-service traffic
- Stable internal addressing independent of physical network changes
- Air-gap capable: WireGuard can route over any transport

## Mesh Topology

| Node          | Physical IP   | WireGuard IP | WireGuard Port | Role                        |
|---------------|---------------|--------------|----------------|-----------------------------|
| nexus-master  | 10.0.20.3     | 10.42.0.1    | 51820          | Database, Redis, Ingestion  |
| nexus-ai      | 10.0.20.4     | 10.42.0.2    | 51820          | ML Inference (Hailo-8L)     |
| nexus-ai2     | 10.0.20.6     | 10.42.0.3    | 51820          | Overflow inference          |
| nexus-storage | 10.0.20.11    | 10.42.0.4    | 51820          | NFS, IQ archive             |
| nexus-admin   | 10.0.20.5     | 10.42.0.5    | 51820          | API, Sources, Frontend      |

Each node has a peer entry for every other node (full mesh).
`PersistentKeepalive = 25` ensures NAT traversal and connection liveness.

## Setup

```bash
# 1. Generate key pairs (run once, from admin machine)
./generate-keys.sh

# 2. Generate per-node configs from keys
./generate-configs.sh

# 3. Deploy to all nodes via SSH
./deploy-wireguard.sh

# 4. Verify mesh
ssh pi@10.0.20.3 'sudo wg show wg0'
```

## File Structure

```
infra/wireguard/
  keys/               # Private/public key pairs (NEVER commit .key files)
    nexus-master.key
    nexus-master.pub
    ...
  configs/            # Generated wg0.conf per node
    nexus-master.conf
    ...
  generate-keys.sh    # Step 1: create key pairs
  generate-configs.sh # Step 2: build configs from keys
  deploy-wireguard.sh # Step 3: push configs and activate
```

## Security Notes

- Private keys (`keys/*.key`) are in `.gitignore` — never commit them
- Public keys (`keys/*.pub`) are safe to commit
- Configs contain private keys — treat `configs/` as sensitive
- In production, use Ansible Vault or sealed secrets instead of files on disk
- WireGuard uses Curve25519 for key exchange, ChaCha20-Poly1305 for encryption

## Troubleshooting

```bash
# Check WireGuard status on a node
sudo wg show wg0

# Check if peers have recent handshakes
sudo wg show wg0 | grep "latest handshake"

# Restart WireGuard
sudo systemctl restart wg-quick@wg0

# Test connectivity across mesh
ping 10.42.0.1  # from any node to nexus-master

# Check routing
ip route | grep 10.42
```
