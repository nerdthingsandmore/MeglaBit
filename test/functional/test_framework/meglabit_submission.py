"""Resolve an interrupted private gateway submission using two local regtest views."""
import os
import re
import socket
import struct

from .meglabit_gateway import GENESIS
from .meglabit_settlement import Hold, require
from .messages import CBlock, FromHex, ToHex
from .script import CScript


def recover_submission(db, nodes, digest, script):
    """Replay only a queued, verified block at the agreed next height. Never pay."""
    require(__debug__ and os.geteuid() != 0 and socket.if_nameindex() == [(1, 'lo')],
            'requires isolated loopback fixture')
    writer, observer = nodes
    require(writer is not observer and writer.rpc_port != observer.rpc_port, 'same observer')
    require(not db.in_transaction, 'uncommitted changes')
    with db:
        # One local recovery writer. A failed/uncertain RPC leaves the exact bytes queued.
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""SELECT raw,result,height,coinbase,value FROM submissions
            JOIN credits USING(block) JOIN shares ON hash=block
            WHERE block=? AND candidate=1""", (digest,)).fetchone()
        require(row is not None, 'missing candidate')
        raw, status, height, coinbase, value = row
        if status != 'queued':
            return status
        require(1 <= height <= 120 and isinstance(raw, str) and 160 <= len(raw) <= 2_000_000,
                'outside test range')
        require(re.fullmatch('[0-9a-f]+', raw) and len(raw) % 2 == 0, 'invalid block encoding')
        try:
            block = FromHex(CBlock(), raw)
        except (IndexError, ValueError, struct.error, OverflowError) as exc:
            raise Hold('invalid block encoding') from exc
        require(block.nBits == 0x207fffff and block.vtx and ToHex(block) == raw
                and block.is_valid() and block.hash == digest, 'changed candidate')
        reward = block.vtx[0]
        require(reward.hash == coinbase and len(reward.vin) == 1 and reward.vin[0].prevout.hash == 0
                and reward.vin[0].prevout.n == 0xffffffff
                and reward.vin[0].scriptSig.startswith(CScript([height])), 'coinbase mismatch')
        require(reward.vout and reward.vout[0].scriptPubKey == script
                and reward.vout[0].nValue == value and value >= 2500000000
                and all(o.tokenData is None for o in reward.vout)
                and all(o.nValue == 0 and o.scriptPubKey.startswith(b'\x6a') for o in reward.vout[1:]),
                'wrong reward')
        views = []
        for node in nodes:
            info = node.getblockchaininfo()
            require(info['chain'] == 'regtest' and node.getblockhash(0) == GENESIS, 'wrong chain')
            views.append((info['blocks'], info['bestblockhash']))
        require(views[0] == views[1], 'different tips')
        current, tip = views[0]
        require(current >= height-1, 'observers behind')
        if current >= height:
            hashes = [node.getblockhash(height) for node in nodes]
            require(hashes[0] == hashes[1], 'different blocks')
            if hashes[0] == digest:
                require(all(node.getblock(digest, 0) == raw for node in nodes), 'block bytes differ')
                result = 'observed'
            else:
                result = 'superseded'
        elif tip != f'{block.hashPrevBlock:064x}':
            result = 'superseded'
        else:
            proposal = {'mode': 'proposal', 'data': raw}
            # A successful JSON null is rendered as empty output by the command-line client.
            for node in nodes:
                expected = '' if node.use_cli else None
                require(node.getblocktemplate(proposal) == expected, 'proposal refused')
            result = 'sent'
        require(all(node.getbestblockhash() == tip for node in nodes), 'tip changed')
        if result == 'sent':
            expected = '' if writer.use_cli else None
            require(writer.submitblock(raw) == expected, 'submission not confirmed')
        db.execute('UPDATE submissions SET result=?,raw=NULL WHERE block=?', (result, digest))
        return result
