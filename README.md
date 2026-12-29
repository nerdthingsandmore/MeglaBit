# MeglaBit

MeglaBit (MEGB) is a BCHN-derived development blockchain. This source preview
supports **local regtest only**. Test coins have no monetary value. Mainnet and
the public testnet are disabled, and this preparation does not announce a
public software release.

Start with the [Ubuntu local testing guide](doc/meglabit/public-testing.md).
It builds a command-line node and wallet without Qt, UPnP, NAT-PMP or ZeroMQ,
then runs a disposable payment and encrypted-backup recovery trial on loopback.
No ASIC, server login, domain, public pool or payment is needed for that trial.

The first prepared target is Ubuntu 24.04 x86-64. Native Windows and macOS
releases remain deferred. The desktop wallet and existing binary packages
remain held for dependency remediation and release review.

## Current release boundary

- The public testnet name is MeglaBit Testnet, with `meglabittest:` addresses.
  Its remaining network and consensus settings are not approved for startup.
- The local profile uses `-regtest` and full `meglabitreg:` addresses.
  Its easy, on-demand block generation is for disposable local tests.
- Findings recorded on 26 December include required Qt updates and two
  MiniUPnPc notices awaiting component evaluation. See the
  [dependency review](doc/meglabit/dependency-status.md).
- Independent build and security acceptance, signing, a supported reporting
  route and owner publication approval remain release prerequisites.

Use the repository's bug form for ordinary testing problems after its owner
opens public participation. Read [SECURITY.md](SECURITY.md) before reporting a
security concern. Never attach wallet files, passphrases, RPC cookies or
unredacted system logs.

Project progress: [meglabit.org/roadmap](https://meglabit.org/roadmap).

## Source attribution

The upstream base is Bitcoin Cash Node v29.2.0 at
`07576013c91ff4a3a74acd85f189c69121cdad1b`.
The MeglaBit baseline is `46870283ee5c8822370cb29df5b21103fef2702f` plus the
working-file and preparation changes recorded in `SOURCE_PROVENANCE.json`.
This export starts fresh local history and contains no previous operator
history or live deployment data. Its new commit identifies this exact export.

The [upstream README](doc/upstream-README.md) and
[contribution guide](doc/upstream-CONTRIBUTING.md) remain for attribution and
historical reference. Inherited build instructions and dependency tables may
describe a different platform or version. Their support channels are not
MeglaBit support channels.

See [COPYING](COPYING) and the notices retained with bundled components.
This preparation is not a legal or security approval of a future binary release.
