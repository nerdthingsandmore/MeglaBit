"""Exercise payment rollback and reconfirmation on three disposable loopback nodes."""
from decimal import Decimal
from pathlib import Path
import tempfile

from cross_restore import Node


def connect(node, peer):
    node.rpc("addnode", peer.endpoint, "onetry")
    node.wait(lambda: any(p["addr"] == peer.endpoint for p in node.rpc("getpeerinfo")))


def run(root, win, win_receiver=False):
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
        branch.rpc("setnetworkactive", "false")
        receiver.wait(lambda: receiver.rpc("getconnectioncount") == 1)
        tx = sender.rpc("sendtoaddress", address, amount)
        receiver.wait(lambda: tx in receiver.rpc("getrawmempool"))
        stale = receiver.rpc("generatetoaddress", 1, miner)[0]
        sender.wait(lambda: sender.rpc("getbestblockhash") == stale)
        assert receiver.rpc("getbalance") == amount
        paid = sender.rpc("gettransaction", tx)
        assert paid["confirmations"] == 1 and paid["fee"] < 0
        assert branch.rpc("getbestblockhash") == common
        assert tx not in branch.rpc("getrawmempool")
        longer = branch.rpc("generatetoaddress", 2, miner)[-1]
        branch.rpc("setnetworkactive", "true")
        connect(branch, receiver)
        for node in (receiver, sender):
            node.wait(lambda: node.rpc("getbestblockhash") == longer)
            node.wait(lambda: tx in node.rpc("getrawmempool"))
            assert node.rpc("gettransaction", tx)["confirmations"] == 0
            assert node.rpc("getblockheader", stale)["confirmations"] == -1
        assert receiver.rpc("getbalance") == 0
        assert receiver.rpc("getunconfirmedbalance") == amount
        print(root.name, "height 103: rollback and pending balance verified", flush=True)
        tip = receiver.rpc("generatetoaddress", 1, miner)[0]
        for node in (branch, sender):
            node.wait(lambda: node.rpc("getbestblockhash") == tip)
        assert receiver.rpc("getblock", tip)["tx"].count(tx) == 1
    with receiver, sender:
        for node in (receiver, sender):
            assert node.rpc("getbestblockhash") == tip
            payment = node.rpc("gettransaction", tx)
            assert payment["confirmations"] == 1 and payment["blockhash"] == tip
            assert tx not in node.rpc("getrawmempool")
        assert receiver.rpc("getbalance") == amount
        assert receiver.rpc("getunconfirmedbalance") == 0
        assert sender.rpc("getbalance") == 25 - amount + paid["fee"]
        print(root.name, "PASS height 104 after restart", tx, paid["fee"], flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp)/"Linux", False)
        run(Path(tmp)/"Wine-sender", True)
        run(Path(tmp)/"Wine-receiver", False, True)
