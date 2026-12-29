"""Private browser checks for the isolated HTTPS explorer trial."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess

from playwright.sync_api import sync_playwright
from check_portal import fit
from check_portal_load import AMOUNT, DEST, key
from history import address_for

ADDRESS = address_for(DEST)
ORIGINAL = key('block', 1000)
PAYMENT = key('tx', 1000, 55)


def displayed(count):
    whole, fraction = divmod(count*(AMOUNT-5500), 100000000)
    return f'{whole}.{fraction:08d} MEGB'


def temporary_home(folder):
    """Trust only the trial issuer in a disposable Chromium user directory."""
    certutil = os.environ.get('TRIAL_CERTUTIL') or shutil.which('certutil')
    if not certutil or not Path(certutil).is_absolute():
        raise RuntimeError('Provide an installed certutil or its full path in TRIAL_CERTUTIL')
    home = folder/'browser'
    store = home/'.pki/nssdb'
    store.mkdir(parents=True)
    alias = home/'.local/share/pki/nssdb'
    alias.parent.mkdir(parents=True)
    alias.symlink_to(store, target_is_directory=True)
    tool = [certutil, '-d', 'sql:'+str(store)]
    subprocess.run(tool+['-N','--empty-password'], check=True, timeout=10)
    subprocess.run(tool+['-A','-n','Explorer trial','-t','C,,','-i',str(folder/'issuer.pem')],
                   check=True, timeout=10)
    return dict(os.environ, HOME=str(home), XDG_DATA_HOME=str(home/'.local/share'),
                XDG_CONFIG_HOME=str(home/'.config'))


class BrowserTrial:
    def __init__(self, page, url):
        self.page = page
        self.url = url
        self.results = dict(widths=[390,1366])
        self.errors = []
        page.set_default_timeout(15000)
        page.on('pageerror', lambda err: self.errors.append(type(err).__name__))
        page.on('request', self.check_request)
        page.clock.install()
        response = page.goto(url)
        assert response.ok and page.evaluate('window.isSecureContext')
        self.results['tls'] = response.security_details()['protocol']
        assert self.results['tls'] in ('TLS 1.2','TLS 1.3')
        page.locator('.tabs').wait_for()
        fit(page)

    def check_request(self, request):
        if request.method != 'GET' or not request.url.startswith(self.url):
            self.errors.append('unexpected browser request')

    def expect(self, text):
        self.page.locator('#content').get_by_text(text,exact=True).first.wait_for()
        fit(self.page)

    def search(self, term, text):
        box = self.page.locator('#term')
        box.fill(term)
        box.press('Enter')
        self.expect(text)

    def browse(self):
        self.search('1000','Canonical')
        assert ORIGINAL in self.page.locator('#content').inner_text()
        self.search(PAYMENT.upper(),'Inputs')
        assert '0.00000100 MEGB' in self.page.locator('#content').inner_text()
        self.search(ADDRESS.replace('meglabitreg:', 'meglabittest:'),'Check your search')
        self.search(ADDRESS.upper(),displayed(900))
        self.page.set_viewport_size(dict(width=390,height=850))
        fit(self.page)
        self.page.locator('.tail a[aria-label="Next page"]').click()
        self.expect('Page 2')
        rows = self.page.locator('#content tbody tr td:first-child a')
        assert rows.count() == 10
        assert rows.first.get_attribute('href') == '#tx/'+key('tx',990,55)
        self.saved = self.page.url
        assert self.saved.endswith('?tip='+ORIGINAL+'&page=2')
        self.page.reload()
        self.expect('Page 2')
        rows = self.page.locator('#content tbody tr td:first-child a')
        assert rows.count() == 10
        assert rows.first.get_attribute('href') == '#tx/'+key('tx',990,55)
        self.expect(displayed(900))
        self.results.update(search=True, preserved=True)

    def after_change(self):
        # Reload clears the in-memory navigation state. The link must still protect page two.
        assert self.page.url == self.saved
        self.page.reload()
        self.expect('The chain changed')
        assert not self.page.locator('#content .cash, #content .summary, #content tbody').count()
        self.page.get_by_role('link',name='Open the first page').click()
        self.expect(displayed(899))
        assert displayed(900) not in self.page.locator('body').inner_text()
        assert self.page.url.endswith('#address/'+ADDRESS.replace(':','%3A'))
        self.results.update(stale_link_held=True, same_search_recovered=True)

    def after_outage(self):
        self.page.clock.fast_forward(31000)
        self.expect('Index unavailable')
        assert displayed(899) not in self.page.locator('body').inner_text()
        assert self.page.locator('#chain a,#content .summary,#examples a').count()==0

    def after_restart(self):
        self.page.clock.fast_forward(16000)
        self.expect(displayed(899))
        self.search(PAYMENT,'Orphaned')
        assert not self.page.locator('#content .cash, #content .summary').count()
        assert not self.errors, self.errors
        self.results.update(auto_recovery=True, orphan_seen=True)
        print('PASS HTTPS browser search, saved link, first page, hidden figures and automatic recovery',flush=True)


@contextmanager
def explore(client, folder):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(env=temporary_home(folder))
        try:
            page = browser.new_page(viewport=dict(width=1366,height=910), reduced_motion='reduce')
            trial = BrowserTrial(page, client.url)
            trial.browse()
            yield trial
        finally:
            browser.close()
