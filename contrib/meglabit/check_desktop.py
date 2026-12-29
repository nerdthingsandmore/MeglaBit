"""Disposable Xvfb exercise of the Linux Qt application, peer and wallet RPC."""
import json
import os
from decimal import Decimal
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def wait_for(fn, timeout=40):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if fn():
            return
        time.sleep(0.15)
    raise TimeoutError(str(fn))


class Instance:
    process = None

    def __init__(self, folder, binary, *flags):
        self.root = folder
        self.root.mkdir()
        self.rpcport = port()
        self.options = ['-regtest', '-datadir='+str(folder), '-rpcport='+str(self.rpcport)]
        self.command = [str(binary), *self.options, '-server=1', '-rpcbind=127.0.0.1',
                        '-rpcallowip=127.0.0.1', '-discover=0', '-dnsseed=0', '-connect=0',
                        '-listenonion=0', '-upnp=0', '-natpmp=0', *flags]

    def rpc(self, *args):
        result = subprocess.run([cli, *self.options, *map(str, args)], capture_output=True,
                                text=True, timeout=10, check=True).stdout.strip()
        try:
            return json.loads(result, parse_float=Decimal)
        except ValueError:
            return result

    def start(self):
        with (self.root/'process.log').open('a') as log:
            self.process = subprocess.Popen(self.command, stdout=log, stderr=log)
        def ready():
            if self.process.poll() is not None:
                raise RuntimeError((self.root/'process.log').read_text()[-1200:])
            try:
                return self.rpc('getblockchaininfo')['chain'] == 'regtest'
            except subprocess.CalledProcessError:
                return False
        wait_for(ready)
        assert (self.root/'regtest/.cookie').stat().st_mode & 0o777 == 0o600

    def close(self):
        if self.process and self.process.poll() is None:
            try:
                self.rpc('stop')
                assert self.process.wait(timeout=25) == 0
            finally:
                if self.process.poll() is None:
                    self.process.kill()
                    self.process.wait()


def exercise(root):
    peerport = port()
    gui = Instance(root/'gui', qt, '-listen=0', '-splash=0', '-choosedatadir=0')
    peer = Instance(root/'peer', daemon, '-bind=127.0.0.1:'+str(peerport))
    try:
        peer.start()
        gui.start()
        gui.rpc('addnode', '127.0.0.1:'+str(peerport), 'onetry')
        wait_for(lambda: gui.rpc('getconnectioncount') == 1)
        title = subprocess.check_output(['xdotool', 'search', '--sync', '--onlyvisible',
                                         '--name', 'MeglaBit.*REGTEST', 'getwindowname'],
                                        timeout=15, text=True).strip()
        assert 'TEST FUNDS ONLY' in title
        receive = gui.rpc('getnewaddress')
        assert receive.startswith('meglabitreg:')
        for prefix in ('bitcoincash', 'bchreg', 'meglabit', 'meglabittest'):
            assert not gui.rpc('validateaddress', prefix+':'+receive.split(':')[1])['isvalid']
        target = peer.rpc('getnewaddress')
        gui.rpc('backupwallet', root/'backup.dat')
        gui.rpc('generatetoaddress', 1, receive)
        assert gui.rpc('getwalletinfo')['immature_balance'] == 25
        gui.rpc('generatetoaddress', 100, target)
        wait_for(lambda: peer.rpc('getblockcount') == 101)
        assert gui.rpc('getbalance') == 25
        gui.close()
        wallet = gui.root/'regtest/wallets/wallet.dat'
        wallet.rename(wallet.with_suffix('.previous'))
        shutil.copy2(root/'backup.dat', wallet)
        gui.start()
        assert gui.rpc('getbalance') == 25
        gui.rpc('addnode', '127.0.0.1:'+str(peerport), 'onetry')
        wait_for(lambda: gui.rpc('getconnectioncount') > 0)
        sockfile = next((root/'runtime').glob('MeglaBitQt-regtest*'))
        assert sockfile.stat().st_mode & 0o077 == 0
        with socket.socket(socket.AF_UNIX) as partial:
            partial.settimeout(6)
            partial.connect(str(sockfile))
            partial.sendall(b'\0')
            assert partial.recv(1) == b''
        subprocess.run([str(qt), *gui.options, target+'?amount=1.00000001&label=DesktopTest'],
                       check=True, timeout=12)
        time.sleep(1)
        assert gui.rpc('getbalance') == 25
        window_id = subprocess.check_output(['xdotool', 'search', '--onlyvisible', '--name',
                                             'MeglaBit.*REGTEST'], text=True).splitlines()[0]
        geometry = subprocess.check_output(['xdotool', 'getwindowgeometry', '--shell', window_id], text=True)
        fields = dict(line.split('=', 1) for line in geometry.splitlines())
        area = ','.join(fields[key] for key in ('X', 'Y', 'WIDTH', 'HEIGHT'))
        subprocess.run(['scrot', '-o', '-a', area, str(out/'request.png')], check=True)
        sent = gui.rpc('sendtoaddress', target, '1.00000001')
        wait_for(lambda: sent in peer.rpc('getrawmempool'))
        peer.rpc('generatetoaddress', 1, target)
        wait_for(lambda: gui.rpc('getblockcount') == 102)
        tx = gui.rpc('gettransaction', sent)
        assert tx['amount'] == Decimal('-1.00000001') and tx['fee'] < 0
        assert peer.rpc('gettransaction', sent)['amount'] == Decimal('1.00000001')
        balance = gui.rpc('getbalance')
        assert balance == Decimal('23.99999999') + tx['fee']
        gui.close()
        gui.start()
        assert gui.rpc('getbalance') == balance
        assert gui.rpc('gettransaction', sent)['confirmations'] == 1
        watch = peer.rpc('getnewaddress')
        gui.rpc('importaddress', watch, 'read-only', 'false')
        info = gui.rpc('getaddressinfo', watch)
        assert info['iswatchonly'] and not info['ismine']
        assert not (root/'.bitcoin').exists()
        assert (root/'.config/MeglaBit').is_dir()
        print(json.dumps(dict(title=title, height=102, peer_confirmed=True,
                              amount='1.00000001', fee=str(tx['fee']), backup_restored=True,
                              restarted=True, watch_only=True, txid=sent, partial_ipc_closed=True)))
    finally:
        try:
            gui.close()
        finally:
            peer.close()


if __name__ == '__main__':
    qt, cli, daemon, out = (Path(arg).resolve(strict=True) for arg in sys.argv[1:])
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'runtime').mkdir(mode=0o700)
        os.environ.update(HOME=tmp, XDG_CONFIG_HOME=str(root/'.config'),
                          XDG_RUNTIME_DIR=str(root/'runtime'), QT_QPA_PLATFORM='xcb')
        try:
            exercise(root)
        except Exception:
            subprocess.run(['scrot', '-o', str(out/'failure.png')])
            for logfile in root.glob('*/process.log'):
                print(logfile.read_text()[-700:], file=sys.stderr)
            raise
