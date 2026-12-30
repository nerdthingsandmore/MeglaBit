"""Check the built site without publishing, launching a browser or making requests."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
import unittest

from tracker import labels
from site_assets import MAP_SCRIPT, UI_SCRIPT

ROOT = Path(__file__).resolve().parent


class OverviewTest(unittest.TestCase):
    def setUp(self):
        self.home = (ROOT/'index.html').read_text()
        self.network = (ROOT/'network.html').read_text()
        self.report = (ROOT/'status.html').read_text()
        self.guide = (ROOT/'guide.html').read_text()
        self.mining = (ROOT/'mining.html').read_text()
        self.testing = (ROOT/'testing.html').read_text()
        self.developers = (ROOT/'developers.html').read_text()
        self.roadmap = (ROOT/'roadmap.html').read_text()

    def test_asset_pins(self):
        conf = (ROOT/'nginx.conf').read_text()
        for page, route, scripts in [
                (self.home, '/index.html', ['share-v1.js', UI_SCRIPT, 'milestones-v4.js', 'stars-v2.js', MAP_SCRIPT]),
                (self.network, '/network.html', ['share-v1.js', UI_SCRIPT, MAP_SCRIPT]),
                (self.guide, '/guide.html', ['share-v1.js', UI_SCRIPT]),
                (self.mining, '/mining.html', ['share-v1.js', UI_SCRIPT]),
                (self.testing, '/testing.html', ['share-v1.js', UI_SCRIPT]),
                (self.developers, '/developers.html', ['share-v1.js', UI_SCRIPT]),
                (self.roadmap, '/roadmap', ['tracker-v1.js','share-v1.js', UI_SCRIPT]),
                (self.report, '/status.html', ['share-v1.js', UI_SCRIPT])]:
            paths = re.findall(r'<script defer src="/([^"/]+)"', page)
            self.assertEqual(paths, scripts)
            self.assertEqual(page.count('<script'), len(scripts))
            policy, = [line for line in conf.splitlines() if line.startswith(' '+route+' "script-src ')]
            expected = set()
            for script in scripts:
                pin = 'sha256-'+b64encode(sha256((ROOT/script).read_bytes()).digest()).decode()
                self.assertIn(f'src="/{script}" integrity="{pin}"', page)
                expected.add("'"+pin+"'")
            self.assertEqual(set(policy.split('script-src ')[1].split(';')[0].split()), expected)
        self.assertIn('connect-src https://meglabit.org/roadmap;', conf)
        self.assertIn('location = /milestones-v4.js ', conf)

    def test_page_share_cards(self):
        for page, key, path in [(self.home,'home',''), (self.network,'status','network'),
                               (self.report,'status','status'), (self.mining,'home','mining'),
                               (self.testing,'home','testing'), (self.developers,'home','developers'),
                               (self.roadmap,'roadmap','roadmap')]:
            from frame import OG_IMAGE
            card = OG_IMAGE
            self.assertTrue((ROOT/card).is_file())
            for tag in ['property="og:image"', 'name="twitter:image"']:
                self.assertIn(f'{tag} content="https://meglabit.org/{card}"', page)
            self.assertIn('name="twitter:card" content="summary_large_image"', page)
            self.assertIn(f'aria-label="Page link" value="https://meglabit.org/{path}"', page)
            self.assertEqual(page.count('aria-label="Share via '), 4)
            self.assertIn('href="/favicon-v1.svg"', page)
            self.assertIn('href="/apple-touch-icon.png"', page)

    def test_network_map_page(self):
        marker = r'class="region-pin" data-region="([^"]+)" href="#region-\1"'
        pins = re.findall(marker, self.home)
        self.assertGreaterEqual(len(pins), 3)
        self.assertEqual(len(pins), len(set(pins)))
        for page in (self.home, self.network):
            self.assertEqual(re.findall(marker, page), pins)
            self.assertTrue(all(page.count(f'id="region-{pin}"') == 1 for pin in pins))
            self.assertIn('src="/network-map-v1.webp"', page)
            self.assertIn('href="/network-map-v1.css"', page)
        self.assertIn('href="/network">Network map', self.home)
        self.assertIn('href="/network">Open full map', self.home)
        self.assertIn('<h1 id="regional-network-title">Regional network</h1>', self.network)
        self.assertIn('https://meglabit.org/network</loc>', (ROOT/'sitemap.xml').read_text())

    def test_icon_sizes(self):
        from json import loads
        data = (ROOT/'favicon.ico').read_bytes()
        self.assertEqual(data[:6], bytes([0,0,1,0,4,0]))
        self.assertEqual([data[6+16*i] for i in range(4)], [16,32,48,64])
        manifest = loads((ROOT/'site.webmanifest').read_text())
        self.assertEqual([entry['sizes'] for entry in manifest['icons']], ['192x192','512x512'])
        for file, size in [('icon-32-v1.png',32), ('apple-touch-icon.png',180),
                           ('icon-192-v1.png',192), ('icon-512-v1.png',512)]:
            raw = (ROOT/file).read_bytes()
            self.assertEqual(raw[1:4], b'PNG')
            self.assertEqual(raw[16:24], size.to_bytes(4,'big')*2)

    def test_motion_aware_coin(self):
        path = '/meglabit-animated-v1.webp'
        data = (ROOT/path[1:]).read_bytes()
        self.assertEqual(data[8:12], b'WEBP')
        self.assertIn(b'ANIM', data)
        self.assertIn('location = '+path+' ', (ROOT/'nginx.conf').read_text())
        for markup, count in [(self.home, 1), (self.report, 0), (self.guide, 0), (self.mining, 0), (self.roadmap, 0), (self.testing,0), (self.developers,0)]:
            self.assertEqual(markup.count('media="(prefers-reduced-motion: reduce)" '
                                          'srcset="/coin-v3.webp"'), count)
            self.assertEqual(markup.count('<img src="'+path+'"'), count)
            self.assertEqual(markup.count('<img src="/icon-192-v1.png"'), 2)

    def test_motion_paths(self):
        background = (ROOT/'flow-v3.svg').read_text()
        paths = re.findall(r'<path id="(trace-\d+)" pathLength="1000" d="([^"]+)"', self.home)
        self.assertEqual(len(paths), 3)
        for name, curve in paths:
            self.assertIn(f'<path d="{curve}"', background)
            self.assertEqual(self.home.count(f'<use href="#{name}"/>'), 4)
        self.assertNotIn('motion-control', self.home)
        self.assertNotIn('Pause homepage animation', self.home)
        for page in (self.report, self.guide, self.roadmap):
            self.assertNotIn('class="light-field"', page)

    def test_background_stars(self):
        self.assertIn('location = /stars-v2.js ', (ROOT/'nginx.conf').read_text())
        import xml.etree.ElementTree as ET
        static = ET.parse(ROOT/'flow-v3.svg')
        ribbons = ET.parse(ROOT/'ribbons-v1.svg')
        self.assertFalse(ribbons.findall('.//{*}circle'))
        self.assertEqual([e.attrib for e in static.findall('.//{*}path')],
                         [e.attrib for e in ribbons.findall('.//{*}path')])
        small, large = [], []
        for dot in static.findall('.//{*}circle'):
            x, y = dot.get('cx'), dot.get('cy')
            if dot.get('fill') == 'url(#star)':
                large.append((x,y))
                continue
            tone = {'#80afff':'ice', '#feb75a':'amber'}[dot.get('fill')]
            radius = {'0.45':'4','0.65':'5','0.9':'6','1.3':'7'}[dot.get('r')]
            small.append((x,y,radius,tone))
        dots = re.findall(r'<circle cx="(\d+)" cy="(\d+)" r="(\d+)" fill="url\(#glow-(ice|amber)\)"', self.home)
        self.assertEqual(len(small), 337)
        self.assertCountEqual(dots, small)
        sparks = re.findall(r'<g transform="translate\((\d+) (\d+)\) scale\([^"]+"><g class="spark">', self.home)
        self.assertCountEqual(sparks, large+[('771','92')])
        self.assertIn('location = /ribbons-v1.svg ', (ROOT/'nginx.conf').read_text())
        for page in (self.report, self.guide, self.roadmap):
            self.assertNotIn('stars-v2.js', page)
            self.assertNotIn('class="twinkles"', page)

    def test_roadmap_contract(self):
        filters = re.findall(r'<a href="/roadmap\?status=([a-z]+)" data-phase="([a-z]+)">', self.home)
        self.assertEqual(filters, [(key,key) for key in labels])
        ids = re.findall(r'<li id="step-([a-z][a-z0-9-]*)" data-state="([a-z]+)">', self.roadmap)
        self.assertEqual(len(ids), len(set(key for key, _ in ids)))
        self.assertTrue(all(state in labels for _,state in ids))
        self.assertIn(f'>All steps <b>{len(ids)}</b>', self.roadmap)
        self.assertRegex(self.roadmap, r'<small>Project tracker · \d\d [A-Z][a-z]{2} \d{4}</small>')

    def test_launch_guide(self):
        self.assertEqual(self.guide.count('<h1>Launch guide</h1>'), 1)
        self.assertEqual(self.guide.count('<article class="topic"'), 7)
        self.assertIn('href="/guide"', self.home)
        self.assertIn('href="/guide#networks"', self.report)
        self.assertIn('https://meglabit.org/guide</loc>', (ROOT/'sitemap.xml').read_text())
        from mainnet_public import load
        active = load() and load()['phase']=='open'
        for phrase in ('MeglaBit Testnet', 'meglabittest:', 'meglabit:', 'meglabitreg:',
                       'Ubuntu 24.04', 'native encrypted backup',
                       'signing key', 'independent node'):
            self.assertIn(phrase, self.guide)
        self.assertIn('Public solo mining is open' if active else 'Public mining is closed', self.guide)
        self.assertNotRegex(self.guide, r'(?i)href="[^"]*\.(tar|zip|exe|deb|dmg)')
        self.assertNotIn(' download=', self.guide)

    def test_private_mining_report(self):
        self.assertIn('Mining recovery tests', self.home)
        self.assertIn('status#dec20', self.home)
        for key in ('mining-gateway-recovery', 'payment-checks-after-recovery', 'first-block-timing'):
            self.assertEqual(self.report.count('id="dec20-'+key+'"'), 1)
        timing = self.report.split('id="dec20-first-block-timing">')[1].split('</article>')[0]
        for text in ('Simulated', 'assumed', '95.02%', '93.92%', 'still unknown'):
            self.assertIn(text, timing)
        self.assertIn('No physical miner or pool took part.', self.report)

    def test_mining_guide_route_and_availability(self):
        conf=(ROOT/'nginx.conf').read_text()
        self.assertIn('location = /mining { rewrite ^ /mining.html last; }',conf)
        self.assertIn('location = /mining.html { internal; }',conf)
        self.assertIn('https://meglabit.org/mining</loc>',(ROOT/'sitemap.xml').read_text())
        from mainnet_public import load
        active = load() and load()['phase']=='open'
        if active:
            self.assertIn('<h1>Connect your miner.</h1>',self.mining)
            self.assertIn('Open · Mainnet solo',self.mining)
            self.assertIn('YOUR_FULL_MEGLABIT_ADDRESS.nano3s',self.mining)
            self.assertIn('<code>x</code>',self.mining)
            self.assertEqual(len(re.findall(r'stratum\+tcp://[0-9.]+:3339',self.mining)),3)
            self.assertNotIn('No active service',self.mining)
        else:
            self.assertIn('<h1>Mining guide</h1>',self.mining)
            self.assertIn('No public worker or password is supplied on this page.',self.mining)
            self.assertNotRegex(self.mining,r'stratum\+(?:tcp|ssl)://[^\s<]+')
        self.assertNotIn('<form',self.mining)
        self.assertNotIn('cfut_',self.mining)
        self.assertIn('href="https://meglabit.org/mining" aria-current="page"',self.mining)
        self.assertIn('href="/mining"',self.home)
        self.assertIn('href="/mining"',self.guide)

    def test_explorer_recovery(self):
        self.assertIn('status#dec20-explorer-recovery', self.home)
        for key in ('explorer-recovery', 'saved-history-pages'):
            self.assertEqual(self.report.count('id="dec20-'+key+'"'), 1)
        trial = self.report.split('id="dec20-explorer-recovery">')[1].split('</article>')[0]
        for text in ('Verified', '128 HTTPS reads', '50,501 simulated', 'private explorer',
                     'without a page refresh', 'Public hosting still needs approval'):
            self.assertIn(text, trial)
        self.assertIn('first page of current results for the same address', self.report)

    def test_december_completion_review(self):
        self.assertIn('status#dec20-completed-checks', self.home)
        for key in ('completed-checks', 'wallet-test-setup', 'regional-data-and-backups'):
            self.assertEqual(self.report.count('id="dec20-'+key+'"'), 1)
        report = self.report.split('id="dec20-completed-checks">')[1].split('</article>')[0]
        for phrase in ('52 completed steps', 'fresh checks for 41', 'earlier trial records for eight',
                       'three project decisions', '191 upstream functional tests', 'no skips'):
            self.assertIn(phrase, report)
        self.assertIn('Windows tests ran under Wine on Linux', self.report)
        self.assertIn('Two local backups matched a fresh rebuild', self.report)

    def test_private_wallet_rollback(self):
        for key, phrases in (
            ('wallet-rollback', ('two private Ubuntu wallet builds', 'encrypted backup in a fresh folder',
                                 'all three test payments exactly once', 'after fees')),
            ('interrupted-wallet-download', ('stopped a download', 'an older build',
                                             'altered file of the correct size', 'signed release')),
        ):
            marker = 'id="dec20-' + key + '">'
            self.assertEqual(self.report.count(marker), 1)
            article = self.report.split(marker)[1].split('</article>')[0]
            for phrase in phrases:
                self.assertIn(phrase, article)
        self.assertIn('There is no public wallet download', self.report)

    def test_qa_results(self):
        for key, phrases in (
            ('explorer-balance-checks', ('test copy', 'smallest possible unit', 'hides the balance')),
            ('payment-history-navigation', ('five screen widths', 'shows no balance')),
            ('repeatable-software-tests', ('191 upstream', '64 unit tests', '17 private runs',
                                           'Public mining and downloads remain closed')),
            ('package-file-names', ('11 test archives', 'nine existing private packages', 'deferred')),
        ):
            marker = 'id="dec20-' + key + '">'
            self.assertEqual(self.report.count(marker), 1)
            article = self.report.split(marker)[1].split('</article>')[0]
            for phrase in phrases:
                self.assertIn(phrase, article)

    def test_destinations(self):
        pages = {'status': self.report, 'roadmap': self.roadmap, 'guide': self.guide, 'mining': self.mining}
        for content in (self.home, self.report, self.guide, self.mining):
            ids = re.findall(' id="([^"]+)"', content)
            self.assertEqual(len(ids), len(set(ids)))
            for target in re.findall('href="#([^"]+)"', content):
                self.assertIn(target, ids)
            for path,target in re.findall(r'href="(?:https://meglabit.org)?/(status|roadmap|guide|mining)#([^"]+)"', content):
                self.assertIn('id="'+target+'"', pages[path])


if __name__ == '__main__':
    unittest.main()
