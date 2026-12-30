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
    platform=command('platform-check','Ubuntu Terminal · check your system',
        'cat /etc/os-release\nuname -m')
    packages=command('build-packages','Ubuntu Terminal · install build tools',
        'sudo apt-get update\nsudo apt-get install build-essential cmake ninja-build git pkg-config python3 \\\n  python3-cryptography libboost-chrono-dev libboost-filesystem-dev \\\n  libboost-test-dev libboost-thread-dev libssl-dev \\\n  libgmp-dev zlib1g-dev libdb5.3++-dev')
    checks=command('kit-check','Terminal · in the folder containing both downloads',
        'sha256sum -c TESTING_KIT_20261230_FINAL_SHA256SUMS')
    clone=command('source-clone','Ubuntu Terminal · get the tagged preview',
        'mkdir -p "$HOME/meglabit-public-test"\ncd "$HOME/meglabit-public-test"\ngit clone --branch regtest-preview-20261229 https://github.com/nerdthingsandmore/MeglaBit.git\ncd MeglaBit\ngit rev-parse HEAD')
    build=command('local-build','From the MeglaBit source directory',
        'bash contrib/meglabit/public-testing/build.sh ../meglabit-preview-build')
    quick=command('quick-checks','From the same source directory',
        'python3 -IB contrib/meglabit/check_qa.py')
    trial=command('local-trial','From the same source directory',
        'python3 -IB contrib/meglabit/public-testing/smoke.py \\\n  --build ../meglabit-preview-build --work ../meglabit-demo-trial')
    download_rows=''.join('<tr><th scope="row"><a href="'+escape(a['url'])+'">'+escape(a['name'])+'</a></th><td>'+format(a['bytes'],',')+' bytes</td></tr>' for a in data['artifacts'])
    checksum_rows=''.join('<dt>'+escape(a['name'])+'</dt><dd><code>'+escape(a['sha256'])+'</code></dd>' for a in data['artifacts'])
    return f'''<div class="wrap portal testing-portal">
<section class="portal-intro"><p class="eyebrow">Public tester guide · Updated 30 December 2026</p>
<h1>Try MeglaBit.<br>Know what to expect.</h1>
<p>Build the node and command-line wallet on Ubuntu, send local test payments and check encrypted backup recovery. This page takes you from setup to a useful test report.</p>
<div class="button-row"><a class="button primary" href="#testing-steps">Start the walkthrough ↓</a>
<a class="button" href="{escape(kit['url'])}">Download testing kit {arrow}</a></div>
<p class="notes">No purchase, ASIC, server login or firewall change is needed. Downloads and local tests need no account. Test coins have no monetary value.</p></section>
<div class="scope-strip" role="group" aria-label="Testing scope"><span><b>Available now</b> Local source testing</span><span><b>Platform</b> Ubuntu 24.04 x86-64</span><span><b>Public testnet</b> Closed</span><span><b>Mainnet</b> Not launched</span></div>
<nav class="button-row" aria-label="Tester guide contents"><a class="button" href="#downloads">Public downloads</a><a class="button" href="#before-you-start">Requirements</a><a class="button" href="#testing-steps">Commands</a><a class="button" href="#expected-results">Pass checklist</a><a class="button" href="#troubleshooting">Troubleshooting</a><a class="button" href="#reporting">Send a result</a></nav>
<section id="downloads" aria-labelledby="downloads-title"><p class="eyebrow">Published and available now</p><h2 id="downloads-title">Public downloads</h2>
<p>Download the source, offline Git history or testing kit directly. These are the verified <strong>unsigned local-regtest preview</strong> files for Ubuntu 24.04 x86-64. The kit contains instructions and developer examples; it is not a compiled wallet installer.</p>
<table><caption>Published source preview and guide kit · no account required</caption><thead><tr><th scope="col">Download</th><th scope="col">File size</th></tr></thead><tbody>{download_rows}</tbody></table>
<details><summary>Show SHA-256 checksums for all five files</summary><dl class="receipt">{checksum_rows}</dl><p>Compare the complete hash after downloading. An unsigned checksum checks the bytes; it does not authenticate a release signer.</p></details>
<div class="button-row"><a class="button" href="/reports/qa-20261230-v1.txt">Read public QA report {arrow}</a><a class="button" href="/reports/qa-20261230-v1.json">QA results as JSON {arrow}</a></div>
<p class="notes">Source and documentation are public. Connected testnet access, public mining and signed binary installers require separate release steps. <a href="/mining">Check mining availability</a> or <a href="/roadmap">follow progress</a>.</p></section>
<div class="api-layout"><div>
<section id="before-you-start"><p class="eyebrow">What you are testing</p><h2>A small blockchain on your computer</h2>
<p>MeglaBit is a proof-of-work digital cash project. A node checks blocks and transactions; a wallet manages the keys used to spend coins. In this preview, <strong>regtest</strong> means an isolated test chain. The trial starts its own nodes on loopback and generates blocks in software. You are not joining an online network or mining valuable coins.</p>
<ul class="requirements"><li><strong>System:</strong> Ubuntu 24.04, x86-64. Native Windows and macOS releases are deferred; this guide does not establish WSL support.</li><li><strong>Capacity:</strong> approximately 4 GiB available memory and 4 GiB free disk for source, build and disposable data.</li><li><strong>Access:</strong> an ordinary Ubuntu user with sudo for installing Ubuntu packages. Build and test as that ordinary user.</li><li><strong>Connection:</strong> internet for packages, GitHub and the pinned libevent source. The payment trial uses only your computer’s loopback network.</li><li><strong>Experience:</strong> you should be comfortable pasting commands in Terminal. A disposable Ubuntu VM is useful if you do not want a development environment on your main computer.</li></ul>
<p class="notice">This is an unsigned source preview for evaluation. There is no binary installer or desktop application in this recipe. Use new folders and disposable wallets; keep existing wallets, backups and real funds out of the trial.</p></section>
<section><h2 id="testing-steps">The complete walkthrough</h2><p>Open Ubuntu Terminal with <strong>Ctrl + Alt + T</strong>. Run each command block in order and wait for it to finish. Do not paste the expected output back into Terminal. Build time depends on your computer and connection.</p>
<ol class="workflow">
<li><h3>Check the computer</h3>{platform}<p>Check that the output identifies <strong>Ubuntu 24.04</strong> and <code>x86_64</code>. If it differs, this guide’s tested platform does not match your machine.</p></li>
<li><h3>Install the Ubuntu packages</h3>{packages}<p>Ubuntu may ask for your local sudo password; no characters appear while you type it. Confirm the package installation if prompted. Wait for the normal shell prompt to return. If either package command fails, resolve the error before continuing.</p></li>
<li><h3>Download and verify the guide kit</h3><p>Save these two files in the <strong>same folder</strong>: <a href="{escape(kit['url'])}">{escape(kit['name'])}</a> and <a href="{escape(sums['url'])}">the final kit checksum file</a>. In Files, open that folder, right-click an empty area and choose <strong>Open in Terminal</strong>. Run:</p>{checks}
<p>Expect <code>{escape(kit['name'])}: OK</code>. Stop on <code>FAILED</code> or a missing file. Check that your browser has not renamed a duplicate download. Extract the ZIP with Files and open <code>TEST_UBUNTU.md</code> for the offline guide.</p>
<p>The kit contains instructions, a report template and a read-only developer example. It does <strong>not</strong> contain a compiled wallet. SHA-256 checks detect changed bytes; the unsigned checksum is not proof of a publisher’s signing identity.</p></li>
<li><h3>Get the exact tested source</h3><p>Use the Git route below. The <code>MeglaBit</code> folder must not already exist inside <code>meglabit-public-test</code>. A “detached HEAD” notice is expected when checking out this release tag.</p>{clone}
<p>The final line must be <code>{source}</code>. Stop if the full commit differs. Keep this Terminal open in the <code>MeglaBit</code> source directory for the next three steps. The current default branch may be newer; this walkthrough deliberately uses the frozen, tested tag.</p>
<details><summary>Prefer a source archive or an offline Git bundle?</summary><p>Open the <a href="{escape(data['source']['release_url'])}">source prerelease</a>. The attached <a href="{escape(artifacts['source']['url'])}">tested source archive</a> and Git bundle have hashes in <a href="{escape(artifacts['source-checksums']['url'])}">SOURCE_SHA256SUMS</a>. Follow the alternative route in <code>TEST_UBUNTU.md</code> and verify the complete hash before extraction or cloning. Use the attached archive rather than GitHub’s automatic “Source code” links. Choose one source route; do not run all routes into the same folder.</p></details></li>
<li><h3>Build the node and command-line wallet</h3>{build}<p>The build downloads and verifies pinned libevent, compiles the software and checks executable hardening. Wait for successful completion before continuing. It produces <code>meglabitd</code> and <code>meglabit-cli</code> under <code>../meglabit-preview-build/src/</code>. No separate node start command is needed for the automated trial.</p><p>The build folder must be new. Qt desktop, automatic router port mapping and ZeroMQ are disabled for this recipe. This reduces optional dependencies; it does not replace the remaining security review.</p></li>
<li><h3>Run the quick checks</h3>{quick}<p>Expect <code>PASS unit tests {data['checks']['quick_checks']}</code> for this tagged revision. Record any failed, skipped or incomplete check. A different result is not a pass.</p></li>
<li><h3>Run payments, restart and recovery</h3>{trial}<p>The test directory must be new. The script starts disposable nodes, confirms two payments, checks restart and recovers an encrypted backup. It also checks refusal of locked-wallet and wrong-passphrase attempts.</p><p>Expect <code>PASS local regtest: two confirmed payments, restart and encrypted backup recovery at block {data['checks']['payment_recovery_height']}.</code></p><p>The script stops its own nodes on success or failure. Your receipt is <code>../meglabit-demo-trial/RESULT.json</code>, relative to the source folder. Demo files remain in that test folder. Their generated passphrase is intentionally discarded; these wallets are not for later use.</p></li>
<li><h3>Check the result and report it</h3><p>Compare your run with the <a href="#expected-results">pass checklist</a>, then use the <a href="{escape(data['accounts']['report_url'])}">GitHub report forms</a>. Choose <strong>Testing result</strong> for a completed run or <strong>Bug report</strong> for a failure. The <a href="#reporting">report checklist below</a> shows exactly what to include.</p></li>
</ol></section>
<section id="expected-results"><p class="eyebrow">Before calling it a pass</p><h2>Check all four outcomes</h2>
<table><caption>Expected results for the tagged local preview</caption><thead><tr><th scope="col">Stage</th><th scope="col">What you should see</th></tr></thead><tbody>
<tr><th scope="row">Identity</th><td>The full source commit matches the release record; the kit checksum reports OK.</td></tr>
<tr><th scope="row">Build</th><td>The build and executable hardening checks finish successfully.</td></tr>
<tr><th scope="row">Quick QA</th><td><code>PASS unit tests {data['checks']['quick_checks']}</code>, with no failed or incomplete check.</td></tr>
<tr><th scope="row">Payment trial</th><td>Two confirmed payments, restart and encrypted recovery at block {data['checks']['payment_recovery_height']}, plus a small <code>RESULT.json</code> receipt.</td></tr></tbody></table>
<p>A local pass demonstrates this workflow on your computer. It does not establish public peer discovery, ASIC compatibility, pool payouts, explorer availability, production performance or launch approval.</p></section>
<section id="troubleshooting"><h2>If something goes wrong</h2>
<details><summary>The checksum says FAILED or a file is missing</summary><p>Keep the exact final ZIP and its matching final checksum file together. Check the filenames, including any duplicate-download suffix. Download both again from the linked prerelease if necessary. Do not run files whose checksum still fails.</p></details>
<details><summary>A command, header or build package is missing</summary><p>Return to step 2 and check the package installation output. Confirm you are on Ubuntu 24.04 x86-64 and in the top-level source folder containing <code>CMakeLists.txt</code>, <code>src</code> and <code>contrib</code>. If installation or a pinned download fails, retain the short error for your report; do not skip the check or substitute a different library version.</p></details>
<details><summary>The build or test folder already exists</summary><p>The scripts deliberately refuse to overwrite old data. For a retry, use a different new folder name. Change the build path consistently in both build and trial commands. Change the trial’s <code>--work</code> path to a new name as well. Keep failed-run files private for diagnosis; do not delete an existing wallet to make a command run.</p></details>
<details><summary>The payment trial fails, stalls or prints no PASS</summary><p>Report the last completed stage, the exact command and a short redacted error. An interrupted or incomplete run is not a pass. Keep its work folder private; <code>RESULT.json</code> may be absent if the run failed before it could write a receipt. Do not disable authentication, open RPC ports or upload the data folder to troubleshoot this local trial.</p></details>
<details><summary>I have Windows, macOS or a physical ASIC</summary><p>This walkthrough is for Ubuntu source testing. Native Windows and macOS releases are deferred. A separate Ubuntu 24.04 x86-64 computer or VM can follow this guide. Public mining is closed: no public Stratum endpoint, worker account or pool payout terms are available. Read the <a href="/mining">mining guide</a> for the planned scope before arranging hardware.</p></details></section>
</div><aside class="receipt" aria-labelledby="release-record"><p class="eyebrow">Release record · 30 December 2026</p><h2 id="release-record">The version to test</h2>
<p>Unsigned source prerelease. Use this fixed revision for comparable reports.</p>
<dl><div><dt>Source commit</dt><dd><code>{source}</code></dd></div><div><dt>Tag</dt><dd><code>{escape(data['source']['tag'])}</code></dd></div><div><dt>Testing kit SHA-256</dt><dd><code>{escape(kit['sha256'])}</code></dd></div><div><dt>Tagged-source CI</dt><dd><a href="{escape(data['checks']['tag_ci'])}">Both published-tag jobs passed</a></dd></div></dl>
<a class="button" href="{escape(data['source']['release_url'])}">All current downloads {arrow}</a>
<h3>Not available yet</h3><p>Connected public testnet, public mining, mainnet, a public explorer and binary installers. The regional map shows staging locations; it is not an invitation to connect.</p><p>No payment is needed to join this local trial.</p>
<a class="button" href="/roadmap">See current progress {arrow}</a><a class="button" href="/status">Read dated test results {arrow}</a></aside></div>
<section class="reporting" id="reporting"><div><p class="eyebrow">Give us a useful result</p><h2>What to send</h2>
<ul class="requirements"><li>The full source commit and Ubuntu version.</li><li>Whether the build and hardening checks passed.</li><li>The quick-check count and payment-trial result.</li><li>The small <code>RESULT.json</code> receipt, if produced.</li><li>For a failure: the exact command, last completed step, expected result and short redacted error. State that the run failed or was incomplete.</li></ul>
<div class="button-row"><a class="button primary" href="{escape(data['accounts']['report_url'])}">Open test and bug forms {arrow}</a></div>
<p>Review every attachment before posting. Keep wallet files, encrypted backups, passwords, private keys, RPC cookies and raw logs private. Send sensitive findings through <a href="{escape(data['links']['security'])}">private vulnerability reporting</a>.</p></div>
<div><p class="eyebrow">Accounts and next steps</p><h2>GitHub handles reports</h2><p>You can download, build and test <strong>without an account</strong>. GitHub handles sign-in and signup for submitting reports. MeglaBit does not ask for or store your GitHub password. A report account is not a wallet or mining account.</p>
<div class="button-row"><a class="button" href="{escape(data['accounts']['signin_url'])}">Sign in on GitHub {arrow}</a><a class="button" href="{escape(data['accounts']['signup_url'])}">Create a GitHub account {arrow}</a></div><p class="notes">After signup and GitHub’s verification, return here and open the report forms. Use the repository to follow any discussion of your report.</p><p>Building an integration? The <a href="/developers">developer reference</a> explains local CLI/RPC, the read-only release metadata API and the current SDK scope. The <a href="/guide">launch guide</a> covers future network, wallet and mining prerequisites.</p></div></section>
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
<p>The <a href="https://github.com/nerdthingsandmore/MeglaBit/tree/regtest-preview/contrib/meglabit/sdk">current developer examples on GitHub</a> also include the bounded release-metadata client and its tests. The tagged source download remains a frozen preview.</p>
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
