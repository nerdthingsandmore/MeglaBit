"""Capture local regtest compatibility evidence via the current process and its CLI."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(*args):
    return subprocess.check_output(args, text=True, timeout=15).strip()


def prop(key):
    return command("systemctl", "show", "megb-regional.service", "-p", key, "--value")


def check_install(path):
    # Never run a privileged client selected from a service-writable directory.
    assert path.resolve(strict=True) == path and path.is_file()
    for entry in (path, *path.parents):
        st = entry.stat()
        assert st.st_uid == 0 and st.st_mode & 0o022 == 0


def snapshot():
    pid = int(prop('MainPID'))
    assert pid > 1 and prop('ActiveState') == 'active'
    exe = Path('/proc')/str(pid)/'exe'
    binary = exe.resolve(strict=True)
    folder = binary.parent
    base = Path('/opt/meglabit')
    assert binary.name == 'meglabitd'
    assert folder == base/'regional' or folder.parent == base/'versions'
    cli = folder/'meglabit-cli'
    for path in (binary, cli, folder/'SOURCE'):
        check_install(path)

    def rpc(*args):
        return command(cli, '-regtest', '-datadir=/var/lib/megb-regional', '-rpcclienttimeout=5', *args)

    genesis = rpc('getblockhash', '0')
    assert genesis == '7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39'
    info = json.loads(rpc('getblockchaininfo'))
    assert info['chain'] == 'regtest' and info['blocks'] == info['headers']
    tip = info['bestblockhash']
    net = json.loads(rpc('getnetworkinfo'))
    assert net['connections'] > 0 and net['networkactive']
    template = json.loads(rpc('getblocktemplate'))
    assert template['previousblockhash'] == tip and template['height'] == info['blocks']+1
    assert template['bits'] == '207fffff' and int(template['target'], 16) == 0x7fffff << 232
    assert not template['transactions'] and template['coinbasevalue'] == 2500000000
    data = json.loads(rpc('gettxoutsetinfo'))
    assert data['bestblock'] == tip and data['height'] == info['blocks']
    block = json.loads(rpc('getblock', rpc('getblockhash', '102'), '2'))
    fee, = [tx['fee'] for tx in block['tx'] if tx['txid'] ==
            '80658dfeab42b4f849fadf4eb664ce488ef01256dfaf3098f29c43c8d201de63']
    assert fee > 0 and rpc('verifychain', '4', '0') == 'true'
    daemon_hash = digest(exe)
    assert daemon_hash == digest(binary)
    assert int(prop('MainPID')) == pid and rpc('getbestblockhash') == tip
    return dict(source=(folder/'SOURCE').read_text().strip(), daemon=daemon_hash, cli=digest(cli),
                unit=digest(Path(prop('FragmentPath'))), pid=pid, peers=net['connections'],
                restarts=int(prop('NRestarts')), protocol=net['protocolversion'],
                network=dict(genesis=genesis, height=info['blocks'], tip=tip, work=info['chainwork'],
                             utxo=data['hash_serialized_3'], outputs=data['txouts'],
                             target=template['target'], bits=template['bits'], relay_fee=net['relayfee'],
                             payment_fee=fee, next_height=template['height'], reward=template['coinbasevalue']))


if __name__ == '__main__':
    if not __debug__:
        sys.exit('Assertions required')
    print(json.dumps(snapshot(), sort_keys=True))
