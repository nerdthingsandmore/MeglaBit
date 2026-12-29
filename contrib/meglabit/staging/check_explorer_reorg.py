"""Run with the same package arguments as payment_conflict.py in an empty output directory."""
from pathlib import Path
import sys
import tempfile

from explorer import export
from index import Index

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"desktop"))
from payment_conflict import run


class Reader:
    def __init__(self, node):
        self.node = node

    def __getattr__(self, name):
        return lambda *args: self.node.rpc(name, *args)


def observe(node, height, original, winner):
    reader = Reader(node)
    path = Path("index.sqlite")
    page = Path(f"block-{height}.html")
    index = Index(path)
    try:
        if height == 103:
            # Simulate the tip changing just before commit, after stale rows were deleted.
            race = Reader(node)
            race.getbestblockhash = lambda: reader.getblockhash(101)
            try:
                index.sync(race)
            except RuntimeError as exc:
                assert str(exc) == "tip changed during synchronization"
            else:
                raise AssertionError("accepted inconsistent tip")
            export(path, page)
            assert page.read_bytes() == Path("block-102.html").read_bytes()
            print("Interrupted sync preserved the prior committed snapshot", flush=True)
        assert index.sync(reader) == reader.getblockhash(height)
        assert index.confirmations(original) == int(height == 102)
        if winner:
            assert index.confirmations(winner) == height - 101
            assert not index.db.execute("SELECT 1 FROM outputs WHERE txid=?", (original,)).fetchone()
        assert index.db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert not index.db.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        index.db.close()
    export(path, page)
    text = page.read_text()
    assert (original in text) == (height == 102)
    if winner:
        assert winner in text
    print("Snapshot verified", height, flush=True)


if __name__ == "__main__":
    if any(Path(name).exists() for name in ("index.sqlite", "block-102.html", "block-103.html", "block-104.html")):
        sys.exit("Use a fresh output directory")
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp)/"Linux", False, observe=observe)
