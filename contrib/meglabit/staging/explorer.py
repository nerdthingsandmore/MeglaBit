"""Generate a self-contained read-only explorer from a small test snapshot."""
import html
import os
import tempfile
from contextlib import closing
import sqlite3
import sys
from pathlib import Path

from index import GENESIS, complete_range, synchronized


def format_amount(value):
    if type(value) is not int or not 0 <= value <= 2100000000000000:
        raise ValueError('invalid indexed amount')
    whole, fraction = divmod(value, 100000000)
    return f'{whole}.{fraction:08d}'


def export(source, dest):
    if dest.is_symlink() or (dest.exists() and dest.samefile(source)):
        raise ValueError('unsafe snapshot destination')
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        page = render(db)
    publish(dest, page)


def publish(dest, page):
    """Publish a complete local page with a same-directory atomic rename."""
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent, prefix='.snapshot-', delete=False) as out:
            temp = Path(out.name)
            out.write(page.encode('utf-8'))
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, dest)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def render(db):
    db.execute('BEGIN')
    if db.execute('SELECT hash FROM blocks WHERE height=0').fetchone() != (GENESIS,):
        raise ValueError('unexpected genesis')
    last, tip = db.execute('SELECT height,hash FROM blocks ORDER BY height DESC LIMIT 1').fetchone()
    if last > 1000:
        raise ValueError('small local snapshots only')
    if not complete_range(db, last):
        raise ValueError('incomplete block range')
    if not synchronized(db, tip, allow_legacy=True):
        raise ValueError('index needs synchronization')
    if db.execute('PRAGMA foreign_key_check').fetchone():
        raise ValueError('orphaned index rows')
    rows = []
    for height, digest, timestamp in db.execute('SELECT height,hash,time FROM blocks ORDER BY height DESC'):
        txs = []
        for txid, in db.execute('SELECT txid FROM txs WHERE height=? ORDER BY txid', (height,)):
            outputs = ''.join(f'<li>{format_amount(value)} MEGB <code>{html.escape(script)}</code></li>'
                              for value, script in db.execute('SELECT value,script FROM outputs WHERE txid=? ORDER BY n', (txid,)))
            if not outputs:
                raise ValueError('transaction missing outputs')
            txs.append(f'<h3>Transaction</h3><code>{html.escape(txid)}</code><ol>{outputs}</ol>')
        if not txs:
            raise ValueError('block missing transactions')
        rows.append(f'<details data-height="{height}"><summary>Block {height} · {last-height+1} confirmations '
                    f'· {len(txs)} transactions</summary><p>Block hash</p><code>{html.escape(digest)}</code>'
                    f'<p>Header time (Unix) {timestamp}</p>{"".join(txs)}</details>')
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>MeglaBit local explorer</title>
<style>body{{background:#081327;color:#eee;font:17px/1.6 system-ui;margin:5% auto;width:min(90%,980px)}}
h1,summary{{color:#ffca60}}code{{overflow-wrap:anywhere;color:#abc8ef}}summary{{padding:16px 0;cursor:pointer}}
input{{box-sizing:border-box;font:inherit;border-radius:8px;width:100%;padding:12px}}
details{{border-bottom:1px solid #40506a}}li code{{display:block}}</style>
<h1>MeglaBit explorer</h1><p>Local regtest snapshot · Block {last} · Test funds only</p>
<code>{html.escape(tip)}</code><p><label>Search by height, block hash, transaction ID or output script
<input type="search" autocomplete="off"></label></p><output aria-live="polite">{len(rows)} blocks</output>
{''.join(rows)}
<script>
const input=document.querySelector('input');
input.oninput=()=>{{
 const q=input.value.trim().toLowerCase();
 let count=0;
 for(const row of document.querySelectorAll('details')){{
   row.hidden=!!q && row.dataset.height!==q && !(q.length>=8 && /^[a-f0-9]+$/.test(q) &&
     Array.from(row.querySelectorAll('code')).some(el=>el.textContent.includes(q)));
   row.open=!!q && !row.hidden;
   if(!row.hidden) count++;
 }}
 document.querySelector('output').textContent=count+' matching blocks';
}};
</script></html>"""


if __name__ == '__main__':
    export(Path(sys.argv[1]), Path(sys.argv[2]))
