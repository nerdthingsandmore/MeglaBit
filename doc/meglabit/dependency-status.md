# Dependency and release status

Updated 29 December 2026. The command-line runtime now has its own
[assessment and exact candidate receipt](headless-runtime-assessment.md).
All 1,987 published-patch rules completed with no matching patch signals.
The separate CVE check found 14 source-package signals needing component
review. Three runtime packages have no matching rules in either feed.
This keeps dependency acceptance open.

The revised build script pins upstream **libevent 2.1.13-stable**, which includes
the vendor's security fixes, and links it statically. It verifies the archive
SHA-256 before building and rejects an unexpected system-libevent link.
The archive's detached signature was also checked during preparation; the
[source record](../../contrib/meglabit/public-testing/libevent-source.json)
identifies that upstream key and the release notes. This key is separate from
the still-unassigned MeglaBit release signer.

The separate CI vendor job and optional local upstream test run apply two
disclosed fixture corrections: it
zero-initializes the two stack timers and queues the first DNS cancellation
before dispatch. The remaining 999 stress-test timers, existing assertions
and production library source remain unchanged. The patch and its digest
are recorded in the build directory. The normal CI job checks the node,
while the vendor job runs the full upstream suite. Both must pass. Pinned
include and library paths are checked in both project CMake configurations.

The earlier 12-package assessment remains an exact historical record. A build
using the revised recipe needs its own runtime inventory, static-component
record and review. The other source-package findings, missing coverage,
desktop Qt remediation and independent acceptance remain open.

The desktop findings below were recorded on 26 December. Preserve those
results and refresh every assessment against the final selected packages.

| Item | Current boundary |
| --- | --- |
| Existing Qt desktop archive | Required Qt updates remain outstanding. The historical binary archive is excluded from this handoff. |
| MiniUPnPc | Two source-level notices, CVE-2026-110655 and CVE-2026-110656, required component evaluation in the recorded review. |
| Headless preview build | Qt, UPnP, NAT-PMP and ZeroMQ are disabled at compile time. Verify the actual binaries and installed runtime after building. |
| Headless runtime review | The 29 December assessment matched 12 recorded packages. Fourteen CVE source-package signals require review; three packages have no matching USN or CVE rules. No application exploit or release acceptance is established by these results. |
| Runtime feed coverage | Twenty-two entries in the earlier desktop inventory had no matching CVE rules. Absence of a rule is not proof of safety. |
| Embedded code | Notices are retained. Independent component, license and security review remains outstanding. |
| Public release | Independent acceptance, signer identity, final manifest and owner publication approval remain open. |

The headless build does not install or bundle Qt and does not patch the old
desktop archive. No final security approval is inferred from build success or
local test results. Run a fresh dependency assessment for every final candidate.

References: [Canonical OVAL data](https://documentation.ubuntu.com/security/security-updates/oval/),
[MiniUPnPc notice 1](https://ubuntu.com/security/CVE-2026-110655),
[MiniUPnPc notice 2](https://ubuntu.com/security/CVE-2026-110656).
