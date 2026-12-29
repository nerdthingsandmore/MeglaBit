"""Private regtest receipt checks. No signing, broadcasting or external service."""
from dataclasses import dataclass
from decimal import Decimal
import json
import os
import re
import socket

from .authproxy import JSONRPCException
from .meglabit_gateway import GENESIS

UNIT = 100_000_000


class Hold(ValueError):
    """Evidence was missing, inconsistent or outside the trial's scope."""


def require(condition, reason):
    if not condition:
        raise Hold(reason)


def units(amount):
    require(type(amount) in (int, Decimal), 'non-decimal amount')
    value = amount * UNIT
    require(0 <= value <= 21_000_000 * UNIT and value == int(value), 'amount range')
    return int(value)


@dataclass(frozen=True)
class Terms:
    # Deliberately synthetic examples, unrelated to any provider's fee schedule.
    fee_bps: int = 125
    transfer_cost: int = 1200
    minimum: int = 100_000_000

    def allocation(self, gross):
        require(all(type(n) is int for n in (gross, self.fee_bps, self.transfer_cost, self.minimum)),
                'integer terms required')
        require(0 < self.fee_bps < 10000 and self.transfer_cost > 0 and self.minimum > 0, 'invalid terms')
        retained = gross*self.fee_bps//10000
        available = gross-retained-self.transfer_cost
        # Equal weights. Assign the odd atomic unit to the first listed slot.
        each, odd = divmod(available, 2)
        require(retained > 0 and each >= self.minimum, 'below threshold')
        return (each+odd, each, retained)


def output_scripts(node, addresses):
    require(len(addresses) == 3, 'recipient count')
    scripts = []
    for addr in addresses:
        require(isinstance(addr, str) and addr.startswith('meglabitreg:'), 'wrong network')
        result = node.validateaddress(addr)
        require(result['isvalid'] and result['address'] == addr, 'invalid recipient')
        script = result['scriptPubKey']
        require(re.fullmatch(r'76a914[0-9a-f]{40}88ac', script), 'unsupported recipient script')
        scripts.append(script)
    require(len(set(scripts)) == 3, 'duplicate recipient script')
    return scripts


def check_reward_outputs(outputs, reward_script):
    require(outputs and outputs[0]['n'] == 0 and
            outputs[0]['scriptPubKey']['hex'] == reward_script, 'wrong reward destination')
    require(all('tokenData' not in out for out in outputs), 'unexpected token output')
    # The functional gateway can pad a short coinbase with null-data outputs.
    require(all(units(out['value']) == 0 and out['scriptPubKey']['hex'].startswith('6a')
                for out in outputs[1:]), 'unexpected secondary reward')


def trace(node, row, reward_script):
    digest, height, coinbase, value = row
    require(node.getblockhash(0) == GENESIS and node.getblockchaininfo()['chain'] == 'regtest', 'wrong network')
    require(1 <= height <= 120, 'outside test range')
    tip = node.getbestblockhash()
    current = node.getblockcount()
    require(current >= height and node.getblockhash(height) == digest, 'reward off chain')
    block = node.getblock(digest, 2)
    tx = block['tx'][0]
    require(tx['txid'] == coinbase and 'coinbase' in tx['vin'][0], 'coinbase mismatch')
    check_reward_outputs(tx['vout'], reward_script)
    stats = node.getblockstats(digest, ['subsidy', 'totalfee'])
    subsidy, fees = units(stats['subsidy']), units(stats['totalfee'])
    require(subsidy == 25*UNIT and value == subsidy+fees == units(tx['vout'][0]['value']),
            'reward amount mismatch')
    require(node.getbestblockhash() == tip and block['confirmations'] == current-height+1, 'unstable tip')
    require(current-height >= 100, 'immature reward')
    return tip, subsidy, fees


def validate_wire(node, raw, coinbase, expected):
    tx = node.decoderawtransaction(raw)
    require(len(tx['vin']) == 1 and tx['vin'][0].get('txid') == coinbase and
            tx['vin'][0].get('vout') == 0, 'wrong funding output')
    require(all('tokenData' not in out for out in tx['vout']), 'unexpected token output')
    outputs = [(out['scriptPubKey']['hex'], units(out['value'])) for out in tx['vout']]
    require(len(outputs) == len(expected) and dict(outputs) == expected, 'output mismatch')
    return tx['txid']


class Receipt:
    """One durable payment intent for a single accepted regtest reward."""
    def __init__(self, db, digest, nodes, reward_script, addresses, terms):
        require(os.geteuid() != 0 and socket.if_nameindex() == [(1, 'lo')], 'loopback test only')
        require(len(nodes) == 2 and nodes[0] is not nodes[1], 'two observers required')
        self.db, self.digest, self.nodes = db, digest, nodes
        self.reward_script, self.addresses, self.terms = reward_script, addresses, terms
        self.db.execute("""CREATE TABLE IF NOT EXISTS payments(
            block TEXT PRIMARY KEY, coinbase TEXT NOT NULL UNIQUE,
            txid TEXT NOT NULL UNIQUE, raw TEXT NOT NULL, contract TEXT NOT NULL)""")

    def evidence(self):
        row = self.db.execute("""SELECT block, height, coinbase, value FROM credits
            JOIN submissions USING(block) JOIN shares ON hash=block
            WHERE block=? AND candidate=1 AND result IN ('sent','observed')""", (self.digest,)).fetchone()
        require(row is not None, 'missing block credit')
        a, b = self.nodes
        result = trace(a, row, self.reward_script)
        require(result == trace(b, row, self.reward_script), 'different observers')
        tip, subsidy, fees = result
        scripts = output_scripts(a, self.addresses)
        require(scripts == output_scripts(b, self.addresses), 'different scripts')
        amounts = self.terms.allocation(row[3])
        outputs = dict(zip(scripts, amounts))
        require(sum(amounts)+self.terms.transfer_cost == row[3], 'unreconciled fees')
        contract = json.dumps([row, self.reward_script, self.addresses, vars(self.terms), outputs],
                              separators=(',', ':'), sort_keys=True)
        return tip, row[2], outputs, contract, subsidy, fees

    def record(self, raw):
        tip, coinbase, outputs, contract, _, _ = self.evidence()
        txid = validate_wire(self.nodes[0], raw, coinbase, outputs)
        require(txid == validate_wire(self.nodes[1], raw, coinbase, outputs), 'different payment ids')
        existing = self.lookup()
        if existing is not None:
            require(existing == (coinbase, txid, raw, contract), 'changed payment intent')
            require(all(n.getbestblockhash() == tip for n in self.nodes), 'unstable tip')
            return txid
        for n in self.nodes:
            funded = n.gettxout(coinbase, 0, True)
            require(funded and funded['coinbase'] and funded['confirmations'] >= 101, 'funding unavailable')
            require(n.testmempoolaccept([raw])[0]['allowed'], 'payment not accepted')
        require(all(n.getbestblockhash() == tip for n in self.nodes), 'unstable tip')
        require(not self.db.in_transaction, 'uncommitted journal')
        with self.db:
            self.db.execute('INSERT INTO payments VALUES(?,?,?,?,?)',
                            (self.digest, coinbase, txid, raw, contract))
        return txid

    def lookup(self):
        return self.db.execute('SELECT coinbase, txid, raw, contract FROM payments WHERE block=?',
                               (self.digest,)).fetchone()

    def inspect(self):
        tip, coinbase, outputs, contract, subsidy, fees = self.evidence()
        stored = self.lookup()
        require(stored is not None, 'no recorded payment')
        old_coinbase, txid, raw, old_contract = stored
        require(coinbase == old_coinbase and contract == old_contract, 'changed contract')
        states = []
        for node in self.nodes:
            require(validate_wire(node, raw, coinbase, outputs) == txid, 'changed transaction')
            try:
                tx = node.getrawtransaction(txid, True)
            except JSONRPCException as exc:
                if exc.error['code'] != -5:
                    raise
                require(node.gettxout(coinbase, 0, True) is not None, 'unknown spend')
                states.append(('prepared', None))
                continue
            require(tx['hex'] == raw, 'different wallet transaction')
            if tx.get('confirmations', 0) > 0:
                block = tx['blockhash']
                header = node.getblockheader(block)
                require(node.getblockhash(header['height']) == block, 'payment off chain')
                states.append(('confirmed', block))
            else:
                require(txid in node.getrawmempool(), 'payment not in mempool')
                states.append(('pending', None))
        require(states[0] == states[1], 'payment disagreement')
        require(all(n.getbestblockhash() == tip for n in self.nodes), 'unstable tip')
        return dict(status=states[0][0], confirmation=states[0][1], txid=txid, subsidy=subsidy,
                    fees=fees, outputs=list(outputs.values()), transfer_cost=self.terms.transfer_cost)
