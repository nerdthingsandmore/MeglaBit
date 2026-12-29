"""Check wallet conflict accounting on disposable MeglaBit regtest nodes."""
from decimal import Decimal
import json
from pathlib import Path
import tempfile

from cross_restore import Node
from payment_reorg import connect


def check(sender, receiver, tx, winner, tip, depth):
    for node in (sender, receiver):
        assert node.rpc("getbestblockhash") == tip
        assert node.rpc("gettransaction", tx)["confirmations"] == -depth
        assert tx not in node.rpc("getrawmempool")
        assert node.rpc("getunconfirmedbalance") == 0
    assert receiver.rpc("getbalance") == 0
    assert receiver.rpc("listunspent", 0) == []
    assert sender.rpc("getbalance") == Decimal("24.9999")
    assert sender.rpc("gettransaction", winner)["confirmations"] == depth
    assert winner in sender.rpc("gettransaction", tx)["walletconflicts"]


def run(root, win, win_receiver=False, observe=None, pending=None, competing=None):
    root.mkdir()
    amount = Decimal("1.00000001")
    sender = Node(root/"sender", win)
    receiver = Node(root/"receiver", win_receiver, listen=True)
    branch = Node(root/"branch", listen=True)
    with receiver, branch, sender:
        address = receiver.rpc("getnewaddress")
        change = sender.rpc("getnewaddress")
        miner = branch.rpc("getnewaddress")
        connect(sender, receiver)
        connect(branch, receiver)
        sender.rpc("generatetoaddress", 1, change)
        common = sender.rpc("generatetoaddress", 100, miner)[-1]
        for node in (receiver, branch):
            node.wait(lambda: node.rpc("getbestblockhash") == common)
        assert sender.rpc("getbalance") == 25
        coin, = sender.rpc("listunspent")
        inputs = [{"txid": coin["txid"], "vout": coin["vout"]}]
        outputs = {sender.rpc("getnewaddress"): 24.9999}
        unsigned = sender.rpc("createrawtransaction", json.dumps(inputs), json.dumps(outputs))
        signed = sender.rpc("signrawtransactionwithwallet", unsigned)
        assert signed["complete"]
        branch.rpc("setnetworkactive", "false")
        receiver.wait(lambda: receiver.rpc("getconnectioncount") == 1)
        tx = sender.rpc("sendtoaddress", address, amount)
        receiver.wait(lambda: tx in receiver.rpc("getrawmempool"))
        if pending:
            pending(receiver, tx, address, change, miner)
        stale = receiver.rpc("generatetoaddress", 1, miner)[0]
        sender.wait(lambda: sender.rpc("getbestblockhash") == stale)
        assert receiver.rpc("getbalance") == amount
        if observe:
            observe(receiver, 102, tx, None)
        paid = sender.rpc("gettransaction", tx)
        assert paid["confirmations"] == 1 and paid["fee"] < 0
        assert branch.rpc("getbestblockhash") == common
        assert tx not in branch.rpc("getrawmempool")
        winner = branch.rpc("sendrawtransaction", signed["hex"])
        if competing:
            first, = branch.rpc("generatetoaddress", 1, miner)
            competing(branch, tx, winner)
            longer, = branch.rpc("generatetoaddress", 1, miner)
        else:
            first, longer = branch.rpc("generatetoaddress", 2, miner)
        assert winner in branch.rpc("getblock", first)["tx"]
        branch.rpc("setnetworkactive", "true")
        connect(branch, receiver)
        for node in (receiver, sender):
            node.wait(lambda: node.rpc("getbestblockhash") == longer)
            assert node.rpc("getblockheader", stale)["confirmations"] == -1
        check(sender, receiver, tx, winner, longer, 2)
        if observe:
            observe(receiver, 103, tx, winner)
        print(root.name, "height 103: conflict verified", flush=True)
        tip = receiver.rpc("generatetoaddress", 1, miner)[0]
        for node in (branch, sender):
            node.wait(lambda: node.rpc("getbestblockhash") == tip)
        assert tx not in receiver.rpc("getblock", tip)["tx"]
    with receiver, sender:
        check(sender, receiver, tx, winner, tip, 3)
        if observe:
            observe(receiver, 104, tx, winner)
        print(root.name, "PASS height 104 after restart", tx, winner, flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp)/"Linux", False)
        run(Path(tmp)/"Wine-sender", True)
        run(Path(tmp)/"Wine-receiver", False, True)
