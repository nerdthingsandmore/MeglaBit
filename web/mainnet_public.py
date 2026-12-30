"""Render verified operational mining information separately from the old preview."""
from datetime import datetime
from html import escape
from ipaddress import IPv4Address
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
COMMITMENT = '2ca91a9fe3b945e0757cc8ad1ec3b90b703a7e32fb0733cfd62543e6fddce838'


def load():
    path = ROOT/'mainnet-public.json'
    if not path.exists():
        return None
    if path.stat().st_size > 16384:
        raise ValueError('Operational record is too large')
    d = json.loads(path.read_text())
    expected = {'schema','phase','checked_utc','source_commit','commitment_sha256',
                'beacon_round','beacon_utc','genesis','proof_sha256','endpoints',
                'physical_mining_verified'}
    if set(d) != expected or d['schema'] != 'meglabit-mainnet-public-v1':
        raise ValueError('Unexpected operational record')
    if d['phase'] not in ('starting','open') or d['commitment_sha256'] != COMMITMENT:
        raise ValueError('Unexpected mainnet identity')
    if d['beacon_round'] != 35287912 or d['physical_mining_verified'] is not False:
        raise ValueError('Unreviewed round or hardware claim')
    if not re.fullmatch('[a-f0-9]{40}', d['source_commit']):
        raise ValueError('Invalid source revision')
    for field in ('checked_utc','beacon_utc'):
        if datetime.fromisoformat(d[field]).utcoffset() is None:
            raise ValueError('UTC offset required')
    if d['phase'] == 'starting':
        if d['endpoints'] or d['genesis'] is not None or d['proof_sha256'] is not None:
            raise ValueError('Unverified connection fields')
    else:
        for field in ('genesis','proof_sha256'):
            if not re.fullmatch('[a-f0-9]{64}', d[field]):
                raise ValueError('Invalid proof identity')
        if len(d['endpoints']) != 3:
            raise ValueError('Expected three verified endpoints')
        regions = set()
        for endpoint in d['endpoints']:
            if (set(endpoint) != {'region','host','port'} or
                    endpoint['region'] not in ('New Jersey','Europe','Singapore') or
                    endpoint['region'] in regions or type(endpoint['port']) is not int or
                    endpoint['port'] != 3339 or not IPv4Address(endpoint['host']).is_global):
                raise ValueError('Invalid public endpoint')
            regions.add(endpoint['region'])
    return d


def banner(d):
    if not d:
        return ''
    if d['phase'] == 'starting':
        return ('<div class="wrap mainnet-banner"><p class="notes"><strong>Mainnet startup is scheduled for '
                '30 December, 21:45 UTC.</strong> Services are waiting for the committed '
                '<a href="/mainnet-commitment-20261230.json">public beacon proof</a>. '
                'Mining connection values will follow verified startup.</p></div>')
    return ('<div class="wrap mainnet-banner"><p class="notes"><strong>Mainnet and public solo mining are open.</strong> '
            '<a href="/mining">Miner settings and wallet instructions</a>. '
            'Physical ASIC acceptance and independent release review remain pending.</p></div>')


def live_body(arrow, d, table, command):
    endpoints = [(e['region'], 'stratum+tcp://'+e['host']+':'+str(e['port']))
                 for e in d['endpoints']]
    fields = table('Enter these values in the miner pool settings', ('Field','Value'), [
        ('Pool 1 · New Jersey', '<code>'+escape(endpoints[0][1])+'</code>'),
        ('Pool 2 · Europe', '<code>'+escape(endpoints[1][1])+'</code>'),
        ('Pool 3 · Singapore', '<code>'+escape(endpoints[2][1])+'</code>'),
        ('Worker / username', '<code>YOUR_FULL_MEGLABIT_ADDRESS.nano3s</code> — replace the address with your own complete <code>meglabit:</code> receive address.'),
        ('Password', '<code>x</code>'),
        ('Mining mode', 'Solo, SHA-256d, zero pool fee. Each valid job pays its miner address directly.'),
        ('Reward', '25 MEGB at block 1, plus transaction fees. A reward requires an accepted block; shares alone earn no shared-pool credit.'),
        ('Maturity', '100 blocks before a coinbase reward can be spent. This is a block count, not a fixed number of hours.'),
    ])
    source = d['source_commit']
    setup = command('mainnet-wallet-setup','Ubuntu 24.04 x86-64 · separate from the old regtest kit',
        'git clone https://github.com/nerdthingsandmore/MeglaBit.git meglabit-mainnet\n'
        'cd meglabit-mainnet\ngit checkout '+source+'\n'
        'bash contrib/meglabit/public-testing/build.sh ../meglabit-mainnet-build\n'
        'mkdir -m 700 ../meglabit-mainnet-data\n'
        'curl --fail --proto =https --tlsv1.2 https://meglabit.org/mainnet-beacon-20261230.json -o ../beacon.json\n'
        '../meglabit-mainnet-build/src/meglabit-proof ../beacon.json ../meglabit-mainnet-data/mainnet.proof\n'
        '../meglabit-mainnet-build/src/meglabitd -datadir="$PWD/../meglabit-mainnet-data" -daemon')
    wallet = command('mainnet-wallet-address','Second terminal · from the same source directory',
        '../meglabit-mainnet-build/src/meglabit-cli -datadir="$PWD/../meglabit-mainnet-data" createwallet "mining"\n'
        '../meglabit-mainnet-build/src/meglabit-cli -datadir="$PWD/../meglabit-mainnet-data" -rpcwallet=mining getnewaddress')
    backup = command('mainnet-wallet-backup','Same terminal · encrypt and back up before relying on rewards',r'''read -rsp "Choose a strong wallet passphrase: " megb_wallet_pass
printf '\n'
printf '%s\n' "$megb_wallet_pass" | ../meglabit-mainnet-build/src/meglabit-cli -datadir="$PWD/../meglabit-mainnet-data" -rpcwallet=mining -stdin encryptwallet
unset megb_wallet_pass
../meglabit-mainnet-build/src/meglabit-cli -datadir="$PWD/../meglabit-mainnet-data" -rpcwallet=mining backupwallet "$PWD/../mining-wallet-encrypted-backup.dat"''')
    return f'''<div class="wrap portal"><section class="report handbook">
<div class="bulletin"><div><small><i></i>MeglaBit mainnet · Public solo mining</small>
<h1>Connect your miner.</h1><p>Use a SHA-256d ASIC and your own full MeglaBit receive address. Enter the values below in its pool settings, save, and check for fresh jobs and accepted work. No server login, PowerShell tunnel or inbound firewall rule is required on the miner’s computer.</p>
<p>These are operator-managed services. Live endpoint and template checks passed at {escape(d['checked_utc'])}. A new physical ASIC session, confirmed mining rewards and independent release acceptance are still pending.</p></div>
<dl class="availability"><div><dt>Algorithm</dt><dd>SHA-256d</dd></div><div><dt>Public mining</dt><dd>Open · Mainnet solo</dd></div><div><dt>Pool fee</dt><dd>0%</dd></div><div><dt>Reward address</dt><dd>Your full meglabit: address</dd></div></dl></div>
<div class="log"><aside><nav aria-label="Mining guide chapters"><a href="#pool-settings">Miner settings</a><a href="#get-address">Get an address</a><a href="#check-work">Check work</a><a href="#network-proof">Network identity</a></nav></aside><div class="topics">
<article class="topic" id="pool-settings"><small>01 / Miner settings</small><h2>Fill the three pool slots</h2>{fields}
<p>The endpoints use numeric addresses while mining DNS is being configured. They are Stratum TCP endpoints; the website address is not a pool URL. The worker address is public. Never enter a wallet passphrase, private key or SSH password in these fields.</p>
<p>Use a short worker label such as <code>nano3s</code>. Labels may contain letters, digits, hyphens and underscores. Address typos and generic usernames are refused. There is no pool account registration.</p></article>
<article class="topic" id="visual-guide"><small>Reference screenshots</small><h2>Recognize the pool fields</h2><p>These earlier training screens identify pool fields and monitoring counters. They are not a specific miner’s firmware or a live mining session. Their placeholders are not current connection values: use the verified table above, your own full address and password <code>x</code>.</p><figure><a href="/mining-settings-guide-v2.png"><img src="/mining-settings-guide-v2.png" alt="Training reference showing pool URL, worker and password field positions; use the current settings table above." width="1280" height="900" loading="lazy" decoding="async"></a></figure><figure><a href="/mining-monitor-guide-v2.png"><img src="/mining-monitor-guide-v2.png" alt="Training reference showing accepted and rejected work counters, not measured mainnet results." width="1280" height="900" loading="lazy" decoding="async"></a></figure></article>
<article class="topic" id="get-address"><small>02 / Your wallet</small><h2>Get your own receive address</h2>
<p>If you already have a wallet built from this mainnet source, copy a fresh full <code>meglabit:</code> receive address. Private <code>meglabitreg:</code> and testnet addresses do not work here. The older tagged local-testing kit does not support this mainnet.</p>
<p>The source instructions below require the Ubuntu build packages listed in the <a href="/testing#before-you-start">Ubuntu setup guide</a>. Native Windows/macOS releases are still deferred; Windows users can configure the ASIC through its app or browser using an address from their Ubuntu wallet.</p>{setup}
<p>The proof utility checks the committed round, signature and canonical genesis. Do not remove its checks or overwrite an existing data directory.</p>{wallet}
<p>Copy the returned address into the worker field, followed by <code>.nano3s</code>. The next command reads the passphrase without displaying it. Keep the encrypted backup off this computer and keep its passphrase separately; neither belongs in a support report. See <a href="/guide#backups">wallet recovery guidance</a>.</p>{backup}</article>
<article class="topic" id="check-work"><span id="session-checklist"></span><small>03 / Verify the result</small><h2>Check jobs, shares and blocks separately</h2>
<ol><li>After saving settings, confirm that a pool is connected and fresh jobs appear.</li><li>Check that accepted work increases. If authorization fails, check the complete address and worker suffix; password is <code>x</code>.</li><li>Record rejected/stale counts and their short reasons. Do not rent additional hashrate just to diagnose a connection failure.</li><li>A block must be accepted by the network and pay your address. Solo shares are not shared-pool payments. Confirm maturity and an actual spend separately.</li></ol>
<section id="test-record"><h3>Record each test stage</h3><p>Report connection, accepted/rejected shares, a confirmed block and a spendable reward as separate results. Keep wallet files, passphrases, cookies and raw logs private.</p></section><p>The first target was set using a 6 TH/s planning reference, not a guarantee of connected hashrate or block timing. ASERT adjusts later targets. A delayed first miner may see faster subsequent blocks during catch-up.</p></article>
<article class="topic" id="network-proof"><small>04 / Network identity</small><h2>Verify the chain you join</h2>
<p>Genesis: <code>{escape(d['genesis'])}</code></p><p>Commitment: <code>{COMMITMENT}</code></p>
<p><a href="/mainnet-commitment-20261230.json">Published precommitment</a> · <a href="/mainnet-beacon-20261230.json">Public signed beacon</a> · <a href="/mainnet-proof-20261230.bin">128-byte verified proof</a> · <a href="/mainnet-health.json">Live service checks (JSON)</a></p>
<p>Source: <a href="https://github.com/nerdthingsandmore/MeglaBit/tree/{source}">{source}</a>. This is an unsigned source activation; owner release signing and independent acceptance remain open. The public testnet, public explorer and binary installers remain unavailable.</p></article>
</div></div></section></div>'''


def rewrite_current(name, markup, state):
    if not state:
        return markup
    if state['phase'] == 'starting':
        replacements = {
            'Mainnet has no launch date.': 'Mainnet startup is scheduled for 30 December at 21:45 UTC.',
            'Mainnet has no announced launch date.': 'Mainnet startup is scheduled for 30 December at 21:45 UTC.',
            'Closed — mainnet incomplete': 'Starting — committed proof pending',
            'Dedicated MeglaBit mainnet parameters, a fresh production genesis and production mining integration still need implementation and verification.': 'The production profile is published. Startup waits for its committed signed proof and live service checks.',
            'No active service': 'Startup waiting for the committed beacon',
            'Not launched — dedicated production parameters and genesis are not implemented.': 'Production profile published; startup awaits the committed proof.',
        }
    else:
        replacements = {
            'Mainnet has no announced launch date.': 'Mainnet is active. Use the verified mining guide for connection information.',
            'Public mining is still closed; no live connection details are published.': 'Public solo mining is open. The mining guide contains the current verified endpoints and worker format.',
            'Public mining is closed. No pool address or payout terms have been approved. A physical miner and an independent operator still need to test the first job, accepted shares and a spendable payment.': 'Public solo mining is open at zero pool fee. Physical ASIC acceptance, confirmed rewards and independent acceptance remain pending.',
            'Not launched — production profile is incomplete': 'Active · public solo mining',
            'There is no public download of release binaries, public mining or connected testnet to join.': 'Binary installers and the connected public testnet remain unavailable. Mainnet mining uses separate activation source and verified endpoints.',
            'Public parameters still need final approval.': 'The production profile records these rules; hardware and independent release acceptance remain open.',
            'How mining will start': 'Mainnet mining',
            'Connected public testnet, public mining, mainnet, a public explorer and binary installers.': 'Connected public testnet, a public explorer and binary installers. Mainnet mining uses the separate activation source described in the mining guide.',
            'Public mining is closed: no public Stratum endpoint, worker account or pool payout terms are available.': 'The tagged local preview cannot join mainnet. Use the mining guide for current production source, endpoints and payout rules.',
            'Mainnet has not launched. The published release supports local test chains; separate candidate startup and gateway code has passed private engineering checks, while production configuration, rollout and hardware acceptance remain unfinished.': 'Mainnet services are active. The older tagged preview remains for local testing; use the separate production source and verified mining guide to join mainnet. Hardware and independent release acceptance remain open.',
            'a connected public testnet, public mining, mainnet, public explorer or binary installers.': 'a connected public testnet, public explorer or binary installers. Mainnet connection information is available in the mining guide.',
            'Mainnet implementation gaps': 'Mainnet service activation',
            'The connected public testnet is closed, and mainnet has no launch date.': 'The connected public testnet is closed. Mainnet services and public solo mining are active.',
            'Private staging': 'Mainnet · owner-managed',
            'Staging nodes': 'Mainnet regions',
            'MeglaBit nodes verify and relay test blocks across 3 regions.': 'Owner-managed mainnet nodes verify and relay blocks across three regions.',
            'The map shows regional staging locations; it does not show public services you can join.': 'The map shows the three owner-managed mainnet locations. Public connection settings are in the mining guide.',
            'Wait for an announced session': 'Public solo mining is open',
            'Public mining is closed. There is no announced public Stratum URL, worker login or payout schedule. The guide explains how to prepare; it does not supply live connection details.': 'The mining guide supplies the three verified Stratum URLs, the full-address worker format and password x. Solo jobs pay the miner address directly at zero pool fee.',
            'Public mining is still closed, and production pool settlement remains to be tested.': 'Public solo mining is open. Physical mainnet acceptance and confirmed rewards remain to be tested.',
            'There is no announced launch date.': 'Mainnet services started on 30 December 2026 after the committed 21:45 UTC beacon.',
            'MEGB · Local regtest preview': 'MEGB · Mainnet',
            'Map of staging nodes': 'Map of operator-managed mainnet nodes',
        }
        if name == 'index':
            markup = markup.replace('<a href="/testing">Start local testing', '<a href="/mining">Start mining')
        if name == 'developers':
            position=markup.find('<h1')
            if position >= 0:
                end=markup.find('</h1>',position)+5
                markup=markup[:end]+'<p>The release metadata API describes the frozen local-regtest preview. Current production service data is available separately at <a href="/mainnet-live.json">mainnet-live.json</a>.</p>'+markup[end:]
    if name != 'status':
        for before,after in replacements.items():
            markup=markup.replace(before,after)
    return markup
