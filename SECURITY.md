# Security reporting and supported scope

There is no production-supported MeglaBit release in this preparation.
The prepared preview is Ubuntu 24.04 x86-64 local regtest using disposable data.
Public testnet, mainnet, public mining and production funds are outside its scope.

Before inviting outside testers, the repository owner must enable GitHub
private vulnerability reporting and verify a monitored response route.
Repository selection and that verification remain unset in this local handoff.

After the owner enables it, use the repository's Security → Advisories →
Report a vulnerability action for sensitive reports. If that action is
unavailable, obtain a private reporting route from the project owner first.
Do not put security details in an ordinary public issue or contact upstream
Bitcoin Cash Node maintainers about this fork's operational systems.

Report the source commit, affected component and version, expected and actual
behavior, and a minimal reproduction using disposable local data. Exclude
wallets, private keys, recovery material, RPC cookies, credentials, personal
information and unredacted production logs. No response-time guarantee has
been established yet.

Known dependency findings and release restrictions are recorded in
[the dependency status](doc/meglabit/dependency-status.md). A successful local
test does not close those findings or establish independent security acceptance.
