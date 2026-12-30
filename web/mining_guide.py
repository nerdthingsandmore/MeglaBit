"""Public mining instructions. Connection details remain unpublished until approved."""

REPOSITORY = 'https://github.com/nerdthingsandmore/MeglaBit'
NANO_MANUAL = 'https://static.canaan.io/prod/u_file/2511/09/file/CAN-AS-UG-QSG_AvalonNano3S-QuikStartGuide-EN_V1.0_20250214_Public.pdf'
SHARES_REFERENCE = 'https://braiins.com/blog/bitcoin-mining-pools-luck-shares-estimated-hashrate'


def table(caption, headings, records):
    return ('<table><caption>'+caption+'</caption><thead><tr>'+
            ''.join('<th scope="col">'+text+'</th>' for text in headings)+
            '</tr></thead><tbody>'+''.join(
                '<tr><th scope="row">'+name+'</th><td>'+text+'</td></tr>'
                for name,text in records)+'</tbody></table>')


def steps(records):
    return '<ol>'+''.join('<li><h3>'+title+'</h3><p>'+text+'</p></li>' for title,text in records)+'</ol>'


def mining_body(arrow):
    from mainnet_public import load, live_body
    from portals import command
    state = load()
    if state and state['phase'] == 'open':
        return live_body(arrow, state, table, command)
    visual_guide = f'''<p>Use these reference screenshots to identify the fields and counters. They were captured from browser-rendered training screens, <strong>not a specific miner’s firmware or a live mining session</strong>. Your device may use different labels and layouts. Bracketed values are placeholders, not connection details.</p>
<p>For actual Avalon Nano 3S app and browser screens, see <a href="{NANO_MANUAL}#page=7">Canaan’s official device screenshots (PDF, pages 7–11)</a>.</p>
<figure><a href="/mining-settings-guide-v2.png"><img src="/mining-settings-guide-v2.png" alt="Reference screen with three numbered fields: pool URL from the official announcement, pool-issued worker name and pool-issued password. Public mining is closed." width="1280" height="900" loading="lazy" decoding="async"></a><figcaption><strong>1. Pool settings.</strong> Match the URL, worker and pool-password fields on your miner. Do not copy the example placeholders. <a href="/mining-settings-guide-v2.png">Open the full-size setup screenshot</a>.</figcaption></figure>
<figure><a href="/mining-monitor-guide-v2.png"><img src="/mining-monitor-guide-v2.png" alt="Illustrative monitoring screen: authorized worker, fresh jobs, accepted shares increasing and rejection reasons to inspect. Sample counters are not measured MeglaBit results." width="1280" height="900" loading="lazy" decoding="async"></a><figcaption><strong>2. Check accepted work.</strong> A connection and hashrate reading alone are insufficient. Compare authorization, jobs and share counters with the pool’s worker view. These sample readings are not a block or payout receipt. <a href="/mining-monitor-guide-v2.png">Open the full-size monitoring screenshot</a>.</figcaption></figure>'''
    availability = table('Public mining availability', ('Item','Current status'), [
        ('Public testnet','Closed — its public network profile is not implemented.'),
        ('Mainnet','Not launched — dedicated production parameters and genesis are not implemented.'),
        ('Pool / Stratum URL','No active mainnet endpoint. A working address will follow deployment and verification.'),
        ('Worker and pool password','Not issued for public mining.'),
        ('Fees and payout terms','Not defined for a live public pool.'),
        ('Source testing','Available on Ubuntu using a local regtest. No ASIC is needed.'),
    ])
    fields = table('Miner and pool-account settings', ('Field','What to enter when mining opens'), [
        ('Pool URL','Copy the exact Stratum address, transport and port from the official announcement. The MeglaBit website address is not a mining server.'),
        ('Worker / username','Use the exact worker string supplied by the pool. A pool may use an account name, an address or a worker suffix. Follow that pool’s format.'),
        ('Password','Use the pool value you are issued. Do not substitute <code>x</code> or leave it blank unless the operator says to. This is not your wallet passphrase or SSH password.'),
        ('Backup pools','Use only announced endpoints for the intended network. If the firmware requires more pool slots, ask the operator how to fill them. Do not leave a backup pointing at another network.'),
        ('Payout address','Set this where the pool requires it, often in the pool account or worker string. Use a complete address from a wallet on that network. Never enter a private key, recovery phrase or wallet backup.'),
    ])
    problems = table('Troubleshooting', ('What you see','What to check'), [
        ('Offline / connection failed','Confirm that a public session is actually open. Check the announced pool address, port and outbound network access. Do not use an old private-test address.'),
        ('Authorization failed','Compare the issued worker and pool password exactly. Avoid extra spaces. Ask the operator to check your worker; do not send a wallet or server password.'),
        ('Hashrate but no accepted shares','Check that jobs are arriving and the pool sees the worker. Share difficulty must suit the miner. Ask the operator about the negotiated difficulty rather than changing random settings.'),
        ('Rejected or stale shares','Record the short rejection reason and counts. Check connection stability and whether work is arriving late. A running fan or a hashrate display alone does not prove accepted work.'),
        ('Wrong address or network','Stop and verify the network. Generate a new address from the correct wallet. Do not edit an address prefix by hand.'),
        ('Accepted shares but no payout','Check the published fee, maturity and minimum-payout rules. A share counter is not a payment. For a sent payout, keep the transaction ID and verify it on the correct chain.'),
    ])
    sections = [
        ('availability','Availability','Can I mine MeglaBit now?',
         '<p><strong>Mainnet mining is not live.</strong> The published software currently runs local regtest chains only. Dedicated MeglaBit mainnet parameters, a fresh production genesis and production mining integration still need implementation and verification. The earlier ASIC trial used disposable test coins.</p><p>The owner has requested a production launch. <a href="/status#dec30-mainnet-readiness">Read the actual implementation gaps</a> and follow the <a href="/roadmap#step-mainnetimpl">mainnet implementation step</a>. A working public pool URL will be published after the production service is deployed and tested.</p>'+availability+
         '<p>Wait for a confirmed session and connection details before booking rented hashrate for a MeglaBit trial. Check the <a href="/status">network status</a> for changes.</p>'),
        ('requirements','Requirements','What you need',steps([
            ('A suitable ASIC','MeglaBit uses SHA-256d. A miner needs compatible SHA-256 work support and custom pool settings. Matching the algorithm alone does not confirm that every model and firmware will work with the pool.'),
            ('A working local network','Use the manufacturer’s power supply and cooling guidance. Connect the miner to a stable network and use its local management interface. A normal pool connection is outbound; do not expose wallet RPC or open inbound ports to join a pool.'),
            ('Confirmed pool details','Before starting, obtain the network name, Stratum URL, worker format, authentication requirements, trial window and payout terms. No pool partnership or public solo service is confirmed here.'),
        ])),
        ('session-checklist','Before you start','Confirm the session before powering a trial',steps([
            ('Check the official announcement','Confirm the network, start and end time, supported miner or firmware, pool address and transport. A website or staging map is not an announced mining session.'),
            ('Get all the required values','You need the exact pool URL, worker format, pool-password instructions and the operator’s reporting route. If payouts are part of the session, confirm the address format, fee, minimum payment, maturity and schedule first.'),
            ('Ask for a connection preflight','Have the announced pool operator confirm that its endpoint is ready and your model’s work format and share difficulty are supported. An algorithm label alone is insufficient. No fixed share interval is guaranteed.'),
            ('Start rentals only after readiness','Do not book paid hashrate for this closed public service. For a future approved trial, wait until the connection details and timing are confirmed, and keep a plan to stop or restore the miner at the end.'),
        ])),
        ('visual-guide','Screenshots','Pool settings and monitoring at a glance',visual_guide),
        ('pool-settings','Pool settings','What goes in the pool settings',fields+
         '<p>These are field explanations, not live connection values. No public worker or password is supplied on this page.</p>'),
        ('setup','ASIC setup','Connect your ASIC when mining opens',steps([
            ('Keep your current settings','Save your current pool configuration privately before changing it. Note the miner model and firmware version.'),
            ('Open the miner’s settings','Use the manufacturer’s app or local web interface. Open Pool Config or the equivalent pool settings screen.'),
            ('Enter the announced values','Fill the pool URL, worker and password from the approved session instructions. Configure backups only if the operator supplies them.'),
            ('Apply the change','Save or submit the configuration. Restart the miner if its firmware requires it, then return to its dashboard.'),
            ('Check both sides','Look for a connected worker, incoming jobs and accepted shares on the miner and pool dashboard. Keep an eye on rejections and reconnects. Restore your earlier configuration when the trial ends.'),
        ])+f'<p><strong>Avalon Nano 3S:</strong> Canaan’s browser instructions use <strong>Pool Config</strong>, then <strong>Submit</strong>; return to <strong>Dashboard</strong> and use <strong>Reboot</strong> to apply the configuration. The app uses its own save and device-authentication flow. A management login or confirmation password is separate from the pool password. See pages 7–11 of the <a href="{NANO_MANUAL}">official Nano 3S quick-start guide</a> for the device screens. Follow the manual for your firmware. The MeglaBit-specific Nano 3S trial is still deferred.</p>'),
        ('accepted-work','Accepted work','Check that work is being accepted',steps([
            ('Jobs and authorization','A successful connection should receive fresh work after the pool authorizes the worker. An authorization error needs to be fixed before leaving the miner running.'),
            ('Accepted shares','Check accepted shares and the pool’s worker view over time. Pool hashrate is estimated from submitted work and can differ from the device’s short-term display.'),
            ('Blocks and payments','An accepted share is evidence of work submitted to the pool. It is not proof that a block was found or a payment was sent. Block production and pool payment rules are separate checks.'),
        ])+f'<p>For background, see Braiins’ <a href="{SHARES_REFERENCE}">explanation of shares and estimated hashrate</a>. It describes general pool behavior, not MeglaBit payout terms.</p>'),
        ('test-record','Test checklist','What counts as a useful mining test',table('Record the stages separately',('Stage','Evidence to record'),[
            ('Connection','The miner reaches the announced endpoint, authorizes and receives fresh jobs. Record the network and UTC observation window.'),
            ('Accepted work','Accepted shares increase on the miner and the pool identifies the correct worker. Record start and end counters, rejected or stale counts and their short reasons. Difficulty and elapsed time affect the number of shares.'),
            ('Recovery','If the operator has approved a reconnect test, reconnect once and check that authorization, jobs and accepted work resume. Do not interrupt a shared pool or repeatedly reboot the miner.'),
            ('Block result','Only report a found block when the operator supplies a block identifier and its acceptance is verified on the intended chain. Shares alone do not establish this.'),
            ('Payout result','Only report a payment when there is a transaction ID and the correct wallet or approved explorer confirms it. Record confirmations separately from an unpaid pool balance.'),
            ('End of trial','Stop the trial or restore the saved pool settings, confirm the destination and send the agreed report. Do not leave rented or physical hardware on an expired session.'),
        ])+'<p>Report each stage as passed, failed, incomplete or not tested. A successful share test does not imply a block, payout or mainnet launch.</p>'),
        ('rewards','Wallet and payouts','Use the right wallet and payout rules',steps([
            ('Confirm the network','The approved future testnet prefix is <code>meglabittest:</code>. Mainnet uses <code>meglabit:</code>. The current local regtest uses <code>meglabitreg:</code>. Always use a complete address from the correct wallet; a prefix by itself is not an address.'),
            ('Read the pool’s terms','Fees, payout thresholds, maturity and payment schedules have not been published for public MeglaBit mining. Check those terms when an operator announces a pool.'),
            ('Keep test funds separate','Test coins have no monetary value. Local regtest balances cannot be transferred to a future public network. A pool only needs the information required by its published account and payout rules, never your wallet recovery material.'),
        ])+'<p>Read the <a href="/guide#backups">wallet backup guide</a> before using wallet recovery features.</p>'),
        ('solo','Solo mining','What solo mining needs',
         '<p>Solo ASIC mining needs a validating node and a compatible mining server that gives the ASIC Stratum work. The wallet or node RPC address does not become a pool address just by entering it in the miner.</p>'
         '<p>The public source currently provides local node and wallet testing. A public Stratum deployment and reviewed solo setup have not been released. Keep node administration and RPC private.</p>'),
        ('troubleshooting','Troubleshooting','If the miner is not working',problems),
        ('reporting','Report a problem','What to include in a report',
         '<p>Record the miner model, firmware, software commit if applicable, UTC time, connection state, accepted and rejected counts, and a short redacted error. These details are more useful than a full configuration screenshot.</p>'
         f'<p>Use the <a href="{REPOSITORY}/issues/new/choose">GitHub issue forms</a> for ordinary problems or questions. Keep pool passwords, account details, wallet files, RPC cookies, private server addresses and raw logs out of public reports. Use <a href="{REPOSITORY}/security/advisories/new">private vulnerability reporting</a> for security findings.</p>'),
        ('software-testing','Test the software','You can test the software now',
         '<p>The Ubuntu 24.04 source test builds the node and command-line wallet, sends local test payments and checks encrypted backup recovery. It uses loopback and needs no ASIC, public server login or paid hashrate.</p>'
         '<p>Follow the <a href="/testing">complete Ubuntu public tester guide</a> for exact commands, expected output and reporting. This local trial does not connect a physical miner or join a public mining network.</p>'),
    ]
    navigation=''.join(f'<a href="#{key}">{label}</a>' for key,label,_,_ in sections)
    articles=''.join(f'<article class="topic" id="{key}"><small>{number:02} / {label}</small><h2>{heading}</h2>{body}</article>'
                     for number,(key,label,heading,body) in enumerate(sections,1))
    return f'''<div class="wrap"><section class="report handbook mining-guide">
<div class="bulletin"><div><small><i></i>Public miner guide · Updated 30 Dec 2026</small><h1>Mining guide</h1>
<p>Prepare your ASIC, understand the pool fields, follow visual examples and check accepted work. Public mining is not open yet; this guide explains how to prepare for an announced session.</p>
<a class="text" href="#visual-guide">See the settings screenshots {arrow}</a>
<a class="text" href="/status">Check network status {arrow}</a></div>
<dl class="availability"><div><dt>Algorithm</dt><dd>SHA-256d</dd></div><div><dt>Public mining</dt><dd>Closed — mainnet incomplete</dd></div>
<div><dt>Public pool URL</dt><dd>No active service</dd></div><div><dt>Local source tests</dt><dd><a href="/testing">Available — start here</a></dd></div></dl></div>
<div class="log"><aside><small>In this guide</small><nav aria-label="Mining guide chapters">{navigation}</nav></aside>
<div class="topics">{articles}</div></div></section></div>'''
