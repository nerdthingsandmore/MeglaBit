"""Render only a private, two-peer, IPv4 loopback regtest configuration."""


def render(p2p, rpc, first, second):
    ports = (p2p, rpc, first, second)
    if any(type(p) is not int or not 1024 <= p <= 65535 for p in ports) or len(set(ports)) != 4:
        raise ValueError('Expected four distinct nonprivileged ports')
    return f"""regtest=1
server=1
listen=1
disablewallet=1
discover=0
dns=0
dnsseed=0
listenonion=0
onlynet=ipv4
printtoconsole=0
dbcache=48
maxmempool=32
[regtest]
bind=127.0.0.1
port={p2p}
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
rpcport={rpc}
connect=0
addnode=127.0.0.1:{first}
addnode=127.0.0.1:{second}
"""
