# Pi Cluster Port Audit
Generated: 2026-04-16 14:28 UTC

## nexus-master (10.0.20.3)

### Listening TCP ports
```
0.0.0.0:111 users:(("rpcbind",pid=698,fd=4),("systemd",pid=1,fd=215))
0.0.0.0:22 users:(("sshd",pid=1215,fd=6))
0.0.0.0:4001 users:(("ipfs",pid=1201,fd=10))
0.0.0.0:5001 users:(("ipfs",pid=1201,fd=20))
0.0.0.0:53 users:(("dnsmasq",pid=1284,fd=5))
0.0.0.0:8080 users:(("ipfs",pid=1201,fd=21))
10.0.20.3:10250 users:(("k3s-server",pid=1281,fd=226))
10.0.20.3:6443 users:(("k3s-server",pid=1281,fd=14))
[::]:111 users:(("rpcbind",pid=698,fd=6),("systemd",pid=1,fd=217))
*:11434 users:(("ollama",pid=1207,fd=3))
127.0.0.1:10010 users:(("containerd",pid=1362,fd=13))
127.0.0.1:10248 users:(("k3s-server",pid=1281,fd=230))
127.0.0.1:10249 users:(("k3s-server",pid=1281,fd=245))
127.0.0.1:10256 users:(("k3s-server",pid=1281,fd=243))
127.0.0.1:10257 users:(("k3s-server",pid=1281,fd=211))
127.0.0.1:10258 users:(("k3s-server",pid=1281,fd=265))
127.0.0.1:10259 users:(("k3s-server",pid=1281,fd=207))
127.0.0.1:631 users:(("cupsd",pid=3865,fd=7))
127.0.0.1:6443 users:(("k3s-server",pid=1281,fd=15))
127.0.0.1:6444 users:(("k3s-server",pid=1281,fd=21))
127.0.0.1:8551 users:(("geth",pid=1391,fd=103))
[::1]:631 users:(("cupsd",pid=3865,fd=6))
[::1]:6443 users:(("k3s-server",pid=1281,fd=16))
[::]:22 users:(("sshd",pid=1215,fd=7))
*:30303 users:(("geth",pid=1391,fd=92))
[::]:4001 users:(("ipfs",pid=1201,fd=11))
[::]:53 users:(("dnsmasq",pid=1284,fd=7))
*:8545 users:(("geth",pid=1391,fd=101))
*:8546 users:(("geth",pid=1391,fd=102))
```

### Listening UDP ports
```
0.0.0.0:111 users:(("rpcbind",pid=698,fd=5),("systemd",pid=1,fd=216))
0.0.0.0:38513 users:(("avahi-daemon",pid=753,fd=14))
0.0.0.0:51820 
0.0.0.0:5353 users:(("avahi-daemon",pid=753,fd=12))
0.0.0.0:5353 users:(("ipfs",pid=1201,fd=12))
0.0.0.0:5353 users:(("ipfs",pid=1201,fd=15))
0.0.0.0:53 users:(("dnsmasq",pid=1284,fd=4))
0.0.0.0:8472 
*:111 users:(("rpcbind",pid=698,fd=7),("systemd",pid=1,fd=218))
*:30303 users:(("geth",pid=1391,fd=93))
*:37508 users:(("avahi-daemon",pid=753,fd=15))
*:51820 
*:5353 users:(("avahi-daemon",pid=753,fd=13))
*:5353 users:(("ipfs",pid=1201,fd=13))
*:5353 users:(("ipfs",pid=1201,fd=16))
*:53 users:(("dnsmasq",pid=1284,fd=6))
```

### Docker containers
```
No Docker or unreachable
```

## nexus-ai (10.0.20.4)

### Listening TCP ports
```
0.0.0.0:111 users:(("rpcbind",pid=684,fd=4),("systemd",pid=1,fd=209))
0.0.0.0:22 users:(("sshd",pid=1208,fd=6))
0.0.0.0:4001 users:(("ipfs",pid=1198,fd=10))
0.0.0.0:5001 users:(("ipfs",pid=1198,fd=20))
0.0.0.0:53 users:(("dnsmasq",pid=1268,fd=5))
0.0.0.0:8080 users:(("ipfs",pid=1198,fd=21))
0.0.0.0:8090 users:(("llama-server",pid=1247,fd=3))
*:10250 users:(("k3s-agent",pid=1257,fd=44))
[::]:111 users:(("rpcbind",pid=684,fd=6),("systemd",pid=1,fd=211))
127.0.0.1:10010 users:(("containerd",pid=1359,fd=13))
127.0.0.1:10248 users:(("k3s-agent",pid=1257,fd=43))
127.0.0.1:10249 users:(("k3s-agent",pid=1257,fd=30))
127.0.0.1:10256 users:(("k3s-agent",pid=1257,fd=25))
127.0.0.1:631 users:(("cupsd",pid=3007,fd=7))
127.0.0.1:6444 users:(("k3s-agent",pid=1257,fd=6))
127.0.0.1:8551 users:(("geth",pid=1339,fd=118))
[::1]:631 users:(("cupsd",pid=3007,fd=6))
[::1]:6444 users:(("k3s-agent",pid=1257,fd=7))
[::]:22 users:(("sshd",pid=1208,fd=7))
*:30303 users:(("geth",pid=1339,fd=93))
[::]:4001 users:(("ipfs",pid=1198,fd=11))
[::]:53 users:(("dnsmasq",pid=1268,fd=7))
*:8545 users:(("geth",pid=1339,fd=104))
*:8546 users:(("geth",pid=1339,fd=117))
```

### Listening UDP ports
```
0.0.0.0:111 users:(("rpcbind",pid=684,fd=5),("systemd",pid=1,fd=210))
0.0.0.0:41243 users:(("avahi-daemon",pid=731,fd=14))
0.0.0.0:51820 
0.0.0.0:5353 users:(("avahi-daemon",pid=731,fd=12))
0.0.0.0:5353 users:(("ipfs",pid=1198,fd=12))
0.0.0.0:5353 users:(("ipfs",pid=1198,fd=14))
0.0.0.0:53 users:(("dnsmasq",pid=1268,fd=4))
0.0.0.0:8472 
*:111 users:(("rpcbind",pid=684,fd=7),("systemd",pid=1,fd=212))
*:30303 users:(("geth",pid=1339,fd=95))
*:46813 users:(("avahi-daemon",pid=731,fd=15))
*:51820 
*:5353 users:(("avahi-daemon",pid=731,fd=13))
*:5353 users:(("ipfs",pid=1198,fd=13))
*:5353 users:(("ipfs",pid=1198,fd=15))
*:53 users:(("dnsmasq",pid=1268,fd=6))
```

### Docker containers
```
No Docker or unreachable
```

## nexus-ai2 (10.0.20.6)

### Listening TCP ports
```
0.0.0.0:111 users:(("rpcbind",pid=636,fd=4),("systemd",pid=1,fd=199))
0.0.0.0:22 users:(("sshd",pid=985,fd=6))
[::]:111 users:(("rpcbind",pid=636,fd=6),("systemd",pid=1,fd=201))
127.0.0.1:631 users:(("cupsd",pid=7319,fd=7))
[::1]:631 users:(("cupsd",pid=7319,fd=6))
[::]:22 users:(("sshd",pid=985,fd=7))
```

### Listening UDP ports
```
0.0.0.0:111 users:(("rpcbind",pid=636,fd=5),("systemd",pid=1,fd=200))
0.0.0.0:5353 users:(("avahi-daemon",pid=680,fd=12))
0.0.0.0:58382 users:(("avahi-daemon",pid=680,fd=14))
*:111 users:(("rpcbind",pid=636,fd=7),("systemd",pid=1,fd=202))
*:44439 users:(("avahi-daemon",pid=680,fd=15))
*:5353 users:(("avahi-daemon",pid=680,fd=13))
```

### Docker containers
```
No Docker or unreachable
```

## nexus-storage (10.0.20.11)

### Listening TCP ports
```
0.0.0.0:111 users:(("rpcbind",pid=746,fd=4),("systemd",pid=1,fd=214))
0.0.0.0:2049 
0.0.0.0:22 users:(("sshd",pid=1245,fd=6))
0.0.0.0:33433 users:(("rpc.mountd",pid=1508,fd=5))
0.0.0.0:4001 users:(("ipfs",pid=1230,fd=10))
0.0.0.0:40901 
0.0.0.0:44809 users:(("rpc.mountd",pid=1508,fd=13))
0.0.0.0:5001 users:(("ipfs",pid=1230,fd=19))
0.0.0.0:53 users:(("dnsmasq",pid=1527,fd=5))
0.0.0.0:54983 users:(("rpc.statd",pid=1553,fd=9))
0.0.0.0:60665 users:(("rpc.mountd",pid=1508,fd=9))
0.0.0.0:8080 users:(("ipfs",pid=1230,fd=20))
*:10250 users:(("k3s-agent",pid=1516,fd=44))
[::]:111 users:(("rpcbind",pid=746,fd=6),("systemd",pid=1,fd=216))
127.0.0.1:10010 users:(("containerd",pid=1926,fd=13))
127.0.0.1:10248 users:(("k3s-agent",pid=1516,fd=47))
127.0.0.1:10249 users:(("k3s-agent",pid=1516,fd=27))
127.0.0.1:10256 users:(("k3s-agent",pid=1516,fd=25))
127.0.0.1:631 users:(("cupsd",pid=2644,fd=7))
127.0.0.1:6444 users:(("k3s-agent",pid=1516,fd=6))
127.0.0.1:8551 users:(("geth",pid=2061,fd=125))
[::1]:631 users:(("cupsd",pid=2644,fd=6))
[::1]:6444 users:(("k3s-agent",pid=1516,fd=7))
[::]:2049 
[::]:22 users:(("sshd",pid=1245,fd=7))
*:30303 users:(("geth",pid=2061,fd=95))
[::]:34171 
[::]:35375 users:(("rpc.statd",pid=1553,fd=11))
[::]:4001 users:(("ipfs",pid=1230,fd=11))
[::]:42753 users:(("rpc.mountd",pid=1508,fd=15))
[::]:49239 users:(("rpc.mountd",pid=1508,fd=11))
[::]:53 users:(("dnsmasq",pid=1527,fd=7))
[::]:57297 users:(("rpc.mountd",pid=1508,fd=7))
*:8545 users:(("geth",pid=2061,fd=122))
*:8546 users:(("geth",pid=2061,fd=123))
```

### Listening UDP ports
```
0.0.0.0:111 users:(("rpcbind",pid=746,fd=5),("systemd",pid=1,fd=215))
0.0.0.0:37417 users:(("rpc.statd",pid=1553,fd=8))
0.0.0.0:38622 users:(("rpc.mountd",pid=1508,fd=4))
0.0.0.0:45889 
0.0.0.0:49571 users:(("rpc.mountd",pid=1508,fd=8))
0.0.0.0:51820 
0.0.0.0:52513 users:(("rpc.mountd",pid=1508,fd=12))
0.0.0.0:5353 users:(("avahi-daemon",pid=752,fd=12))
0.0.0.0:5353 users:(("ipfs",pid=1230,fd=12))
0.0.0.0:5353 users:(("ipfs",pid=1230,fd=14))
0.0.0.0:53 users:(("dnsmasq",pid=1527,fd=4))
0.0.0.0:59609 users:(("avahi-daemon",pid=752,fd=14))
0.0.0.0:8472 
*:111 users:(("rpcbind",pid=746,fd=7),("systemd",pid=1,fd=217))
127.0.0.1:881 users:(("rpc.statd",pid=1553,fd=5))
*:30303 users:(("geth",pid=2061,fd=97))
*:34265 users:(("avahi-daemon",pid=752,fd=15))
*:35378 
*:46719 users:(("rpc.statd",pid=1553,fd=10))
*:50750 users:(("rpc.mountd",pid=1508,fd=14))
*:51197 users:(("rpc.mountd",pid=1508,fd=6))
*:51820 
*:5353 users:(("avahi-daemon",pid=752,fd=13))
*:5353 users:(("ipfs",pid=1230,fd=13))
*:5353 users:(("ipfs",pid=1230,fd=15))
*:53 users:(("dnsmasq",pid=1527,fd=6))
*:58273 users:(("rpc.mountd",pid=1508,fd=10))
```

### Docker containers
```
No Docker or unreachable
```

## nexus-admin (10.0.10.5) [LOCAL]

### Listening TCP ports
```
0.0.0.0:111 users:(("rpcbind",pid=705,fd=4),("systemd",pid=1,fd=189))
0.0.0.0:22 users:(("sshd",pid=1234,fd=6))
0.0.0.0:4001 users:(("ipfs",pid=1221,fd=10))
0.0.0.0:5001 users:(("ipfs",pid=1221,fd=14))
0.0.0.0:53 users:(("dnsmasq",pid=1297,fd=5))
0.0.0.0:8080 users:(("ipfs",pid=1221,fd=15))
0.0.0.0:8765 users:(("python3",pid=1227,fd=7))
0.0.0.0:8766 users:(("python3",pid=1227,fd=6))
0.0.0.0:8768 users:(("python3",pid=1582,fd=4),("python3",pid=1228,fd=4))
0.0.0.0:8880 users:(("python3",pid=1278,fd=5))
*:10250 users:(("k3s-agent",pid=1289,fd=46))
[::]:111 users:(("rpcbind",pid=705,fd=6),("systemd",pid=1,fd=191))
127.0.0.1:10010 users:(("containerd",pid=2676,fd=13))
127.0.0.1:10248 users:(("k3s-agent",pid=1289,fd=43))
127.0.0.1:10249 users:(("k3s-agent",pid=1289,fd=32))
127.0.0.1:10256 users:(("k3s-agent",pid=1289,fd=30))
127.0.0.1:41655 users:(("containerd",pid=1232,fd=9))
127.0.0.1:631 users:(("cupsd",pid=1220,fd=7))
127.0.0.1:6444 users:(("k3s-agent",pid=1289,fd=6))
[::1]:631 users:(("cupsd",pid=1220,fd=6))
[::1]:6444 users:(("k3s-agent",pid=1289,fd=7))
[::]:22 users:(("sshd",pid=1234,fd=7))
[::]:4001 users:(("ipfs",pid=1221,fd=11))
[::]:53 users:(("dnsmasq",pid=1297,fd=7))
```

### Listening UDP ports
```
0.0.0.0:111 users:(("rpcbind",pid=705,fd=5),("systemd",pid=1,fd=190))
0.0.0.0:51595 users:(("avahi-daemon",pid=774,fd=14))
0.0.0.0:51820 
0.0.0.0:5353 users:(("avahi-daemon",pid=774,fd=12))
0.0.0.0:53 users:(("dnsmasq",pid=1297,fd=4))
0.0.0.0:8472 
*:111 users:(("rpcbind",pid=705,fd=7),("systemd",pid=1,fd=192))
224.0.0.251:5353 users:(("chromium",pid=3139,fd=170))
224.0.0.251:5353 users:(("chromium",pid=3139,fd=273))
224.0.0.251:5353 users:(("chromium",pid=3139,fd=274))
*:37205 users:(("avahi-daemon",pid=774,fd=15))
*:51820 
*:5353 users:(("avahi-daemon",pid=774,fd=13))
*:53 users:(("dnsmasq",pid=1297,fd=6))
```

### Docker containers
```
No Docker
```

## K3s Cluster State
```
NAME            STATUS   ROLES           AGE   VERSION        INTERNAL-IP   EXTERNAL-IP   OS-IMAGE                       KERNEL-VERSION         CONTAINER-RUNTIME
nexus-admin     Ready    <none>          47d   v1.34.4+k3s1   10.0.10.5     <none>        Debian GNU/Linux 13 (trixie)   6.12.62+rpt-rpi-2712   containerd://2.1.5-k3s1
nexus-ai        Ready    <none>          60d   v1.34.4+k3s1   10.0.20.4     <none>        Debian GNU/Linux 13 (trixie)   6.12.62+rpt-rpi-2712   containerd://2.1.5-k3s1
nexus-master    Ready    control-plane   67d   v1.34.3+k3s3   10.0.20.3     <none>        Debian GNU/Linux 13 (trixie)   6.12.62+rpt-rpi-2712   containerd://2.1.5-k3s1
nexus-storage   Ready    <none>          47d   v1.34.3+k3s3   10.0.20.11    <none>        Debian GNU/Linux 13 (trixie)   6.12.62+rpt-rpi-2712   containerd://2.1.5-k3s1
```

### All namespaces
```
NAME              STATUS   AGE
default           Active   67d
kube-node-lease   Active   67d
kube-public       Active   67d
kube-system       Active   67d
```

### All pods across namespaces
```
NAMESPACE     NAME                                      READY   STATUS    RESTARTS        AGE   IP           NODE           NOMINATED NODE   READINESS GATES
kube-system   coredns-67d69c9b5b-rcmtz                  1/1     Running   4 (4d19h ago)   62d   10.42.0.18   nexus-master   <none>           <none>
kube-system   local-path-provisioner-546dfc6456-qhnbw   1/1     Running   4 (4d19h ago)   62d   10.42.0.16   nexus-master   <none>           <none>
kube-system   metrics-server-7b9c9c4b9c-m4jsf           1/1     Running   6 (4d19h ago)   67d   10.42.0.17   nexus-master   <none>           <none>
```

### Existing NodePort services (these are our conflict risk)
```
None found
```

### Existing Helm releases
```
bash: line 1: helm: command not found
Helm not installed or no releases
```

### Existing PersistentVolumes
```
No resources found
```

## NFS exports on nexus-storage
```
/mnt/nexus-nas	10.0.20.0/24(sync,wdelay,hide,no_subtree_check,sec=sys,rw,secure,no_root_squash,no_all_squash)
/mnt/nexus-nas	10.0.10.0/24(sync,wdelay,hide,no_subtree_check,sec=sys,rw,secure,no_root_squash,no_all_squash)
```

## Existing orbital-sigint namespace (if any)
```
No resources found in orbital-sigint namespace.
```
