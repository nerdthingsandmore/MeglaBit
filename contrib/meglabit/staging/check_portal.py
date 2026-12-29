"""Exercise the frozen file and the ephemeral loopback-only HTTP adapter."""
from contextlib import closing, contextmanager
from dataclasses import replace
from http.client import HTTPConnection
import json
import os
from pathlib import Path
from shutil import copyfile
import socket
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time

from playwright.sync_api import sync_playwright

from history import Observation, cashaddr
from portal import Portal, Quota, archive, markup


@contextmanager
def serve(path, observe, quota=None):
    with Portal(path, observe, quota) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join(3)


def fetch(port, target, code=200, method='GET', headers=None):
    conn = HTTPConnection('127.0.0.1', port, timeout=5)
    try:
        conn.request(method, target, headers=headers or {})
        reply = conn.getresponse()
        assert reply.status == code, (target, reply.status, code)
        assert reply.getheader('Cache-Control') == 'no-store'
        assert reply.getheader('Referrer-Policy') == 'no-referrer'
        assert 'frame-ancestors' in reply.getheader('Content-Security-Policy')
        assert reply.getheader('X-Content-Type-Options') == 'nosniff'
        if code == 429:
            assert reply.getheader('Retry-After') == '1'
        body = reply.read()
        if target == '/' and code == 200:
            return body
        return json.loads(body)
    finally:
        conn.close()


def controls(db, obs, data):
    with serve(db, lambda: obs, Quota(2, 0)) as port:
        for code in [200, 200, 429]:
            fetch(port, '/healthz', code)
    state = [obs]
    with serve(db, lambda: state[0]) as port:
        fetch(port, '/v1/tip', 400, headers={'Host': 'example.invalid'})
        fetch(port, '/v1/tip', 400, headers={'Content-Length': '1234'})
        for method in ['POST', 'PUT', 'DELETE', 'OPTIONS', 'PATCH']:
            fetch(port, '/v1/tip', 405, method=method)
        fetch(port, '/'+'0'*512, 414)
        fetch(port, '/history.sqlite', 404)
        fetch(port, '/v1/blocks?limit=51', 400)
        fetch(port, '/v1/blocks?tip='+data['prior'], 409)
        fetch(port, '/v1/blocks?tip='+data['tip']+'&limit=10&offset=20')
        fetch(port, '/v1/transactions?tip='+data['tip']+'&limit=10&offset=20')
        addr = '/v1/addresses/'+data['recipient'].replace(':', '%3A')
        assert fetch(port, addr)['balance_atomic'] == data['balance']
        fetch(port, addr.replace('%3A', '%253A'), 400)
        fetch(port, '/v1/blocks/999999', 404)
        assert fetch(port, '/v1/tip')['hash'] == data['tip']
        for state[0] in (None, replace(obs, observed=0), replace(obs, tip='0'*64), replace(obs, genesis='1'*64)):
            fetch(port, '/healthz')
            fetch(port, '/readyz', 503)
            fetch(port, addr, 503)
            fetch(port, '/v1/transactions/'+data['payment'], 503)
    print('PASS HTTP scope, headers, method and size limits, quota, stale reads and pinned paging', flush=True)


def fit(page):
    failures = page.evaluate("""() => [...document.querySelectorAll('html,body,.top,.intro,.sheet,.id,.headline,.io,article,nav,table')]
        .filter(el=>el.clientWidth && el.scrollWidth>el.clientWidth+1)
        .map(el=>[el.tagName,el.className,el.clientWidth,el.scrollWidth])""")
    assert not failures, (page.url.split('#')[-1], failures)


def browse(browser, url, data, folder, width, offline):
    page = browser.new_page(viewport={'width': width, 'height': 920}, offline=offline, reduced_motion='reduce')
    page.set_default_timeout(4500)
    errors, requests = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('console', lambda m: errors.append(m.text[:160]) if m.type == 'error' and offline else None)
    page.on('request', lambda r: requests.append(r.url))
    page.goto(url)
    content = page.locator('#content')

    def expect(text):
        (page if text == 'Indexed through' else content).get_by_text(text, exact=False).first.wait_for()
        fit(page)

    def search(term, result):
        page.locator('#term').fill(term)
        page.locator('#term').press('Enter')
        expect(result)

    expect('Indexed through')
    page.locator('tbody tr').first.wait_for()
    assert page.locator('tbody tr').count() == 10
    fit(page)
    if offline and width in (390, 1366):
        page.screenshot(path=folder/f'home-{width}.png')
    page.get_by_label('View block 129', exact=True).click()
    expect('Canonical')
    assert page.locator('tbody tr').count() == 3
    page.locator('.id .copy').click()
    page.locator('.id .copied').wait_for()
    page.locator('tbody a').nth(1).click()
    expect('Inputs')
    assert '0.00000219 MEGB' in content.inner_text()
    assert '1.99999782 MEGB' in content.inner_text()
    if offline and width in (390, 1366):
        page.screenshot(path=folder/f'payment-{width}.png', full_page=True)
    page.locator('.io').last.locator('article div a').first.click()
    expect('Address history')
    assert '5.49999782 MEGB' in content.inner_text()
    page.locator('.tail a[aria-label="Next page"]').click()
    page.wait_for_url('**page=2')
    page.locator('a[aria-label="Previous page"]').first.wait_for()
    fit(page)
    page.locator('.back').click()
    page.locator('.tabs').wait_for()
    page.locator('.tabs').get_by_text('Transactions').click()
    expect('Coinbase')
    fit(page)
    page.locator('.headline a[aria-label="Next page"]').click()
    page.locator('.headline a[aria-label="Previous page"]').wait_for()
    fit(page)
    search('0001', 'Canonical')
    assert 'Block #1' in content.inner_text()
    search(data['tip'], 'Block #129')
    assert data['tip'] in content.inner_text()
    search(data['payment'].upper(), 'Inputs')
    assert '0.00000219 MEGB' in content.inner_text()
    search(data['recipient'].upper(), 'Address history')
    assert data['recipient'] in content.inner_text()
    # Observe navigation before even a fast loopback request can finish.
    page.evaluate("""hash => {
        addEventListener('hashchange', () => {
            window.atNavigation = document.querySelector('#content').textContent;
        }, {once:true});
        location.hash = hash;
    }""", '#block/1')
    expect('Canonical')
    assert data['recipient'] not in page.evaluate('window.atNavigation')
    assert '5.49999782' not in page.evaluate('window.atNavigation')
    for route in ['address/'+data['recipient'], 'block/1', 'tx/'+data['payment']]:
        page.evaluate("""hash => {
            window.drawn = false;
            addEventListener('hashchange', () => { window.drawn=true; }, {once:true});
            location.hash = hash;
        }""", '#'+route+'?tip='+data['tip']+'&page=900')
        page.wait_for_function('window.drawn')
        expect('No match')
        assert '5.49999782' not in content.inner_text()
    prefix, kind, payload = cashaddr.decode(data['recipient'])
    alias = cashaddr.encode_full(prefix, kind+2, payload)
    search(alias, 'Address history')
    page.wait_for_function("() => !document.querySelector('#term').value")
    search(cashaddr.encode_full('bitcoincash', kind, payload), 'This explorer accepts only')
    search(data['recipient'][:-1]+('p' if data['recipient'][-1]!='p' else 'q'), 'invalid checksum')
    search('999999', 'No match')
    search('not an identifier', 'Check your search')
    search('0', 'Block #0')
    page.locator('tbody a').first.click()
    expect('Genesis has no reward')
    expect('Unspendable')
    page.locator('footer a').click()
    expect('About this explorer')
    assert all(r.startswith(url) for r in requests), requests[:2]
    if offline:
        assert requests == [url], requests
    assert not errors, errors
    page.close()
    print('PASS', 'standalone' if offline else 'HTTP', width, 'search, fees, history, copy, paging, genesis, error states', flush=True)


def run(folder, out):
    data = json.loads((folder/'sample.json').read_text())
    obs = Observation(data['genesis'], data['height'], data['tip'], int(time.time()), frozenset())
    db = folder/'history.sqlite'
    controls(db, obs, data)
    with TemporaryDirectory() as scratch:
        test = Path(scratch)
        copyfile(folder/'sample.json', test/'sample.json')
        copyfile(db, test/'history.sqlite')
        with closing(sqlite3.connect(test/'history.sqlite')) as conn:
            with conn:
                changed = conn.execute('UPDATE outputs SET value=value+1 WHERE txid=? AND n=0', (data['payment'],))
                assert changed.rowcount == 1
        try:
            archive(test)
        except ValueError as exc:
            assert 'History changed after source verification' in str(exc)
        else:
            raise AssertionError('A modified snapshot was exported')
    print('PASS modified index rejected before export', flush=True)
    body, _ = markup(archive(folder))
    out.mkdir()
    standalone = out/'MeglaBit-explorer.html'
    standalone.write_bytes(body)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width in (320, 390, 768, 1024, 1366):
            browse(browser, standalone.resolve().as_uri(), data, out, width, True)
        state = [obs]
        with serve(db, lambda: state[0], Quota(800, 40)) as port:
            url = f'http://127.0.0.1:{port}/'
            for width in (390, 1366):
                browse(browser, url, data, out, width, False)
            page = browser.new_page(viewport={'width': 360, 'height': 760})
            page.clock.install()
            page.set_default_timeout(4000)
            page.goto(url+'#address/'+data['recipient'])
            page.get_by_text('5.49999782 MEGB', exact=True).wait_for()
            page.locator('.id .copy').focus()
            with page.expect_response(lambda r: '/v1/addresses/' in r.url):
                page.clock.fast_forward(31000)
            assert page.locator('.id .copy').evaluate('(el) => document.activeElement === el')
            state[0] = replace(obs, observed=0)
            page.clock.fast_forward(31000)
            page.get_by_text('Index unavailable', exact=True).wait_for()
            assert '5.49999782' not in page.locator('body').inner_text()
            state[0] = obs
            page.clock.fast_forward(16000)
            page.get_by_text('5.49999782 MEGB', exact=True).wait_for()
            print('PASS polling preserves focus, hides stale balances and recovers without reloading')
            page.close()
        browser.close()


if __name__ == '__main__':
    if not __debug__ or os.geteuid() == 0 or socket.if_nameindex() != [(1, 'lo')]:
        sys.exit('Run as an ordinary user in an isolated loopback namespace')
    run(Path(sys.argv[1]), Path(sys.argv[2]))
