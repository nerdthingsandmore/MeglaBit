"""Public local-test workflow and developer reference from reviewed release data."""
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parent


def load_release():
    data=json.loads((ROOT/'public-release.json').read_text())
    if set(data)!={'schema','as_of','phase','source','platform','availability',
                   'artifacts','checks','accounts','links','limitations'}:
        raise ValueError('Unexpected public release fields')
    nested={
        'source':{'commit','tag','repository','release_url'},
        'platform':{'os','architecture','interface'},
        'checks':{'quick_checks','functional_scenarios','vendor_ctests','payment_recovery_height','source_ci','tag_ci','independent_acceptance'},
        'accounts':{'provider','purpose','downloads_require_account','site_stores_passwords','signup_url','signin_url','report_url'},
        'links':{'testing','developers','roadmap','status','security'},
        'limitations':{'signature','scope','runtime_review'},
    }
    if any(set(data[name])!=keys for name,keys in nested.items()):
        raise ValueError('Unexpected nested public fields')
    if data.get('schema')!='meglabit-public-release-v1':
        raise ValueError('Unknown public release schema')
    if not re.fullmatch(r'[0-9a-f]{40}',data['source']['commit']):
        raise ValueError('Expected the full source identity')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',data['as_of']):
        raise ValueError('Expected the review date')
    kinds={'source','source-history','source-checksums','developer-kit','kit-checksums'}
    if len(data['artifacts'])!=5 or {a['kind'] for a in data['artifacts']}!=kinds:
        raise ValueError('Expected exactly the five reviewed artifacts')
    for artifact in data['artifacts']:
        url=urlsplit(artifact['url'])
        if (set(artifact)!={'name','kind','url','sha256','bytes','signed'} or
                not re.fullmatch(r'[A-Za-z0-9_.-]+',artifact['name']) or
                not re.fullmatch(r'[0-9a-f]{64}',artifact['sha256']) or
                type(artifact['bytes']) is not int or artifact['bytes']<=0 or
                artifact.get('signed') is not False or url.scheme!='https' or
                url.netloc!='github.com' or url.query or url.fragment or
                not url.path.startswith('/nerdthingsandmore/MeglaBit/releases/download/') or
                url.path.rsplit('/',1)[-1]!=artifact['name']):
            raise ValueError('Invalid public artifact record')
    for value in data['availability'].values():
        if type(value) is not bool:
            raise ValueError('Expected explicit availability flags')
    # This renderer is for the reviewed local preview. Opening a network or
    # signed binary release requires a new, separately reviewed workflow.
    if (data['phase']!='local-regtest-preview' or
            data['availability']!={'local_regtest':True,'connected_public_testnet':False,
                'public_mining':False,'mainnet':False,'public_binaries':False,'stable_language_sdk':False}):
        raise ValueError('Public availability exceeds this preview scope')
    if data['accounts']['provider']!='GitHub' or data['accounts']['site_stores_passwords'] is not False:
        raise ValueError('Account scope changed')
    if (data['accounts']['signup_url']!='https://github.com/signup' or
            data['accounts']['report_url']!='https://github.com/nerdthingsandmore/MeglaBit/issues/new/choose' or
            data['accounts']['signin_url']!='https://github.com/login?return_to=%2Fnerdthingsandmore%2FMeglaBit%2Fissues%2Fnew%2Fchoose'):
        raise ValueError('Unexpected account destinations')
    return data


def command(key,label,text):
    return f'''<div class="command"><div class="command-top"><span>{escape(label)}</span>
<button type="button" data-copy-command="{key}" aria-controls="{key}" hidden>Copy command</button></div>
<pre id="{key}">{escape(text)}</pre><p role="status" aria-live="polite"></p></div>'''


def testing_body(arrow,data):
    artifacts={a['kind']:a for a in data['artifacts']}
    kit=artifacts['developer-kit'];sums=artifacts['kit-checksums']
    source=escape(data['source']['commit'])
    checks=command('kit-check','Ubuntu Terminal','sha256sum -c TESTING_KIT_20261230_FINAL_SHA256SUMS')
    clone=command('source-clone','Ubuntu Terminal','git clone --branch regtest-preview-20261229 https://github.com/nerdthingsandmore/MeglaBit.git\ncd MeglaBit\ngit rev-parse HEAD')
    build=command('local-build','From the source directory','bash contrib/meglabit/public-testing/build.sh ../meglabit-preview-build')
    trial=command('local-trial','From the same source directory','python3 -IB contrib/meglabit/check_qa.py\npython3 -IB contrib/meglabit/public-testing/smoke.py \\\n  --build ../meglabit-preview-build --work ../meglabit-demo-trial')
    return f'''<div class="wrap portal testing-portal">
<section class="portal-intro"><p class="eyebrow">Public source preview · Ubuntu 24.04</p>
<h1>Test a local payment.<br>Recover the wallet.</h1>
<p>Build MeglaBit, send two test payments and check encrypted backup recovery on your own machine. No miner, purchase, server login or firewall change is needed.</p>
<div class="button-row"><a class="button primary" href="{escape(kit['url'])}">Download testing kit {arrow}</a>
<a class="button" href="#testing-steps">Follow the steps ↓</a></div></section>
<div class="scope-strip" aria-label="Testing scope"><span><b>Platform</b> Ubuntu 24.04 x86-64</span><span><b>Network</b> Local regtest</span><span><b>Coins</b> No monetary value</span></div>
<div class="desk"><div><h2 id="testing-steps">From source to recovery</h2>
<ol class="workflow"><li><h3>Download and check the kit</h3>
<p>Save the <a href="{escape(kit['url'])}">testing ZIP</a> and <a href="{escape(sums['url'])}">its checksum file</a> in the same folder. In Terminal, open that folder and run:</p>{checks}
<p>Expect <code>{escape(kit['name'])}: OK</code>. Stop on a mismatch. Extract the ZIP and open <code>TEST_UBUNTU.md</code>. It includes the Ubuntu package installation command. The checksums are unsigned integrity records.</p>
<ul class="requirements"><li>Regular Ubuntu user, about 4 GiB available memory and 4 GiB free disk.</li><li>Internet for build packages and the pinned libevent source.</li><li>New build and test folders; disposable wallets only.</li></ul></li>
<li><h3>Open the tested source</h3><p>After installing the packages in the kit guide, use the pinned Git tag:</p>{clone}
<p>Compare the full commit with the <a href="#release-record">release record</a>. You can also use the attached <a href="{escape(artifacts['source']['url'])}">tested source archive</a>, after checking <a href="{escape(artifacts['source-checksums']['url'])}">SOURCE_SHA256SUMS</a>. Choose one source route. The kit explains the archive and offline Git-bundle routes.</p></li>
<li><h3>Build, pay and restore</h3><p>Run from the source directory. The output folders must not already exist. The build produces the node and command-line wallet.</p>{build}{trial}
<p>Expect <strong>88 quick checks</strong>, followed by two confirmed payments, restart and encrypted backup recovery at <strong>block 103</strong>. The trial stops its own nodes and writes a small <code>RESULT.json</code> receipt. Its disposable passphrase is discarded; keep these demo wallets out of normal use.</p></li>
<li><h3>Send the result</h3><p>Open the <a href="{escape(data['accounts']['report_url'])}">GitHub report forms</a> and choose <strong>Testing result</strong>. Include the source commit, Ubuntu version, result and small <code>RESULT.json</code>. For a failure, choose Bug report and include the command and a short redacted error.</p>
<p>Keep wallet files, backups, passwords, RPC cookies and raw logs private. Sensitive findings belong in <a href="{escape(data['links']['security'])}">private vulnerability reporting</a>.</p></li></ol></div>
<aside class="receipt" aria-labelledby="release-record"><p class="eyebrow">Verified release record</p><h2 id="release-record">Local preview</h2>
<p>Reviewed 30 December 2026. Source and developer tools, with no binary installer.</p>
<dl><div><dt>Source commit</dt><dd><code>{source}</code></dd></div>
<div><dt>Tag</dt><dd><code>{escape(data['source']['tag'])}</code></dd></div>
<div><dt>Testing kit SHA-256</dt><dd><code>{escape(kit['sha256'])}</code></dd></div>
<div><dt>CI</dt><dd><a href="{escape(data['checks']['tag_ci'])}">Both published-tag jobs passed</a></dd></div>
<div><dt>Signing</dt><dd>Unsigned source prerelease</dd></div></dl>
<a class="button" href="{escape(data['source']['release_url'])}">All current downloads {arrow}</a>
<h3>What stays closed</h3><p>Connected testnet, public mining and mainnet. Signed desktop binaries, native Windows and macOS releases are not available. Independent component and launch acceptance remains open.</p>
<a class="text" href="/roadmap">Read the current roadmap {arrow}</a></aside></div>
<section class="reporting" id="reporting"><div><p class="eyebrow">Accounts for reports</p><h2>Use your GitHub account</h2>
<p>You can download, build and test without an account. GitHub handles sign-in and signup when you submit a public test or bug report. MeglaBit does not ask for or store your GitHub password.</p>
<div class="button-row"><a class="button primary" href="{escape(data['accounts']['signin_url'])}">Sign in on GitHub {arrow}</a><a class="button" href="{escape(data['accounts']['signup_url'])}">Create a GitHub account {arrow}</a></div>
<p class="notes">After creating an account, return here and open the report forms. A GitHub account is for reports, not a wallet or mining account.</p></div>
<div><p class="eyebrow">For developers</p><h2>Read before integrating</h2><p>The developer kit includes local CLI/RPC setup and a read-only Python example. Read the API and SDK scope before connecting your application.</p>
<div class="button-row"><a class="button" href="/developers">Developer reference {arrow}</a><a class="button" href="/guide">Launch guide {arrow}</a></div></div></section>
</div>'''


def developers_body(arrow,data):
    kit=next(a for a in data['artifacts'] if a['kind']=='developer-kit')
    api_example=command('release-api-example','Python 3 · standard library',
        'import json\nfrom urllib.request import Request, urlopen\n\nrequest = Request(\n    "https://meglabit.org/api/v1/release.json",\n    headers={"User-Agent": "MeglaBit-SDK-preview/1.0 (+https://meglabit.org/developers)"},\n)\nwith urlopen(request, timeout=10) as response:\n    release = json.load(response)\n\nassert release["schema"] == "meglabit-public-release-v1"\nprint(release["source"]["commit"])\nprint(release["availability"])')
    rpc_example=command('cli-example','Ubuntu Terminal · use your own disposable data path',
        '../meglabit-preview-build/src/meglabit-cli -regtest \\\n  -datadir="/path/to/your/disposable-demo" \\\n  -rpcconnect=127.0.0.1 -rpcport=18499 getblockchaininfo')
    sample=json.dumps({key:data[key] for key in ('schema','as_of','phase','availability')},indent=2)
    return f'''<div class="wrap portal developer-portal"><section class="portal-intro">
<p class="eyebrow">Developer reference · source preview</p><h1>Build against the<br>tested local node.</h1>
<p>Use the maintained build recipe, inspect the CLI’s own API help and keep integrations on disposable regtest data. Release metadata is public; node and wallet RPC stay on your machine.</p>
<div class="button-row"><a class="button primary" href="{escape(kit['url'])}">Get the developer kit {arrow}</a><a class="button" href="/testing">Run the local trial {arrow}</a></div></section>
<div class="scope-strip"><span><b>Source</b> Ubuntu 24.04 x86-64</span><span><b>Examples</b> Python standard library + CLI</span><span><b>Metadata</b> Read-only JSON</span></div>
<div class="api-layout"><div><section id="release-api"><h2>Public release API</h2>
<p><a href="/api/v1/release.json"><code>GET /api/v1/release.json</code></a> returns the reviewed source revision, five current artifact URLs and SHA-256 values, test receipts, platform and availability flags. No API key or account is required.</p>
<p class="notice">This is a dated release snapshot, not a live blockchain or wallet API. Read <code>as_of</code> and the individual availability flags. The live <a href="/roadmap">roadmap</a> tracks ongoing project work.</p>
<table><caption>Release metadata contract · v1</caption><thead><tr><th scope="col">Field</th><th scope="col">Meaning</th></tr></thead><tbody>
<tr><th scope="row"><code>schema</code></th><td>Require <code>meglabit-public-release-v1</code> before parsing this contract.</td></tr>
<tr><th scope="row"><code>as_of</code></th><td>Date of the reviewed snapshot, in UTC.</td></tr>
<tr><th scope="row"><code>source</code></th><td>Full 40-character commit, tag and public repository/release links.</td></tr>
<tr><th scope="row"><code>artifacts</code></th><td>Five current files with kind, exact name, bytes, SHA-256 and unsigned status. Superseded kits are excluded.</td></tr>
<tr><th scope="row"><code>availability</code></th><td>Separate booleans for local regtest, connected testnet, mining, mainnet, public binaries and stable language SDK.</td></tr>
<tr><th scope="row"><code>checks</code></th><td>Recorded local/CI scope. Independent acceptance is a separate flag.</td></tr></tbody></table>
{api_example}<p class="notes">GET and HEAD only. Send a descriptive application User-Agent, as above; some default library identifiers are blocked by edge protections. Responses use JSON, allow anonymous cross-origin reads and do not set a session cookie. Cache storage is disabled so clients request the current published snapshot. Handle HTTP errors, timeouts and an unknown schema before using artifact links. No funds or credentials belong in a request.</p></section>
<section id="sdk"><h2>Source developer kit</h2><p>The download contains <code>DEVELOPERS.md</code>, a local node recipe and <code>rpc_readonly.py</code>. The example uses Python’s standard library and the built CLI for cookie authentication. It requests only local chain information.</p>
<ul><li>The source archive includes headers, CMake scripts, provenance, notices and the functional test framework.</li><li>The build verifies and compiles pinned libevent. Qt, UPnP, NAT-PMP and ZeroMQ are disabled for this public recipe.</li><li>There is no prebuilt binary SDK or stable Python/JavaScript package. Internal node libraries have no promised external ABI.</li><li>Do not assume a third-party Bitcoin SDK supports MeglaBit prefixes or transaction rules.</li></ul>
<p>Use the source version’s <code>help</code> or <code>help METHOD</code> as the RPC reference. The guide shows how to start a separate loopback-only demo before running:</p>{rpc_example}
<p>The kit’s Python example accepts your built CLI path and disposable data directory. It has a bounded timeout and refuses a non-regtest response. Keep exact amounts as decimal strings or integer atomic units.</p></section>
<section id="workflow"><h2>Changes and test reports</h2><p>Start from the tagged source and new build/test folders. Run quick QA, the local payment/recovery trial and any relevant functional checks. Record the exact commit. Both GitHub jobs must pass for the reviewed source.</p>
<p><a href="{escape(data['accounts']['report_url'])}">Sign in on GitHub to send a test result or ordinary bug</a>. Attach the small receipt and a short reproduction, not the data directory. Use <a href="{escape(data['links']['security'])}">private vulnerability reporting</a> for sensitive findings.</p>
<p>Public networks, signing and independent acceptance are separate gates. A successful local test does not enable a public RPC service or approve a release for real funds.</p></section></div>
<aside class="receipt" aria-labelledby="metadata-snapshot"><p class="eyebrow">Reviewed 30 December 2026</p><h2 id="metadata-snapshot">Snapshot, not chain state</h2>
<div class="command"><pre>{escape(sample)}</pre></div><p>Thirteen source-package flags and three feed-coverage gaps remain in the command-line runtime review. Component, license and independent release acceptance stays open.</p>
<a class="button" href="/api/v1/release.json">Open release JSON {arrow}</a>
<a class="button" href="{escape(data['source']['release_url'])}">Open GitHub prerelease {arrow}</a></aside></div></div>'''
