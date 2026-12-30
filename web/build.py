from pathlib import Path
from fingerprint import prepare_assets
prepare_assets()
from random import Random
from tracker import labels, render
from launch_guide import guide_body
from mining_guide import mining_body
from network_regions import network_section, write_network_css
import re
from base64 import b64encode
from hashlib import sha256
from frame import arrow, html_page, icon, logo, roadmap, site, status
from portals import developers_body, load_release, testing_body
from site_assets import MAP_SCRIPT
from mainnet_public import load as load_mainnet, banner as mainnet_banner, rewrite_current
mainnet_state = load_mainnet()


def page(name, title, desc, body):
    assets = '<link rel="stylesheet" href="/overview-v4.css">'
    if name in ('guide', 'mining'):
        assets += '<link rel="stylesheet" href="/guide-v1.css">'
    if name in ('index', 'network'):
        assets += '<link rel="stylesheet" href="/network-map-v1.css">'
    if name == 'index':
        for script in ('milestones-v4.js', 'stars-v2.js'):
            pin = b64encode(sha256(Path(script).read_bytes()).digest()).decode()
            assets += f'<script defer src="/{script}" integrity="sha256-{pin}"></script>'
    if name in ('index','network'):
        pin = b64encode(sha256(Path(MAP_SCRIPT).read_bytes()).digest()).decode()
        assets += f'<script defer src="/{MAP_SCRIPT}" integrity="sha256-{pin}"></script>'
    if mainnet_state and mainnet_state['phase']=='open':
        live_descriptions = {
            'index': ('MeglaBit (MEGB) | Peer-to-peer digital cash', 'Explore MeglaBit mainnet and SHA-256d solo mining. Find verified miner settings, production source, network information and project progress.'),
            'mining': ('MeglaBit mining | Live SHA-256d solo miner guide', 'Connect a SHA-256d ASIC to MeglaBit mainnet. Use three verified Stratum endpoints, your full CashAddr payout address and zero pool fee.'),
            'network': ('MeglaBit network | Mainnet regions and connectivity', 'Explore the three owner-managed MeglaBit mainnet regions in New Jersey, Europe and Singapore. View network information and mining instructions.'),
            'guide': ('MeglaBit guide | Mainnet, wallets and mining', 'Get MeglaBit mainnet source, verify its beacon proof and prepare an encrypted native wallet backup. Follow the public solo mining guide.'),
            'status': ('MeglaBit status | Mainnet service checks and test results', 'Read verified MeglaBit mainnet service checks, genesis proof and engineering results. Hardware mining and independent release acceptance are recorded separately.'),
        }
        if name in live_descriptions: title,desc=live_descriptions[name]
    markup = html_page(name, title, desc, body).replace('</head>', assets+'</head>')
    if mainnet_state:
        markup = markup.replace('<main', '<main', 1)
        position = markup.index('>', markup.index('<main')) + 1
        markup = markup[:position] + mainnet_banner(mainnet_state) + markup[position:]
        if mainnet_state['phase'] == 'open':
            current = {
                'Mainnet has no launch date.': 'Mainnet is active. See the mining guide for verified connection settings.',
                '<span><b>Mainnet</b> Not launched</span>': '<span><b>Mainnet</b> Active — see the mining guide</span>',
                '<dt>Mainnet</dt><dd>Not launched</dd>': '<dt>Mainnet</dt><dd>Active · public solo mining</dd>',
                'MEGB · Local regtest': 'MEGB · Mainnet',
            }
            for old,new in current.items(): markup = markup.replace(old,new)
    markup = rewrite_current(name, markup, mainnet_state)
    Path(name+'.html').write_text(markup)


release_data=load_release()
page('testing','MeglaBit public testing | Local payments and wallet recovery',
     'Follow the complete Ubuntu tester guide: requirements, verified downloads, eight steps, expected results, troubleshooting and GitHub test reports.',testing_body(arrow,release_data))
page('developers','MeglaBit developers | Source kit, CLI and release metadata API',
     'Use the MeglaBit source developer kit, local CLI/RPC reference and anonymous read-only release metadata API. Review the current SDK scope.',developers_body(arrow,release_data))
Path('release-api.json').write_text(__import__('json').dumps(release_data,indent=2)+'\n')


page('guide', 'MeglaBit launch guide | Networks, wallets and mining',
     'Prepare for the first MeglaBit release. Check supported systems, address prefixes, wallet backups, node setup and mining requirements.', guide_body(arrow))

page('mining', 'MeglaBit mining guide | ASIC setup, pools and troubleshooting',
     'Prepare for MeglaBit mining with ASIC requirements, visual pool-setting references, setup steps, accepted-share checks, payout guidance and troubleshooting. Public mining remains closed.', mining_body(arrow))

write_network_css()
page('network', 'MeglaBit network map | Regional staging nodes',
     'Explore the MeglaBit staging network across New Jersey, Europe and Singapore.',
     network_section(status, arrow, full_page=True))

# Curved light paths and constellations behind the original coin.
rng=Random(38)
sky=['''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 700" preserveAspectRatio="none"><defs>
<linearGradient id="blue"><stop stop-color="#357aff" stop-opacity="0"/><stop offset=".6" stop-color="#397fff"/><stop offset=".86" stop-color="#83caff"/><stop offset="1" stop-color="#2780ff"/></linearGradient>
<linearGradient id="gold"><stop stop-color="#ff9f13" stop-opacity="0"/><stop offset=".64" stop-color="#ef9f2d"/><stop offset=".94" stop-color="#ffe1a2"/><stop offset="1" stop-color="#eb931a"/></linearGradient>
<radialGradient id="star"><stop stop-color="#fff"/><stop offset=".12" stop-color="#ffdd85"/><stop offset="1" stop-color="#ef8a00" stop-opacity="0"/></radialGradient></defs>''']
points = []
for i in range(470):
    x,y=rng.randrange(1600),rng.randrange(700)
    if x<650 and 60<y<520: continue
    radius,opacity,color = rng.choice([.45,.65,.9,1.3]),rng.choice([.24,.5,.8]),rng.choice(["#feb75a","#80afff"])
    sky.append(f'<circle cx="{x}" cy="{y}" r="{radius}" opacity="{opacity}" fill="{color}"/>')
    points.append((x,y,radius,opacity,'amber' if color == '#feb75a' else 'ice'))
# The moving highlights reuse the exact curves in the static background.
routes = []
first_curve = len(sky)
for j,c in enumerate(['blue','gold','blue']):
    for i in range(27):
        a=i/26
        start=525+int(110*a)
        end=[105,180,420][j]+int(155*a)
        bend=round(330+180*a+50*j)
        curve = f'M0 {start} C420 {bend} 760 {int(926-320*a)} 1130 {480+i*2} S1450 {end+44} 1600 {end}'
        if i == (0, 9, 18)[j]:
            routes.append(curve)
        sky.append(f'<path d="{curve}" fill="none" stroke="url(#{c})" opacity="{.68 if i%9==0 else .15}" stroke-width="{1.6 if i%9==0 else .7}"/>')
# The animated scene paints its own stars so a dimming star never leaves a fixed dot.
Path('ribbons-v1.svg').write_text(sky[0]+''.join(sky[first_curve:])+'</svg>')
beacons = [(858,452,11),(1376,103,13),(1475,345,12),(664,566,8),(1000,585,7),(796,205,6),(1522,540,4)]
for x,y,r in beacons:
    sky.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="url(#star)"/>')
Path('flow-v3.svg').write_text(''.join(sky)+'</svg>')
# Only the homepage carries the motion layer. The page stays usable without scripts.
trails = ''.join(
    f'<g class="trail"><defs><path id="trace-{n}" pathLength="1000" d="{curve}"/></defs><use href="#trace-{n}"/>'
    f'<use href="#trace-{n}"/><use href="#trace-{n}"/><use href="#trace-{n}"/></g>'
    for n,curve in enumerate(routes))
stars = ''.join(
    f'<g transform="translate({x} {y}) scale({max(.65,r/10)})"><g class="spark">'
    f'<circle r="11" fill="url(#glow-{tone})"/><path '
    f'd="M0 -10Q1 -1 9 0Q1 1 0 10Q-1 1 -9 0Q-1 -1 0 -10Z"/></g></g>'
    for i,(x,y,r) in enumerate(beacons+[(771,92,5)])
    for tone in ['ice' if i%2 else 'amber'])
# Anchor each glow to a dot in the artwork. The browser chooses when it lights up.
glows = ''.join(
    f'<radialGradient id="glow-{key}"><stop stop-color="white"/><stop offset=".17" stop-color="{core}"/>'
    f'<stop offset=".36" stop-color="{edge}" stop-opacity=".45"/><stop offset="1" stop-color="{edge}" stop-opacity="0"/></radialGradient>'
    for key,core,edge in [('ice','#daefff','#509fff'),('amber','#fff1bb','#ffac39')])
glow_radius = {.45:4, .65:5, .9:6, 1.3:7}
twinkles = ''.join(
    f'<circle cx="{x}" cy="{y}" r="{glow_radius[r]}" fill="url(#glow-{tone})" opacity="{opacity/4:g}"/>'
    for x,y,r,opacity,tone in points)
lights = f'''<svg class="light-field" aria-hidden="true" focusable="false" viewBox="0 0 1600 700"
 preserveAspectRatio="none"><defs>{glows}</defs><g class="twinkles">{twinkles}</g>
 <g class="sparks">{stars}</g><g class="traces">{trails}</g></svg>'''
stats=''.join(f'<div>{icon(d)}<div><small>{label}</small><b>{value}</b></div></div>' for label,value,d in [
('Supply cap','21M MEGB','M3 6a9 3 0 1 0 18 0a9 3 0 1 0-18 0v12a9 3 0 0 0 18 0V6M3 12a9 3 0 0 0 18 0'),
('Block target','5 minutes','M12 2a10 10 0 1 0 .01 0M12 6v6l4 2'),
('Mining algorithm','SHA-256d','M12 2l10 5v10l-10 5-10-5V7zM2 7l10 5 10-5M12 12v10'),
('Initial reward','25 MEGB','M12 2l8 4v6q0 6-8 10-8-4-8-10V6zM8 11l3 3 5-5')])
faq=''.join(f'<details><summary>{q}</summary><p>{a}</p></details>' for q,a in [
('Can I buy or send MEGB today?','Mainnet has not launched. The published release supports local test chains; separate candidate startup and gateway code has passed private engineering checks, while production configuration, rollout and hardware acceptance remain unfinished. The MEGB used in private tests has no monetary value and cannot be transferred to a future public network.'),
('Can I mine MeglaBit with an ASIC?','MeglaBit uses SHA-256d. A private trial verified rented hardware mining. Public mining is still closed, and production pool settlement remains to be tested.'),
('Where can I get the software?','Download the <a href="https://github.com/nerdthingsandmore/MeglaBit/releases/tag/regtest-preview-20261229">source preview and developer testing kit</a> for Ubuntu local regtest testing. Desktop wallet binaries are not available. Never share a recovery phrase.'),
('How will new coins enter circulation?','The planned first block reward is 25 MEGB. The subsidy halves every 420,000 blocks, with amounts rounded down to whole atomic units. The genesis block pays zero.'),
('When will mainnet launch?',f'There is no announced launch date. Follow the <a href="{status}">network status report</a> for verified milestones.')])
def row_id(group,heading):
    key = re.sub('[^a-z0-9]+','-',heading.lower()).strip('-')
    return key if group == 'latest' else group+'-'+key

def rows(items, group="regional"):
    return ''.join(f'<article class="row" id="{row_id(group,heading)}"><div><em class="{kind}">{stage}</em></div><h3>{heading}</h3><p>{text}</p></article>' for kind,stage,heading,text in items)
schedule=''
for i in range(5):
    reward=25/2**i
    schedule+=f'''<div class="era"><input id="e{i}" type="radio" name="era" {"checked" if not i else ""}><label for="e{i}">Era {i+1}</label>
    <div class="detail"><small>Block reward</small><b>{reward:g} <span>MEGB</span></b><p>Blocks {1+420000*i:,} – {420000*(i+1):,}</p><div class="bar"><div class="b{i}"></div></div><p>{100/2**i:g}% of the initial reward</p></div></div>'''
filters = ''.join(
    f'<a href="/roadmap?status={key}" data-phase="{key}"><b></b>{label}{arrow}</a>'
    for key,label in labels.items())
progress = f'''<section class="progress" id="roadmap" aria-label="Launch roadmap">
<div class="headline"><h2>Launch progress</h2><p class="summary">Browse by status</p><span class="stamp"></span>
<a class="all" href="/roadmap">All steps {arrow}</a></div>
<div class="strip" aria-hidden="true"></div><div class="phases">{filters}</div>
<p>Release review is waiting on recorded dependency findings, independent acceptance and owner launch decisions.</p>
<a class="text" href="{status}#dec30-mainnet-readiness">Read the latest testing results {arrow}</a></section>'''
public_testing_intro=f'''<section class="portal" id="public-testing" aria-labelledby="public-testing-title"><div class="reporting">
<div><p class="eyebrow">For public testers</p><h2 id="public-testing-title">Start with a local trial</h2>
<p>The public preview is source software for Ubuntu 24.04 x86-64. Build a node and command-line wallet, confirm two payments and recover an encrypted backup on an isolated chain on your own computer.</p>
<p>No miner, purchase or account is required to download and test. Allow approximately 4 GiB available memory and 4 GiB free disk. The detailed guide includes setup commands, expected output and help with common errors.</p>
<div class="button-row"><a class="button primary" href="/testing">Read the full tester guide {arrow}</a><a class="button" href="/downloads">Public downloads {arrow}</a><a class="button" href="/testing#reporting">Report your result {arrow}</a></div></div>
<div><p class="eyebrow">Understand this preview</p><h2>What is available today?</h2>
<p><strong>Available:</strong> unsigned source downloads, an Ubuntu local payment and recovery trial, developer examples and a read-only release metadata API. Test coins have no monetary value.</p>
<p><strong>Not available:</strong> a connected public testnet, public mining, mainnet, public explorer or binary installers. The map shows regional staging locations; it does not show public services you can join.</p>
<p>Find integration details in the <a href="/developers">developer reference</a>, future network requirements in the <a href="/guide">launch guide</a>, and each project step on the <a href="/roadmap">live roadmap</a>. GitHub handles accounts only when you send a report.</p>
</div></div></section>'''
public_mining_intro=f'''<section class="portal" id="public-miners" aria-labelledby="public-miners-title"><div class="reporting">
<div><p class="eyebrow">For public miners</p><h2 id="public-miners-title">Mining guide, with visual examples</h2>
<p>Learn which ASIC capabilities are needed, what belongs in the pool URL, worker and password fields, how to apply settings, and how to check accepted work. The guide includes reference screenshots, troubleshooting and a report checklist.</p>
<div class="button-row"><a class="button primary" href="/mining">Read the mining guide {arrow}</a><a class="button" href="/mining#visual-guide">View settings screenshots {arrow}</a></div></div>
<div><p class="eyebrow">Before connecting hardware</p><h2>Wait for an announced session</h2>
<p>Public mining is closed. There is no announced public Stratum URL, worker login or payout schedule. The guide explains how to prepare; it does not supply live connection details.</p>
<p>Confirm the network, endpoint, compatible firmware and test window before changing pools or renting hashrate. A connected miner or an accepted share is not a confirmed block or a payment.</p>
<a class="text" href="/mining#session-checklist">Read the preflight checklist {arrow}</a></div></div></section>'''
page('index','MeglaBit (MEGB) | Peer-to-peer digital cash','Explore MeglaBit, a proof-of-work blockchain in private testing. See how payments work, explore MEGB rewards and follow progress toward launch.',f'''
<div class="scene">{lights}<div class="hero wrap"><div class="intro"><small><i></i>MEGB · Local regtest</small>
<h1>Megla<span>Bit</span></h1><h2>Peer-to-peer digital cash</h2>
<p>A proof-of-work blockchain for direct payments, with a target of one block every five minutes. Mainnet has no launch date.</p>
<div class="buttons"><a href="/testing">Start local testing {arrow}</a><a href="/network">Network map</a></div></div>
<div class="art" aria-hidden="true"><div class="orbit"></div><div class="coin">{logo}</div></div>
</div></div>
<div class="wrap">{public_testing_intro}{network_section(status, arrow)}{public_mining_intro}{progress}
<section class="dispatch" id="updates">
<div><small>30 December 2026</small><h2>Testing updates</h2><a class="text" href="https://github.com/nerdthingsandmore/MeglaBit/releases/tag/regtest-preview-20261229">Get the public testing kit {arrow}</a></div>
<div class="recent">
<a href="{status}#dec30-mainnet-readiness"><strong>Mainnet engineering checks</strong><p>Candidate startup and mining-gateway checks passed in isolation, including delayed miner arrival and separate payout addresses. Production rollout and physical mining acceptance remain open.</p>{arrow}</a>
<a href="{status}#dec30-source"><strong>Source startup fix</strong><p>The tagged source preview refuses failed authentication-cookie writes. Its verified archive and testing kit remain unchanged.</p>{arrow}</a>
<a href="/mining"><strong>Mining guide with screenshots</strong><p>See pool-field examples, follow the setup checklist and check accepted work, blocks and payments separately. Public mining remains closed.</p>{arrow}</a>
<a href="/guide#software"><strong>Start local testing</strong><p>Get the Ubuntu source, step-by-step test guide and developer example. No miner, payment or server login is needed.</p>{arrow}</a>
<a href="{status}#dec29-desktop"><strong>Ubuntu patch checks</strong><p>The patched private candidate passed repeatable checks. Component findings and independent release review remain open.</p>{arrow}</a>
<a href="{status}#dec26-ubuntu-runtime-cve-feed-coverage"><strong>Earlier runtime review</strong><p>The 26 December assessment recorded two notices and 22 entries without CVE rules. The latest desktop assessment has a separate inventory.</p>{arrow}</a>
<a href="/guide"><strong>Launch guide</strong><p>Check the approved network prefixes, Ubuntu requirements and wallet recovery steps before the first public release.</p>{arrow}</a>
<a href="{status}#dec20"><strong>Mining recovery tests</strong><p>See how the gateway handled interrupted block submissions and how an outage affected the first block in a simulation.</p>{arrow}</a>
<a href="{status}#dec20-explorer-recovery"><strong>Explorer recovery</strong><p>See what happens to a saved payment history when another block replaces the latest one.</p>{arrow}</a>
<a href="{status}#dec20-completed-checks"><strong>Earlier test review</strong><p>Read the 20 December review of 52 completed steps.</p>{arrow}</a>
</div></section>
<section id="network-design"><small>Network design</small><h2>How MeglaBit works</h2><div class="stats">{stats}</div>
<div class="grid">'''+''.join(f'<article>{icon(d)}<h3>{h}</h3><p>{p}</p></article>' for d,h,p in [
('M3 7h18l-4-4M21 17H3l4 4','Direct payments','A wallet signs a transaction and sends it to peers. The payment creates an output that the recipient can spend with their own key.'),
('M12 2 3 6v6q0 6 9 10 9-4 9-10V6zM8 12l3 3 5-6','Independent checks','Each full node verifies signatures, checks that the funds are unspent and rejects any block that pays too much to its miner.'),
('M12 2 2 7v10l10 5 10-5V7zM2 7l10 5 10-5M12 12v10','Proof of work','Miners compete to find a valid SHA-256d hash. Each new block adds a confirmation to payments already on that chain.')])+f'''</div></section>
<section id="issuance" class="split"><div><small>MEGB issuance</small><h2>Follow the block reward</h2><p>MeglaBit’s genesis block pays zero. The first rewarded block pays 25 MEGB. The subsidy halves every 420,000 blocks, roughly four years at the planned pace.</p><p>Choose an era to compare the first five reward periods. These are planned rules. Test coins have no monetary value.</p></div>
<fieldset><legend>Reward schedule</legend><div class="schedule">{schedule}</div></fieldset></section>
<section id="faq" class="split"><div><small>FAQ</small><h2>Common questions</h2><a class="text" href="{status}">Network status {arrow}</a></div><div>{faq}</div></section></div>''')
trial_steps = {}
for line in Path('roadmap.tsv').read_text().splitlines():
    fields = line.split('|')
    if len(fields) == 4 and fields[0] in (
            'rentalsoak', 'rentaltraffic', 'regionalminerqa', 'seedcandidate',
            'explorerhardware', 'explorerindexload', 'walletcandidate', 'regionalpayment',
            'walletdelivery', 'packagesoak', 'seedregionalbuild', 'testnetpackageguard',
            'ubuntuoperatorkit', 'links', 'dependencies', 'walletrepro',
            'walletregionalbuild', 'ubuntupatchreview', 'ubuntupatchrecheck',
            'ubuntucvecoverage', 'githubprep', 'publictestprep', 'minerguide', 'pendingprep'):
        trial_steps[fields[0]] = fields[1]

payment_rounds_result = {
    'done': ('done','Verified','Repeated payments and recovery','Rented hardware confirmed repeated test payments, including dependent transactions. The wallet recovered later payments and its balance from an early encrypted backup.'),
    'waiting': ('now','At review','Repeated payments and recovery','Earlier hardware payments and wallet recovery passed. Review of the final repeated payment and backup results is still pending.'),
}.get(trial_steps.get('rentaltraffic'),
      ('now','In progress','Repeated payments and recovery','We are testing repeated hardware-confirmed transfers with different fees and transaction dependencies. A final check will restore an early encrypted backup and look for later payments.'))

rental_observation_result = []
if trial_steps.get('rentalsoak') == 'done':
    rental_observation_result.append(
        ('done','Verified','Rental observation','The private observation window finished. Both nodes agreed on the chain, and the records include setup and controlled test interruptions.'))

regional_mining_results = []
if 'regionalminerqa' in trial_steps:
    regional_mining_results.append(
        ('done','Verified','Regional block replay','Two regional staging hosts each replayed the same private fixture through block 604. Both matched the expected chain and unspent outputs and passed the rollback and recovery checks.'))
if trial_steps.get('regionalminerqa') == 'done':
    regional_mining_results.extend([
        ('done','Verified','Regional gateway builds','Europe and Singapore each built the gateway from the same private source and passed all 37 tests in isolated environments.'),
        ('done','Verified','Regional mining jobs','Each gateway obtained a valid mining job from its own isolated node and refused an incorrect worker password. The checks used software clients on the private test chain.'),
    ])

hardware_explorer_results = []
if trial_steps.get('explorerhardware') == 'done':
    hardware_explorer_results.append(
        ('done','Verified','Explorer history from the hardware trial','The private explorer matched 605 blocks and 653 transactions, including the fees on 48 test payments and the balances at 54 addresses. It withheld stale results during a 35-block rollback and recovered after the original chain returned. Offline search passed at four screen widths.'))
if trial_steps.get('explorerindexload') == 'done':
    hardware_explorer_results.append(
        ('done','Verified','Explorer reads during index recovery','Two private trials completed 256 HTTPS reads on the hardware-mined test chain. The explorer withheld 192 reads while the index was building or catching up after a 35-block rollback. Both recovered indexes matched a full rebuild.'))

report_groups = [
    ('dec26', 'Hardware mining trial', [
        ('done','Verified','Direct miner connection','The gateway negotiated the version bits requested by a rented miner. It also passed checks for narrower masks and unsupported features. Both private nodes verified blocks after the corrected gateway took over.'),
        ('done','Verified','Mining node failover','The rented miner kept its connection and submitted accepted work after the primary mining node stopped. Both private validators confirmed blocks from the backup. The gateway also refused backends on the wrong network.'),
        ('done','Verified','Mining share difficulty','The gateway adjusted share difficulty during the rental. The miner submitted accepted work at both settings, and both nodes confirmed blocks after the change.'),
        ('done','Verified','Replacement jobs','A test subscriber received jobs for six new hardware-mined tips. The longest observed delay from backend to subscriber was 220 milliseconds on the tested route.'),
        ('done','Verified','Private mining handoff','A clean build from the private source handoff passed 37 gateway tests. The accompanying block fixture reproduced the final private chain and passed rollback checks in an isolated node.'),
        *regional_mining_results,
        *hardware_explorer_results,
        ('done','Verified','Hardware payments','A rented miner earned test rewards and confirmed a payment and a return transfer. We verified the reward maturity boundary, exact fees and matching blocks across three node processes.'),
        ('done','Verified','Encrypted wallet recovery','A fresh node restored an encrypted wallet backup and recovered the hardware-funded balance and payment history. Locked signing was refused and a recovered key passed a signature check after unlocking.'),
        ('done','Verified','Restart and catch-up','The gateway restart retained the chain and the confirmed payments. Rented hardware produced another block after it reconnected. A separate validation node caught up after a controlled network pause.'),
        payment_rounds_result,
        *rental_observation_result,
    ]),
    ('dec20', '20 December results', [
        ('done','Verified','Explorer balance checks','We removed a block from a test copy of the payment history. In a separate trial we changed one payment by the smallest possible unit. Both changes had left an incorrect balance on screen. The private explorer now hides the balance until it rebuilds the history and confirms the correct amount.'),
        ('done','Verified','Payment history navigation','A slow page change could leave the last address and its balance visible. The explorer now clears those details immediately. We tested navigation at five screen widths and checked that a link to a missing history page shows no balance.'),
        ('done','Verified','Repeatable software tests','All 191 upstream functional tests passed with no skips. A separate MeglaBit check passed 64 unit tests and 17 private runs covering wallets, nodes, payments and software mining. Public mining and downloads remain closed.'),
        ('done','Verified','Package file names','We created 11 test archives with names that could conflict or prevent installation. The updated checker rejected all 11 and accepted all nine existing private packages. Native Windows and macOS testing remains deferred.'),
        ('done','Verified','Wallet rollback','We switched between two private Ubuntu wallet builds. Each time we restored an encrypted backup in a fresh folder, the wallet found a payment made after that backup. The original wallet then showed all three test payments exactly once. Its balance matched the receiving node’s records after fees.'),
        ('done','Verified','Interrupted wallet download','In a private test, we stopped a download partway through. The check rejected it, an older build, a shortened file and an altered file of the correct size. A verified copy from a backup source passed. Public downloads still require a signed release.'),
        ('done','Reviewed','Completed checks','We reviewed all 52 completed steps. We ran fresh checks for 41, reviewed earlier trial records for eight and confirmed three project decisions. All 191 upstream functional tests passed in one isolated run with no skips. The node, seeder and lint suites also passed.'),
        ('done','Verified','Wallet test setup','The Ubuntu test account could not read two setup files after a private extraction. After the fix, three Linux packages each passed two offline launches, a payment, backup recovery and restart. The Windows tests ran under Wine on Linux.'),
        ('done','Verified','Regional data and backups','Fresh clients reached block 109 through each private route and agreed on 110 unspent outputs. Two local backups matched a fresh rebuild. We reviewed records of the earlier regional outages, rollback and off-site recovery.'),
        ('done','Verified','Explorer recovery','Four local clients completed 128 HTTPS reads across eight routes using 50,501 simulated transactions. The private explorer hid balances while its records were out of date. After a restart, the balance returned without a page refresh. Public hosting still needs approval.'),
        ('done','Verified','Saved history pages','When a different block took the same place in the chain, a saved link used to open a different set of payments without warning. The explorer now warns readers, hides the balance and offers a link to the first page of current results for the same address.'),
        ('done','Verified','Mining gateway recovery','In four private trials, the gateway sent a saved block once after a restart, recognized a block already accepted and discarded a third candidate after another block won. The two accepted rewards matured in each trial. All three nodes ran on one machine.'),
        ('done','Verified','Payment checks after recovery','The test gateway withheld unresolved rewards while two nodes disagreed. In separate payment tests with disposable coins, each trial produced one split payment and a recipient spent their share. No physical miner or pool took part.'),
        ('now','Simulated','First block timing','At an assumed 100 trillion hashes per second, the model gave a 95.02% chance of finding the first block within 15 minutes. A one-minute outage reduced that estimate to 93.92%. Actual mining capacity and launch settings are still unknown.'),
        ('done','Approved','Test network name','The project approved <code>meglabittest:</code> as the address prefix for MeglaBit Testnet. The network remains closed. See the <a href="/guide#networks">launch guide</a> for the planned networks.'),
        ('done','Verified','Startup checks','In two offline trials, the node accepted a job request when its latest block was exactly 24 hours old. In a separate run it refused the request at 24 hours and one second. The node also refused a job when the chain had too little accumulated work. These tests used a simulated clock and a historical proof.'),
        ('done','Verified','Sustained payments','Two wallets exchanged 180 payments through a third node over 10 minutes and 29 seconds. The nodes agreed on every block and retained all payments after restart. This was an accelerated private trial.'),
        ('done','Verified','Private downloads','Two private HTTPS sources served the same Ubuntu test package. In each trial, the client rejected 17 invalid cases and used the backup after three failures. The test used temporary keys. A signed release is still pending.'),
        ('done','Verified','Block size limits','Simulating 32 full blocks raised the next block size limit from 32,000,000 to 32,060,419 bytes. A series of small blocks brought it back to the starting limit.'),
    ]),
    ('latest', '19 December results', [
        ('done','Verified','Fee and reward limits','Two payments added 5,604 atomic units in fees to a 25 MEGB test reward. Three nodes rejected a claim one unit above that limit. A claim one unit below it left exactly one unit out of circulation.'),
        ('done','Verified','Spending a reward','In both trials with the Ubuntu package, the nodes rejected an early spend of fees earned in block 150. They checked that it could enter block 250. The wallet then sent the payment and block 251 confirmed it.'),
        ('done','Verified','Explorer during a chain change','Four clients checked the explorer as one block replaced another. It withheld balances while catching up. In each trial, all 400 checks over the next 100 blocks passed, and a fresh rebuild matched all 255 transactions.'),
        ('done','Verified','Wallet address display','A wallet lookup used to drop the marker that identifies a token-aware address. The updated development wallet preserved it in desktop and command-line tests.'),
        ('done','Verified','Explorer load test','Four clients made 128 requests in each of two private trials with 50,501 simulated transactions. The explorer blocked all eight queries that relied on stale data and returned the correct balance after recovery.'),
        ('done','Verified','Regional synchronization','Twelve fresh clients connected through the three private regions in four rounds. All agreed on block 109 and the same set of unspent outputs.'),
        ('done','Verified','Wrong-network payments','In two private runs, a wallet rejected four versions of a proposed testnet address. Its balance stayed unchanged. A payment of 1 test MEGB to the same recipient on the local network then confirmed and survived a restart.'),
        ('done','Verified','Historical proof and software','Two offline trials reproduced the same historical genesis block from the recorded inputs. Each rejected all 55 invalid cases. Both used temporary test keys. Release signing is still pending.'),
        ('done','Verified','DNS outage recovery','In a private trial, both service names stopped resolving while the primary node and download server were offline. A new node used the backup download and synced through one direct peer.'),
        ('done','Verified','Automatic reconnection','A test node received the next block through its second peer. The first peer reconnected after about a minute. All four nodes agreed on block 106 and five confirmations for the test payment.'),
    ]),
    ('guide', 'First release plans', [
        ('done','Selected','Supported systems','The node and desktop wallet will target Ubuntu 24.04 on x86-64 computers. Native Windows and macOS releases are deferred. There is no public download yet.'),
        ('done','Selected','Payment addresses','Use a full CashAddr address with its network prefix. Keep the entire address when copying it. Legacy formats are reserved for compatibility tests.'),
        ('done','Selected','Wallet recovery','Use the wallet’s own encrypted backup. Keep the passphrase separate and restore a copy into an empty wallet folder. Check the payment history and available balance after rescanning. Third-party key transfers are deferred.'),
        ('done','Selected','Read-only explorer','The planned explorer will show the latest block, block details, transactions and address history. Search will accept block heights, block hashes, transaction IDs and full addresses. Public hosting is undecided.'),
        ('now','Pending','Before connecting','The public testnet and mainnet are closed. Connection instructions, signed software, verification details and public mining information will follow approval. Private test balances cannot move to a public network.'),
    ]),
    ('software', 'Software and release', [
        ('done','Verified','Build comparison','Two clean builds on the same Linux machine produced identical node programs and compressed packages. Independent builders still need to repeat the work for release.'),
        ('done','Verified','Package checks','All 19 programs in seven private packages matched their source labels. Four tests with outdated programs stopped before replacing the existing packages.'),
        ('done','Verified','Download recovery','Private tests kept the current version when one server offered an older package and the other was offline. The Linux and Windows trials both passed after the backup returned.'),
        ('now','Partial','Earlier download trial','A local rehearsal rejected an incomplete package, fetched a verified copy from the backup and restored the earlier version. Public downloads still need testing.'),
        ('done','Verified','Source verification','Two release signatures matched the upstream BCHN source archive. Rebuilding the archive from the pinned revision produced identical bytes.'),
        ('done','Verified','Network tests','All 191 baseline functional cases now have passing results across the initial run and retries. The remaining three cases passed in an isolated network. Public IPv6 access is unverified.'),
        ('done','Verified','Rule changes','We checked the block heights and median times that activate development rules. The production settings remain open.'),
    ]),
    ('blocks', 'Genesis and rewards', [
        ('done','Verified','Delayed proof','Startup stayed on hold when proof sources were unavailable, too late, insufficient or on the wrong round. A delayed proof for the required round reproduced the expected test genesis.'),
        ('now','Partial','First block rehearsal','Two offline runs verified a historical proof, accepted the same first block and reopened the saved chain. The test reward was deliberately unspendable. Independent verification is still waiting.'),
        ('done','Verified','First reward replay','Three offline copies started from the same historical proof. The first reward could not be spent in block 100. A signed payment succeeded in block 101 and the recipient spent it in block 102.'),
        ('done','Verified','Delayed restart','One copy stayed at block one while the others reached block 102. After it caught up, all three stored the same 103 blocks, including genesis. This was a local software test.'),
        ('done','Verified','Competing chains','Private nodes followed different blocks when two branches had equal work. After one branch won, the wallet and explorer agreed on the surviving payment. We repeated the test after restoring the source.'),
    ]),
    ('recovery', 'Network and recovery', [
        ('done','Verified','Regional seed checks','Clients starting from scratch reached block 109 through each private region. They agreed on the chain and all 110 unspent outputs in three rounds.'),
        ('done','Verified','Network continuity','Five isolated nodes matched on 100 consecutive block checks over eight minutes. A restarted peer recovered its missed block. Testing on a public network remains open.'),
        ('done','Verified','Regional outages','We isolated Singapore and Europe from the private network one at a time. Each missed one test block. From the moment we reopened each route, Singapore took 5.18 seconds to catch up and Europe took 3.61 seconds. All three regions and the explorer agreed at block 109.'),
        ('done','Verified','Regional upgrade and rollback','After a connection fix, Europe switched builds in 13 seconds and returned to its previous build in 8 seconds. Both times it reconnected automatically. All three regions agreed on block 107 and the same unspent outputs.'),
        ('now','Partial','Loss of New Jersey','Five disposable nodes simulated a hub outage. A fresh peer using a private DNS name and another using a manual address caught up through an alternate path. The actual regional hub stayed online.'),
        ('now','Partial','Sustained operation','All five simulated peers agreed on 61 blocks over five minutes. A restarted peer recovered a missed block. A longer trial with public traffic is still needed.'),
        ('done','Verified','Off-site recovery','Two restores on another host matched the original private database and page at block 109. Retrieval and verification took 2.14 and 1.87 seconds for this small test backup.'),
    ]),
    ('payments', 'Mining and payments', [
        ('now','Partial','Mining gateway','A software worker tested two difficulty levels. The gateway rejected stale and duplicate shares and recovered one reward after a lost reply. Physical mining and pool settlement are still waiting.'),
        ('now','Partial','First reward','Two new private nodes agreed on the first job before mining. A software miner earned 25 test MEGB. After maturity, a payment of 1.00000001 MEGB and its fee left 23.99999780 MEGB. Hardware and pool testing are still open.'),
        ('done','Verified','Split payment','In a private software test, two wallets shared a mature block reward. One recipient spent its share. All five nodes agreed on the remaining balances. The mining pool and hardware trial is still pending.'),
        ('done','Verified','Payout recovery','After a lost reply and a wallet restart, the test found the original payment. Replacing its block moved the payment back to pending. The new block confirmed it once.'),
        ('done','Verified','Reward accounting','Four local nodes agreed on the fees for two transfers. When a different test block replaced an earlier one, the old reward was removed and the payment remained confirmed.'),
    ]),
    ('wallets', 'Wallets', [
        ('done','Verified','Wallet backups','After a key import and a seed change, only the newest of three test backups could spend all four payments. A full rescan of the earlier backups could not recover missing keys.'),
        ('done','Verified','Restore checks','An early test showed the wrong balance when two backup copies shared a folder. The updated Linux and Windows wallets refused conflicting copies. The Windows test ran under Wine on Linux.'),
        ('done','Verified','Windows package','Two copies made from the same Windows binaries matched exactly. Payments, restart and encrypted recovery passed under Wine on Linux. Native testing is deferred.'),
        ('done','Verified','Ubuntu desktop','The Linux wallet started offline twice in a fresh Ubuntu environment. A separate local test confirmed the payment, restored a backup and checked the balance after restart.'),
    ]),
    ('explorer', 'Explorer', [
        ('done','Verified','Payment tracing','In two private trials, the explorer followed payments across 130 blocks and 148 transactions per trial. We checked search, fees and address history at five browser widths.'),
        ('done','Verified','Explorer recovery','The private browser hid balances when the index fell behind and restored them automatically after it caught up. A separate check found a missing block and a payment amount off by one atomic unit.'),
        ('done','Verified','Explorer capacity','Search and delivery checks passed on a private page with 50,050 simulated transactions. We checked the page at phone and desktop widths.'),
        ('done','Verified','Address history','Three private nodes tested a payment from its first appearance through confirmation and replacement. The explorer removed the old credit and matched a fresh rebuild.'),
        ('done','Verified','Interrupted update','We stopped a test database writer during an update. On both runs, reopening the index recovered the previous balance and block.'),
        ('done','Verified','Explorer restore','A restored index matched a fresh rebuild across 108 blocks, 109 transactions and 110 outputs. This first test used a local backup at block 107.'),
        ('done','Verified','Explorer catch-up','A separate copy of the explorer restored from block 107 caught up to 109. It matched a fresh rebuild across 110 blocks, 111 transactions and 112 outputs.'),
    ]),
    ('operations', 'Website and alerts', [
        ('done','Verified','Monitoring after recovery','After monitor setup, a connection timeout and planned outage tests, 244 consecutive local checks passed over four hours. The chain was idle. Sustained public mining still needs testing.'),
        ('done','Verified','Roadmap updates','A test update that dropped a step was rejected. The previous page stayed available, and the next complete update succeeded. Readers saw only complete pages during 24 replacements.'),
        ('done','Verified','Website checks','The local monitor compares the published roadmap with the page served over HTTPS. It also checks for failed updates. Independent monitoring and external alert delivery are still pending.'),
        ('done','Verified','Local alerts','A planned pause in explorer updates triggered a local alert. The last page stayed available, and the alert cleared after the update service resumed.'),
    ]),
]
if trial_steps.get('seedcandidate') == 'done':
    ubuntu_results = [
        ('done','Verified','Wallet-free node package','The clean Ubuntu 24.04 build started on fresh test directories in New Jersey, Europe and Singapore. All three reimported the private chain through block 604 and passed rollback and recovery checks.'),
        ('done','Verified','Package delivery recovery','Private delivery tests rejected an incomplete download and an older package. A verified backup supplied the correct package, and the trial rolled back when the primary source was offline.'),
    ]
    if trial_steps.get('walletcandidate') == 'done':
        ubuntu_results.extend([
            ('done','Verified','Current Ubuntu wallet package','The desktop wallet from the current source passed the offline launcher, QR code, peer payment and restart checks on Ubuntu 24.04.'),
            ('done','Verified','Encrypted wallet upgrade and recovery','Tests switched between the previous and current wallet builds and restored earlier encrypted backups in fresh folders. The wallets recovered all three confirmed payments and their final balance agreed with the peer.'),
        ])
    if trial_steps.get('regionalpayment') == 'done':
        ubuntu_results.append(
            ('done','Verified','Cross-region payments and recovery','The current Ubuntu node and wallet packages exchanged private test payments across New Jersey, Europe and Singapore. A payment confirmed while the Europe test node was stopped. After it caught up, a desktop restored from an encrypted backup recovered both deposits and sent a return payment.'))
    if trial_steps.get('walletdelivery') == 'done':
        ubuntu_results.extend([
            ('done','Verified','Current wallet download recovery','The portable wallet archive passed a private HTTPS rehearsal with temporary signed test metadata. It rejected 17 invalid downloads or records, recovered three times through the backup source and kept the verified copy during a complete outage.'),
            ('done','Verified','Portable wallet upgrade and rollback','The previous and portable packages share a source revision and have distinct archive checksums. The private trial verified each exact package, restored encrypted backups across upgrade and rollback, and recovered three confirmed payments with matching balances.'),
        ])
    if trial_steps.get('packagesoak') == 'done':
        ubuntu_results.extend([
            ('done','Verified','Portable package regression','The exact portable daemon and client passed 64 Python checks and 17 private RPC and CLI functional runs. These covered wallet formats and history, recovery, competing chains, software mining jobs, payment accounting and explorer history.'),
            ('done','Verified','Sustained package payment tests','Two isolated runs using the portable wallet and wallet-free node packages verified 360 test payments. The relay retained a pending payment across six restarts. Each run rechecked the complete chain, wallet balances and confirmed payments after restarting all three nodes.'),
            ('done','Verified','Recovery after abrupt stops','A separate private test of the portable package stopped the sending wallet while its payment was pending, then stopped the relay on the next payment. Both payments confirmed while the affected process was down. After restart, all nodes agreed on the chain and the wallet recorded each payment once.'),
        ])
    if trial_steps.get('seedregionalbuild') == 'done':
        ubuntu_results.append(
            ('done','Verified','Separate-host Ubuntu rebuild','A fresh Singapore build used the same source and matched Ubuntu toolchain as New Jersey. Both executable checksums and the complete package checksum matched. The rebuilt node replayed the private chain through block 604 and passed rollback and recovery checks.'))
    if trial_steps.get('testnetpackageguard') == 'done':
        ubuntu_results.append(
            ('done','Verified','Testnet startup checks','The portable Ubuntu daemon, client and desktop wallet refused 27 unsupported start attempts without creating chain or wallet data. Both RPC and CLI two-node trials rejected draft testnet addresses and retained a valid regtest payment after restart. The public testnet remains closed.'))
    if trial_steps.get('ubuntuoperatorkit') == 'done':
        ubuntu_results.extend([
            ('done','Verified','Private Ubuntu operator kit','The extracted kit compiled the wallet-free node from source and reproduced both executable checksums and the complete reference archive. The rebuilt package replayed the saved chain through block 604 and recovered from a 35-block rollback. The reference desktop wallet passed two isolated starts. Independent reproduction remains pending.'),
            ('done','Verified','Desktop source build checks','A fresh desktop build passed 30 widget checks, QR decoding, peer payment and restart. Encrypted backups recovered three payments across an upgrade and rollback. The earlier recipe exposed a dependency on build-directory paths, addressed by the separate portable build checks.'),
            ('done','Verified','Private candidate review packet','The revised private unsigned Ubuntu packet verified 56 manifest entries, including both packages, the pinned source, build recipes, QA receipts and a runtime security report. It records the required Qt updates. Independent verification, owner approval and release signing remain pending.'),
        ])
    if trial_steps.get('walletrepro') == 'done':
        ubuntu_results.extend([
            ('done','Verified','Portable desktop builds','Two clean builds in different directories produced identical executables and complete wallet archives. The new private recipe uses fixed source paths, a fixed source timestamp and Release with O1 optimization. The candidate passed QR, payment, restart and encrypted recovery checks. The revised operator kit passed extracted smoke tests. Independent verification remains pending.'),
            ('done','Verified','Portable wallet on fresh Ubuntu','A fresh Ubuntu userspace verified 251 distribution package hashes and all 60 wallet runtime versions. The portable wallet passed offline startup, peer payment, backup restore and restart. An encrypted backup made before a payment recovered that payment and funded a confirmed spend. Locked and wrong-passphrase attempts were refused.'),
        ])
    if trial_steps.get('walletregionalbuild') == 'done':
        ubuntu_results.append(
            ('done','Verified','Separate-host portable wallet rebuild','A clean Europe build reproduced all three portable wallet executables from New Jersey. After matching the actual runtime library versions, the complete archives also matched. Europe passed 30 widget checks, QR decoding, peer payment, backup restore and restart. The disposable build was removed. Independent release verification remains pending.'))
    if trial_steps.get('links') == 'done':
        ubuntu_results.append(
            ('done','Verified','Current package regional bootstrap','Three fresh nodes using the current Ubuntu package each synchronized through one private staging route. New Jersey, Europe and Singapore supplied matching block and unspent output state at height 109. The local monitor recorded and cleared a brief Europe connection alert.'))
    if 'dependencies' in trial_steps:
        ubuntu_results.append(
            ('done','Verified','Ubuntu dependency inventory','The two current private Ubuntu packages passed library resolution checks for all five executables. The inventory matched 60 distribution package versions and copyright files, plus four embedded notices against the pinned source. The later patch assessment found required Qt updates, so release dependency acceptance is waiting.'))
    if 'ubuntupatchreview' in trial_steps:
        ubuntu_results.append(
            ('now','Waiting','Ubuntu runtime security patches','The recorded Qt runtime needs published security updates. The patch assessment and scanner controls completed, with three notices naming runtime libraries. Patched dependencies and repeat verification are required before release.'))
    if trial_steps.get('ubuntupatchrecheck') == 'done':
        ubuntu_results.append(
            ('done','Verified','Repeatable runtime patch checks','The offline command reproduced all 1,987 patch results and both scanner controls. Eighteen input and completion checks and seven command failure cases passed. It preserves existing evidence and leaves release security approval open. Required Qt updates remain outstanding.'))
    if trial_steps.get('ubuntucvecoverage') == 'done':
        ubuntu_results.append(
            ('done','Verified','Runtime CVE feed coverage','The follow-up indexed Canonical CVE data for 23 runtime entries. One library matched two notices needing further evaluation. The complete matching subset and scanner controls passed. Twenty-two entries still had no matching rules. Component review and release security acceptance remain open.'))
    report_groups.insert(1, ('dec26-ubuntu', 'Private Ubuntu packages', ubuntu_results))
if trial_steps.get('githubprep') == 'done' and trial_steps.get('publictestprep') == 'done':
    report_groups.insert(0, ('dec29-release', 'Source and local testing', [
        ('done','Available','Public source repository','The source is public on GitHub with Ubuntu build instructions, testing forms and private vulnerability reporting. The exported history was checked for credential patterns and operator details. Private runbooks, deployment files and historical binary packages were excluded.'),
        ('done','Verified','Ubuntu local testing','The headless node and command-line wallet passed 82 quick checks, 17 local functional runs and the tester guide. The guide confirmed two payments, restart and encrypted backup recovery at block 103. Locked-wallet and wrong-passphrase attempts were refused.'),
        ('done','Verified','GitHub CI','The Ubuntu workflow passed on the published source commit, including the build, quick checks and local payment and encrypted recovery trial. The workflow has read-only permissions and does not publish binaries or deploy a network.'),
        ('now','Waiting','Release and network review','Source review and local regtest testing are open. Desktop binaries, final release signing and the connected public testnet still need their remaining dependency, independent review and network approvals.'),
    ]))
if trial_steps.get('minerguide') == 'done':
    report_groups.insert(0, ('dec29-mining', 'Mining documentation', [
        ('done','Published','Public mining guide','The mining guide covers ASIC requirements, pool fields, setup, accepted work, payout checks, solo prerequisites and troubleshooting. It is linked from the site navigation and launch guide. Public mining remains closed, and no live connection values are published.'),
    ]))
if trial_steps.get('pendingprep') == 'done':
    report_groups.insert(0, ('dec29-preparation', 'Remaining work', [
        ('done','Prepared','Remaining project checks','A verified private handoff covers all 35 open steps: 25 waiting, six pending and four deferred. Each brief lists missing inputs, responsible roles, the procedure and required evidence. Blank decision and result forms retain all unapproved fields.'),
        ('done','Verified','Preparation checks','Fourteen checks passed, including refusal of missing steps, claimed approvals, changed records and stale references. The packet matches the current open tracker and pinned private runbooks. Its verifier checks preparation only and cannot authorize a release or network startup.'),
        ('now','Waiting','Outside work and approvals','Independent review and testing, dependency remediation, signing, monitoring contacts and network approvals remain open. Public source and local Ubuntu tests are available. Connected public testing, public mining and mainnet remain closed.'),
    ]))
report_groups.insert(0, ('dec29-dependencies', 'Command-line dependencies', [
    ('done','Verified','Exact command-line runtime','Both recorded executables, their dynamic library requirements and all 12 installed runtime package versions matched. This assessment covers the recorded Ubuntu local regtest candidate. It does not cover the older desktop package.'),
    ('done','Verified','Patch and CVE assessment','All 1,987 Ubuntu patch definitions completed without a matching missing-patch signal. A separate index of 43,601 CVE definitions selected every matching rule. All 113 selected definitions completed, with scanner controls passing for both assessments.'),
    ('now','Waiting','Component findings','The CVE assessment found 14 source-package signals requiring component review. Three runtime packages have no matching rules in either feed. These are not confirmed MeglaBit exploits or a release approval. Desktop Qt remediation and independent acceptance remain outstanding. <a href="https://github.com/nerdthingsandmore/MeglaBit/blob/regtest-preview/doc/meglabit/headless-runtime-assessment.md">Read the findings and exact candidate receipt.</a>'),
]))
report_groups.insert(0, ('dec29-final-review', 'Earlier source test handoff', [
    ('done','Verified','Current source and draft','The current reviewed source archive and Git bundle matched all 2,983 source files. The source-only GitHub draft was updated, and its three downloaded source files matched their checksums. It remains a draft prerelease.'),
    ('done','Verified','Current build and local tests','A fresh command-line build passed executable hardening, 82 quick checks, 17 functional runs and two payments with restart and encrypted backup recovery at block 103. Its 12 runtime packages and shared-library bytes match the recorded dependency assessment. These are project-operated checks.'),
    ('now','Waiting','Release and launch acceptance','The 14 source-package CVE signals, three coverage gaps and desktop Qt updates remain open. Final network inputs, signing identity, independent review and support coverage are still required. Connected public testing, public mining and mainnet remain closed.'),
]))
report_groups.insert(0, ('dec29-libevent', 'Pinned dependency update', [
    ('done','Verified','Libevent security release','The local build now pins upstream libevent 2.1.13-stable and links it statically. Its source hash and upstream signature were verified. Neither executable loads system libevent. The upstream signer is separate from the still-unassigned MeglaBit release signer.'),
    ('done','Verified','Full upstream and node checks','All 54 upstream CTest cases passed locally and on GitHub after two disclosed test-fixture corrections: zero-initialized timers and a scheduled first DNS cancellation. Existing assertions, the other 999 DNS timers and production library source were unchanged. The node passed executable hardening, 88 quick checks, 17 functional runs and two payments with restart and encrypted backup recovery at block 103.'),
    ('done','Verified','Wallet-free replay','A separate wallet-free build with the pinned library replayed the saved private mining-test chain through block 604, matched its unspent outputs and restored the exact state after a 35-block rollback. This used a disposable local node; standing regional services were unchanged.'),
    ('done','Verified','Updated source handoff','The refreshed archive and Git bundle match all 2,986 source files. The source-only draft and all three downloaded assets were verified. The exported source also built and passed its payment/recovery trial without Git metadata. Runtime records cover nine system packages plus the pinned static component. Package-only scan results were carried forward after exact versions, shared-library bytes and unchanged application source were verified.'),
    ('now','Waiting','Remaining dependency and launch work','All 1,987 patch rules completed without a matching patch signal. The separate CVE assessment evaluated all 105 matching definitions and retained 13 source-package signals and three coverage gaps. These are review inputs, not confirmed application exploits or independent acceptance. Desktop Qt, signing, final network settings and independent operator/support work remain open. Public testnet, mining and mainnet remain closed.'),
]))
report_groups.insert(0, ('dec29-desktop', 'Private Ubuntu desktop tests', [
    ('done','Verified','Patched private components','A separate Ubuntu 24.04 candidate uses Qt 5.15.19 with maintained Debian public-source patches, OpenSSL 3.5.10 LTS and pinned static libevent. Source origins were authenticated. Host libraries and standing node services were not replaced.'),
    ('done','Verified','Component regressions','Selected complete Qt codec and XML suites produced 5,050 passes and five declared expected failures. The full OpenSSL functional target passed 4,528 tests. Eight TLS compatibility cases passed, including rejection of the wrong hostname. This is selected Qt coverage, not the entire Qt test collection.'),
    ('done','Verified','Wallet and interface checks','The candidate passed 88 quick checks, 17 functional runs and 59,196 assertions in the dedicated MeglaBit native suite, including all 29,105 external target vectors. Thirty widget checks and an independent QR scan passed. Startup refused failed cookie writes and publication. Payments, restart and encrypted backup recovery passed at block 103.'),
    ('done','Verified','Relocation and encrypted recovery','The complete 75-file packages from two separate application builds match byte-for-byte using the same pinned SDK. A fresh Ubuntu runtime without the build SDK passed two offline launches with no TCP sockets and a confirmed GUI payment at 102. Process maps showed bundled Qt and OpenSSL; QtXml and QtTest were absent. Encrypted upgrade, fallback and recovery confirmed three payments through 105. This is local repeatability, not an independent rebuild.'),
    ('now','Waiting','Dependency and launch acceptance','The new 64-package desktop assessment completed all 1,987 patch rules without a missing-patch signal. All 223 matching CVE rules completed, retaining 20 source-package flags and 34 entries without CVE rules. Three custom Qt source advisories remain recorded. These are review inputs, not confirmed application exploits or acceptance. Independent component, toolchain and license review, owner signing and final network decisions remain open. Public networks and binary releases remain closed. <a href="https://github.com/nerdthingsandmore/MeglaBit/tree/489f9fc998e69e114bb83e90e684fe4ea5995698">View the tested review source.</a>'),
]))
report_groups.insert(0, ('dec30-source', 'Source preview startup fix', [
    ('done','Verified','RPC startup error handling','The tested cookie-write fix is now in the public source preview. Startup refuses a failed write or failed publication of its local authentication cookie. The change handles storage errors; consensus, cryptographic algorithms and public-network permissions are unchanged.'),
    ('done','Verified','Fresh exported-source trial','A new Ubuntu node and command-line wallet built from the exported archive without Git metadata. Hardening, 88 quick checks, all 17 functional scenarios and both cookie-error cases passed. Two payments, restart and encrypted backup recovery completed at block 103. Both the default and published-tag CI runs passed both jobs, including all 54 pinned libevent vendor cases.'),
    ('done','Verified','Public source prerelease','The unsigned source-only prerelease is public. All five current downloads matched their checksums without a GitHub login: the tested source archive, complete 10-commit Git bundle, source checksums and final developer kit with its checksum. Earlier kits are retained as superseded. The source covers all 2,986 tracked files. The kit includes a verified CLI/RPC recipe and read-only Python example. It is a source developer kit, not a stable language SDK or a binary SDK. No public binary or signing acceptance is implied. <a href="https://github.com/nerdthingsandmore/MeglaBit/releases/tag/regtest-preview-20261229">Download the local testing preview.</a>'),
    ('now','Waiting','Runtime and release acceptance','This source build uses nine stock runtime packages plus static libevent. Repeated assessment against the retained 28 December official feed snapshot completed 1,987 patch rules and all 105 matching CVE rules with controls. Thirteen source-package flags and three coverage gaps remain. The separate private desktop report retains its larger inventory and findings. Independent component, toolchain and license acceptance, final network decisions and owner signing remain open. Public networks and binary releases stay closed.'),
    ('now','Started','Private endurance trial','A bounded 24-hour private batch trial started on 30 December with disposable wallets, software-generated blocks, alternating RPC and command-line payments and relay restarts. Short trials and completion-evidence guards passed. The public soak still needs an approved testnet, independent operators and hardware miners. <a href="https://meglabit.org/roadmap#step-soak">View the current trial status.</a>'),
]))
report_groups.insert(0, ('dec30-platform','Public testing and developer tools',[
    ('done','Verified','Testing workflow and account handoff','The <a href="/testing">testing hub</a> covers verified downloads, source setup, local payments and encrypted recovery. Downloads need no account. GitHub handles sign-in and signup for public test reports; this site stores no account passwords. Sign-in navigation was checked. Human GitHub signup and account verification remain outside the automated checks.'),
    ('done','Verified','Browser and accessibility checks','Eight owned pages passed responsive and interaction checks at six widths, including narrow phones. Keyboard focus, native mobile navigation, copy success and fallback, no-script reading and zoom-equivalent reflow passed. Hosted CI passed Chromium, Firefox and Linux WebKit. Sixteen phone and desktop axe scans found no automated violations. Automated checks cover only part of accessibility; this is not a conformity certification.'),
    ('done','Verified','Release API and delivery','The <a href="/developers#release-api">public release metadata API</a> passed anonymous HTTPS reads, HEAD, cross-origin access and unchanged data after write methods were refused. It returns a dated source-release snapshot, not live chain state. Three content-hashed UI assets matched their bytes and returned repeat CDN cache hits. The shared header image changed from 1,934,844 to 27,903 bytes; the animated homepage coin remains. All 345 stars and all three map pins passed pulse and reduced-motion checks.'),
    ('done','Verified','Current source and workflow checks','The public default contains the <a href="https://github.com/nerdthingsandmore/MeglaBit/tree/regtest-preview/web">website sources</a> and <a href="https://github.com/nerdthingsandmore/MeglaBit/tree/regtest-preview/contrib/meglabit/sdk">developer examples</a>. All 3,044 tracked source files matched the canonical manifest. The unchanged node core passed a fresh build, hardening, 88 quick checks, all 17 functional scenarios and payment/recovery at block 103. Default node, vendor and website CI passed, including 54 vendor cases, source-boundary and SDK checks. Three required checks protect future changes. The original source tag and download files remain frozen.'),
    ('now','Waiting','Launch acceptance and sustained testing','The bounded private 24-hour trial is still running. Owner signing custody, final network settings, dependency and independent acceptance, and outside operator checks remain open. Public testnet, mining and mainnet stay closed. Native Windows/macOS releases and prebuilt binary SDKs remain unavailable. Check the <a href="/roadmap">live roadmap</a> for current status; the report above is dated 30 December.'),
]))
report_groups.insert(0, ('dec30-tester-guide','Detailed public tester guide',[
    ('done','Available','A complete public walkthrough','The <a href="/testing">public tester guide</a> explains local regtest, Ubuntu requirements, exact downloads and all eight steps from setup to reporting. It includes expected output, a pass checklist and troubleshooting. The homepage separates available source testing from future public services. The launch guide links directly to the walkthrough.'),
    ('done','Verified','Instructions and page checks','The package, build, quick-check and payment-trial commands match the unchanged final testing kit. Source identity, checksum destinations and expected results were checked. Responsive layout, keyboard navigation, copy controls, no-script reading and automated accessibility checks passed for the updated pages. Source release files and public-network availability are unchanged.'),
]))
report_groups.insert(0, ('dec30-miner-guide','Public mining documentation and visual references',[
    ('done','Available','Miner guide and homepage links','The <a href="/mining">public miner guide</a> now includes a preflight checklist, two labelled <a href="/mining#visual-guide">reference screenshots</a>, device setup, accepted-work checks and separate block and payout evidence. A dedicated homepage section links to the guide and screenshots. The pictures show training screens, not actual ASIC firmware or live mining results.'),
    ('done','Verified','Documentation and delivery checks','The updated homepage, guide and report passed site checks, responsive layout, image loading, keyboard navigation, no-script reading and automated accessibility checks. Nano 3S navigation was checked against Canaan’s official manual; the MeglaBit-specific Nano trial remains deferred. Public mining remains closed and no pool URL, worker login or payout terms were issued.'),
]))
report_groups.insert(0, ('dec30-guides-source','Public guides published with source checks',[
    ('done','Verified','Public documentation source','The current public source includes the complete Ubuntu tester walkthrough, miner setup and preflight checklists, labelled reference screenshots and homepage links. The source tree has 3,046 tracked files. The image examples contain no live pool settings or measured mining results. <a href="https://github.com/nerdthingsandmore/MeglaBit/commit/bb95fa2432ea92c22835e9739fdd7263e1a159b2">Inspect the exact documentation revision.</a>'),
    ('done','Verified','Required GitHub checks','Both review and default-branch workflows passed on the exact revision. Checks include canonical source coverage, 88 quick checks, executable hardening, payments and encrypted recovery at block 103, all 54 vendor tests, 22 public-page tests, five developer-client checks and Chromium, Firefox and Linux WebKit. Sixteen hosted automated accessibility scans found no violations. <a href="https://github.com/nerdthingsandmore/MeglaBit/actions/runs/52709280258">Node and vendor CI.</a> <a href="https://github.com/nerdthingsandmore/MeglaBit/actions/runs/52709280473">Public-site CI.</a>'),
    ('done','Verified','Downloads and source identity','The prerelease now links to the complete tester and miner guides. Its frozen source tag, all attached download files and unsigned prerelease status are unchanged. The source developer kit is not a binary installer or a stable language SDK. Current guide sources and images were checked without a GitHub account.'),
    ('now','Waiting','Launch prerequisites','The six planned launch stages still need their prerequisites: approved explorer hosting and network settings, accepted signed software, independent operators, a future proof round and a launch decision. The bounded private 24-hour trial remains running; it cannot establish public sustained operation. Public testnet, mining and mainnet remain closed. <a href="/roadmap">Read the current roadmap.</a>'),
]))
report_groups.insert(0, ('dec30-regional-health','Three-region private connectivity checked',[
    ('done','Verified','Europe and Singapore attached','Direct checks on New Jersey, Europe and Singapore found all three private staging nodes running on distinct hosts. They agree at block 109, including the block chain, chain work and UTXO state. The existing private build and protocol match across the three hosts.'),
    ('done','Verified','Chain checks and live links','All three nodes passed full chain verification and checks of the recorded payment and next work template. Their services are enabled for automatic startup, with zero automatic node restarts recorded at the check. Fresh peer replies were received from both remote regions, and the original data links stayed connected throughout the check.'),
    ('now','Waiting','Staging scope','This is a dated check of operator-managed private nodes. The topology still uses New Jersey as the hub; the direct Europe–Singapore route remains deferred. Independent launch checks, public testnet access, public mining and mainnet remain separate gates. The bounded private 24-hour trial continues independently. <a href="/roadmap">See the current roadmap.</a>'),
]))
report_groups.insert(0, ('dec30-regression','Fresh regression: node, wallet, site and staging',[
    ('done','Verified','Payments, recovery and retained miner data','A fresh source build passed 88 quick checks, all 17 functional scenarios and the dedicated native correctness suite. The private Ubuntu wallet passed widget and QR checks, payment, encrypted recovery, restart and watch-only tests. Retained ASIC data replayed through block 604 and recovered its exact state after rollback. This was a data replay, not a new physical-miner session.'),
    ('done','Verified','Libraries and package boundaries','Both native builds passed 12 cases and 59,196 assertions each, including 29,105 existing external correctness vectors. The selected Qt codec and XML suites passed 5,050 checks with five expected upstream failures. OpenSSL passed 4,528 functional tests, and eight local TLS compatibility cases passed. Package binding and rejection of altered metadata were checked. Independent component acceptance remains separate.'),
    ('done','Verified','Website, developer examples and downloads','Eight live pages passed checks at six widths, including keyboard navigation, command copying, no-script reading and motion preferences. The tester scope now has an explicit accessibility grouping role. Fresh scans found no automated violations; some gradient contrast checks still require manual review. Hosted Chromium, Firefox and Linux WebKit checks passed. All five recommended unsigned downloads matched their checksums; source, SDK, read-only API and repository controls also passed.'),
    ('done','Verified','Three private staging servers','New Jersey, Europe and Singapore again agreed at block 109, including complete chain, work and UTXO state. Full chain verification, service startup settings, historical payment checks and fresh peer replies passed. Existing data links remained connected after the check. This verifies the existing private staging build, not an upgrade or independent public participation.'),
    ('now','Waiting','Actual elapsed time and outside acceptance','At the 09:38 UTC checkpoint, the separate private endurance trial had completed 11 batches and 1,980 payments. Its full 24-hour result is still pending. Public testnet, public mining, mainnet and signed binary releases remain closed. Fresh hardware and independent operator, signing and component acceptance still require their actual environments. <a href="/roadmap">Follow the live roadmap.</a>'),
]))
report_groups.insert(0, ('dec30-mainnet-readiness','Mainnet and public solo mining are active',[
    ('done','Verified','Actual genesis and three-region startup','The committed Quicknet round 35287912 arrived at 21:45 UTC on 30 December. All three servers verified its actual signature and derived the same genesis. A separate Python serializer agreed with the C++ result. The public precommitment was retrievable before the round. <a href="/mainnet-commitment-20261230.json">Commitment</a> · <a href="/mainnet-beacon-20261230.json">Beacon</a> · <a href="/mainnet-proof-20261230.bin">Verified proof</a>.'),
    ('done','Verified','Three nodes and three public solo gateways','New Jersey, Europe and Singapore are running mainnet nodes and public Stratum gateways. Direct checks found matching genesis, tip, chain work and UTXO state; full chain checks and peer connectivity passed. Six miner-specific payout proposals were accepted and invalid workers were refused. Wallet RPC is disabled on production nodes. The <a href="/mining">live mining guide</a> has connection settings, worker format and wallet instructions.'),
    ('now','Waiting','Physical work, rewards and release acceptance','The verified network is at genesis; no rewarded block was created by QA. Physical ASIC acceptance, confirmed rewards, spendable payouts, independent operator acceptance and owner release signing remain open. Six TH/s is a planning reference, not measured connected capacity. The older tagged local-regtest preview remains separate from the production activation source.'),
]))
topics = [(key,title) for key,title,_ in report_groups]+[('regional','18 Dec regional test')]
jump = ''.join(f'<a href="#{key}">{title}</a>' for key,title in topics)
reports = ''.join(f'<div class="topic" id="{key}">{date}<h2>{title}</h2>{rows(items, key)}</div>'
                  for key,title,items in report_groups
                  for date in [{'dec30-mainnet-readiness':'<small>30 December 2026</small>',
                                'dec30-regression':'<small>30 December 2026</small>',
                                'dec30-regional-health':'<small>30 December 2026</small>',
                                'dec30-guides-source':'<small>30 December 2026</small>',
                                'dec30-miner-guide':'<small>30 December 2026</small>',
                                'dec30-tester-guide':'<small>30 December 2026</small>',
                                'dec30-platform':'<small>30 December 2026</small>',
                                'dec30-source':'<small>30 December 2026</small>',
                                'dec29-desktop':'<small>29 December 2026</small>',
                                'dec29-libevent':'<small>29 December 2026</small>',
                                'dec29-final-review':'<small>29 December 2026</small>',
                                'dec29-dependencies':'<small>29 December 2026</small>',
                                'dec29-preparation':'<small>29 December 2026</small>',
                                'dec29-mining':'<small>29 December 2026</small>',
                                'dec29-release':'<small>29 December 2026</small>',
                                'dec26':'<small>26 December 2026</small>',
                                'dec26-ubuntu':'<small>26 December 2026</small>',
                                'dec20':'<small>20 December 2026</small>',
                                'latest':'<small>19 December 2026</small>'}.get(key,'')])
page('status','MeglaBit | Network status and test results','Read the latest MeglaBit regional test results, mining and wallet checks, and public network availability.',f'''
<div class="wrap"><section class="report">
<div class="bulletin"><div><small><i></i>Source testing · Updated 30 Dec 2026</small><h1>Network status</h1>
<p>The <a href="https://github.com/nerdthingsandmore/MeglaBit">source repository</a> is open for review and local Ubuntu testing. The connected public testnet is closed, and mainnet has no launch date.</p>
<p>There is no public wallet download yet. Patched desktop packages passed private tests; dependency review and release signing remain open.</p>
<a class="text" href="{site}roadmap">View launch roadmap {arrow}</a></div>
<dl class="availability"><div><dt>Private testing</dt><dd>In progress</dd></div>
<div><dt>Source testing</dt><dd>Open locally</dd></div>
<div><dt>Release review</dt><dd>Waiting</dd></div>
<div><dt>Public testnet</dt><dd>Not open</dd></div>
<div><dt>Mainnet</dt><dd>Not launched</dd></div>
<div><dt>Public mining</dt><dd>Not open</dd></div></dl></div>
<div class="log"><aside><small>Test results</small><nav aria-label="Test topics">{jump}</nav></aside>
<div class="topics">{reports}
<div class="topic" id="regional"><small>18 December 2026</small><h2>Regional test</h2>
<div class="grid">'''+''.join(f'<article><small>{region}</small><h3>Block 107</h3><p>{detail}</p></article>' for region,detail in [('New Jersey','Reconnected to both remote peers after restart.'),('Europe','Recovered from height 104 to 106 after a two-block gap.'),('Singapore','Recovered from height 102 to 104 after a two-block gap.')])+f'''</div>
<h2>Regional test details</h2>'''+rows([
('done','Verified','Test payment','All three nodes saw a 1.00000001 MEGB test transfer before it entered block 102. At block 107 it had six confirmations.'),
('done','Verified','Chain agreement','All three regional nodes and the separate explorer node reported the same block hash at height 107.'),
('done','Verified','Explorer recovery','In a separate local test the index removed an invalidated payment after the chain changed. Search showed the winning transaction.'),
('now','Partial','Mining','A temporary node returned a template for height 108 before and after restart. No ASIC or pool payout has been tested.'),
('','At review','Independent review','The internal review restricted explorer access. Follow the roadmap for independent review, release signing and external testing.')])+f'''
<details><summary>Verify the test identifiers</summary><p>Block 107 hash</p><code>4858122771e4c8c719130be88242a8b1c8be95f17d2e7e1609f0a2baf8fad7cf</code><p>Test payment ID</p><code>80658dfeab42b4f849fadf4eb664ce488ef01256dfaf3098f29c43c8d201de63</code></details>
<a class="text" href="{site}roadmap">View all project steps {arrow}</a></div></div></div></section></div>''')

Path('roadmap.html').write_text(roadmap(render(Path('roadmap.tsv'))))

from script_policy import write_script_policy
write_script_policy(Path('.'))
