# MeglaBit public website

Source for the testing hub, developer reference, staging map, guides and dated
reports. The site uses Python's standard library to render static pages.
The release JSON is a reviewed snapshot; roadmap.tsv here is a source snapshot,
not a live project-status feed. The live tracker is https://meglabit.org/roadmap.

Public guides:

- [Ubuntu tester walkthrough](https://meglabit.org/testing): setup, exact commands,
  expected output, recovery and reports.
- [ASIC miner guide](https://meglabit.org/mining): readiness, pool fields, share
  checks, troubleshooting and clearly labelled reference screenshots.
- [Miner visual references](https://meglabit.org/mining#visual-guide): browser-rendered
  training screens, not ASIC firmware or live results. The original PNGs are
  [pool settings](mining-settings-guide-v2.png) and
  [monitoring](mining-monitor-guide-v2.png). They contain no live connection values.
  Actual Nano 3S device screens are linked in the guide to Canaan's official manual.

Public mining, connected testnet access and binary installers remain closed.
The live site can receive newer editorial/status updates than this source snapshot.

Build and check from this directory:

```sh
python3 -B build.py
python3 -B -m unittest test_overview test_portals
```

The build generates content-hashed UI assets and exact script policies. The
example nginx.conf uses placeholder deployment paths and certificate names.
It is not an installer or a copy of the production host configuration.
Only rendered pages, the reviewed release JSON and public assets belong in
the web root. Never publish this whole source directory.

For browser QA on Ubuntu 24.04 with Python 3.12:

```sh
python3 -m venv ../site-qa
../site-qa/bin/pip install --require-hashes -r tests/requirements.txt
../site-qa/bin/python -m playwright install --with-deps chromium firefox webkit
../site-qa/bin/python -IB tests/fetch_axe.py
../site-qa/bin/python -IB tests/browser.py
../site-qa/bin/python -IB tests/compatibility.py
```

Browser checks serve built pages inside Playwright's request router. They do
not submit reports, create accounts or deploy a service. The pinned axe-core
4.14.1 engine is fetched only for QA with archive integrity verification and
its license. It is not loaded by visitors. Automated scans cover part of
accessibility; keyboard operation, meaningful text, reflow and forms still
need human review. The site has no audio/video requiring captions.

GitHub handles account creation and sign-in for test reports. Downloads need
no account. The website stores no account passwords and exposes no node RPC.
The release API is public read-only metadata, not live blockchain state.

The homepage retains the animated coin and independently twinkling stars.
Header/footer branding uses the existing small PNG. Map pulses and decorative
motion respect reduced motion and visibility. No motion-control button is added.

These sources do not include server credentials, private operations records,
deployer access, node data, wallets or signing keys. The separate restricted
publisher is operated outside this public source preview.

Code follows the repository's MIT license. The map uses Natural Earth public-
domain land polygons. Project coin and brand artwork is provided for MeglaBit.
Third-party QA dependencies retain their own licenses.

The public download entry point is https://meglabit.org/downloads, which redirects to the tester guide’s complete download section. Two aggregate-only QA snapshots are included as qa-20261230-v1.txt and qa-20261230-v1.json. The example Nginx config exposes only their exact report routes with GET/HEAD. They are dated reports, not live network state or new release approvals.
