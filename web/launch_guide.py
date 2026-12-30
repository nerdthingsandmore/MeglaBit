"""Public local-source testing and approved launch prerequisites."""

chapters = [
    ('networks', 'Network names', 'Choose the right network', [
        ('MeglaBit Testnet', 'The project approved <code>meglabittest:</code> for test addresses. The public test network is closed. Its genesis block and final network settings still need review.'),
        ('MeglaBit mainnet', 'The <code>meglabit:</code> prefix identifies mainnet addresses. Mainnet has no announced launch date. A test balance cannot be moved to mainnet.'),
        ('Local development', 'Addresses beginning with <code>meglabitreg:</code> belong to private tests. The balances have no monetary value. The prefixes here identify networks. None is a complete payment address.'),
    ], 'profile', 'Track testnet approval'),
    ('software', 'Software', 'Check the release before installing', [
        ('Download the local testing kit', 'Open the <a href="https://github.com/nerdthingsandmore/MeglaBit/releases/tag/regtest-preview-20261229">public source prerelease</a> and download <code>meglabit-public-testing-kit-20261230-final.zip</code>, its final checksum file and the attached source archive. The guide inside starts with Ubuntu 24.04 x86-64 setup and checks local payments, restart and encrypted recovery. It needs no ASIC, payment, server login or firewall change. Use new build and test directories.'),
        ('Developer tools', 'The source developer kit includes CLI/RPC setup, API help and a tested read-only Python example using the standard library and the built client. The source archive includes headers, build scripts and the functional test framework. There is no stable language SDK or prebuilt binary SDK in this preview.'),
        ('Check the platform', 'The first node and desktop wallet target Ubuntu 24.04 on x86-64 computers. Native Windows and macOS releases are deferred. No public binary installer is available.'),
        ('Understand the signature status', 'The current source preview has unsigned checksums. They check integrity and do not establish an owner signing identity or independent acceptance. A future binary release must have a signed file list and an independently confirmed signing key fingerprint. Follow that release’s verification procedure before installing.'),
        ('Check the file', 'On Ubuntu, run <code>sha256sum -c TESTING_KIT_20261230_FINAL_SHA256SUMS</code> with the final testing ZIP beside it. Compare the attached source archive against <code>SOURCE_SHA256SUMS</code> before extracting it. Use the attached tested archive rather than GitHub’s automatically generated Source code links. Stop on any mismatch. Earlier kits are superseded.'),
    ], 'mirrors', 'Track download verification'),
    ('node', 'Node setup', 'Before connecting a node', [
        ('Read the launch record', 'Wait for the network rules, genesis proof, approved software version and public peer list. The launch record will identify the agreed source of randomness and the method for reconstructing the first block on the chain.'),
        ('Check the chain', 'Use a separate data folder for each network. Compare the node’s network name and block zero hash with the published record. Stop on any mismatch.'),
        ('Wait for synchronization', 'Compare the latest height and block hash with an independent node. If the tips disagree, pause payments and mining until the difference is understood. Connection commands and peer addresses will follow network approval.'),
    ], 'bootstrap', 'Track peer discovery'),
    ('payments', 'Payments', 'Check a payment address', [
        ('Receive', 'Use Receive in the wallet for the intended network. Copy the full CashAddr address, including the prefix. If you share a QR code, check the address and amount it contains.'),
        ('Send', 'Compare the entire address with the recipient’s original request. Check the network, amount and fee before confirming. If an address has no prefix or shows a different one, request a new address from the recipient. Never edit the prefix to make it fit.'),
        ('Confirm', 'Keep the transaction ID. Check its confirmations in a synchronized wallet. A payment can lose confirmations when nodes switch to a different chain. Check the current transaction before sending another payment.'),
    ], 'encoding', 'View the wallet policy'),
    ('backups', 'Wallet recovery', 'Make and verify a backup', [
        ('Create a copy', 'Use the wallet’s native encrypted backup. Store its passphrase separately. Replace the backup after changing the passphrase or importing keys. An older copy may still require the earlier passphrase.'),
        ('Restore separately', 'Close the wallet and restore a copy into an empty wallet directory. Keep the original backup intact. Never submit a wallet file or passphrase to an explorer, website or support chat.'),
        ('Check recovery', 'Let the wallet rescan the correct chain. Compare the expected addresses, transaction history and spendable balance. The first release will use native backups. Third-party key transfers are deferred.'),
    ], 'backup', 'View the recovery test'),
    ('mining', 'Mining', 'How mining will start', [
        ('Read the miner guide', 'The <a href="/mining">mining guide</a> covers ASIC requirements, pool settings, accepted shares and troubleshooting. Public mining is still closed; no live connection details are published.'),
        ('Verify the first job', 'The planned genesis reward is zero. Mining starts at height 1 with a subsidy of 25 MEGB. A miner should compare the parent hash and target against the approved launch record before submitting work.'),
        ('Check the reward', 'A block can claim the subsidy plus its transaction fees. The planned subsidy halves after each 420,000 rewarded blocks. The private build uses a 100-block maturity period. Public parameters still need final approval.'),
        ('Wait for access', 'Public mining is closed. No pool address or payout terms have been approved. A physical miner and an independent operator still need to test the first job, accepted shares and a spendable payment.'),
    ], 'asic', 'Track the hardware trial'),
    ('help', 'Status and help', 'Check availability and report problems', [
        ('Service status', 'The planned read-only explorer will support blocks, transactions, address history and search. It has no public endpoint yet. The <a href="/status">network report</a> separates private test results from public availability.'),
        ('Report a local test result', 'Use the <a href="https://github.com/nerdthingsandmore/MeglaBit/issues/new/choose">GitHub issue forms</a> for a test receipt or ordinary bug. Include the commit, Ubuntu version and a short redacted error. Keep wallets, backups, RPC cookies and raw logs private. Use GitHub private vulnerability reporting for sensitive findings.'),
    ], 'handover', 'Track support readiness'),
]


def guide_body(arrow):
    nav = ''.join(f'<a href="#{key}">{label}</a>' for key,label,*_ in chapters)
    content = []
    for number,(key,label,heading,items,step,link) in enumerate(chapters, start=1):
        entries = ''.join(f'<li><h3>{title}</h3><p>{text}</p></li>' for title,text in items)
        content.append(f'<article class="topic" id="{key}"><small>{number:02} / {label}</small>'
                       f'<h2>{heading}</h2><ol>{entries}</ol>'
                       f'<a class="text" href="/roadmap#step-{step}">{link} {arrow}</a></article>')
    return f'''<div class="wrap"><section class="report handbook">
<div class="bulletin"><div><small><i></i>Public local testing · 30 Dec 2026</small><h1>Launch guide</h1>
<p>The source prerelease and developer testing kit are available for local regtest on Ubuntu. Start with the <a href="/testing">complete public tester walkthrough</a> for requirements, commands, expected results and troubleshooting. The chapters below explain future launch prerequisites. There is no public download of release binaries, public mining or connected testnet to join.</p>
<a class="text" href="/status">Check network status {arrow}</a></div>
<dl class="availability"><div><dt>First platform</dt><dd>Ubuntu 24.04 x86-64</dd></div>
<div><dt>Testnet</dt><dd>Closed</dd></div><div><dt>Mainnet</dt><dd>Not launched — production profile is incomplete</dd></div>
<div><dt>Wallet downloads</dt><dd>Unavailable</dd></div></dl></div>
<div class="log"><aside><small>In this guide</small><nav aria-label="Guide chapters">{nav}</nav></aside>
<div class="topics">{''.join(content)}</div></div></section></div>'''
