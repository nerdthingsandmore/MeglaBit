"""Preserve the existing single-line service command and add a read-only RPC identity."""
from pathlib import Path
import sys

commands = [line for line in Path(sys.argv[1]).read_text().splitlines() if line.startswith('ExecStart=')]
if len(commands) != 1 or not commands[0].startswith('ExecStart=/opt/meglabit/regional/meglabitd -regtest '):
    sys.exit('Unexpected node unit')
if any(opt in commands[0] for opt in ('-conf', '-rpcauth', '-rpcwhitelist', '-rpcuser', '-rpcpassword', '\\')):
    sys.exit('Review existing configuration before adding observer')
print('[Service]')
print('LoadCredential=reader.conf:/etc/megb-watch/reader.conf')
print('ExecStart=')
print(commands[0]+' -conf=%d/reader.conf')
