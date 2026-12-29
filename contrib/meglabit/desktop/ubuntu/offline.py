"""Check the packaged desktop launcher in a dedicated offline runtime."""
from pathlib import Path
import os
import subprocess
import time

assert __debug__ and os.geteuid() != 0
base = Path.home()/'.meglabit-desktop-test'
assert not base.exists()
assert subprocess.run(['./start-regtest', '-server=1'], capture_output=True).returncode == 2
assert not base.exists()
for visit in range(2):
    proc = subprocess.Popen(['./start-regtest'])
    try:
        # Both Qt windows report the same title and NORMAL type. Exclude the
        # 480 x 320 splash on the fixed-size, unscaled Xvfb display.
        deadline = time.monotonic() + 25
        window = None
        while not window and proc.poll() is None and time.monotonic() < deadline:
            windows = subprocess.run(['xdotool', 'search', '--onlyvisible', '--name',
                                      'MeglaBit development.*REGTEST.*TEST FUNDS ONLY'],
                                     timeout=5, text=True, capture_output=True)
            for candidate in windows.stdout.splitlines():
                info = subprocess.run(['xdotool', 'getwindowgeometry', '--shell', candidate],
                                      capture_output=True, timeout=5, text=True)
                if info.returncode != 0:
                    continue
                size = dict(line.split('=', 1) for line in info.stdout.splitlines())
                if int(size['WIDTH']) > 480 and int(size['HEIGHT']) > 320:
                    window = candidate
                    break
            time.sleep(0.1)
        assert window, 'Main window did not appear'
        subprocess.run(['xdotool', 'windowfocus', '--sync', window], check=True, timeout=10)
        time.sleep(2)
        focused = subprocess.check_output(['xdotool', 'getwindowfocus', '-f'], timeout=5, text=True)
        assert focused.strip() == window
        assert (base/'regtest/wallets/wallet.dat').is_file()
        assert not (base/'regtest/.cookie').exists()
        assert base.stat().st_mode & 0o077 == 0
        for name in ('tcp', 'tcp6'):
            path = Path('/proc/net')/name
            if path.exists():
                assert not path.read_text().splitlines()[1:], name
        subprocess.run(['xdotool', 'key', '--delay', '80', '--clearmodifiers', 'ctrl+q'],
                       check=True, timeout=10)
        assert proc.wait(timeout=20) == 0
        print('PASS offline launcher, private wallet, no TCP sockets, clean exit', visit+1, flush=True)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
