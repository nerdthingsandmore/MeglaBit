# Dependency and release status

Prepared 29 December 2026. Findings below were recorded on 26 December and
must be refreshed against the final selected source and packages.

| Item | Current boundary |
| --- | --- |
| Existing Qt desktop archive | Required Qt updates remain outstanding. The historical binary archive is excluded from this handoff. |
| MiniUPnPc | Two source-level notices, CVE-2026-110655 and CVE-2026-110656, required component evaluation in the recorded review. |
| Headless preview build | Qt, UPnP, NAT-PMP and ZeroMQ are disabled at compile time. Verify the actual binaries and installed runtime after building. |
| Runtime feed coverage | Twenty-two entries in the earlier desktop inventory had no matching CVE rules. Absence of a rule is not proof of safety. |
| Embedded code | Notices are retained. Independent component, license and security review remains outstanding. |
| Public release | Independent acceptance, signer identity, final manifest and owner publication approval remain open. |

The headless build does not install or bundle Qt and does not patch the old
desktop archive. No final security approval is inferred from build success or
local test results. Run a fresh dependency assessment for every final candidate.

References: [Canonical OVAL data](https://documentation.ubuntu.com/security/security-updates/oval/),
[MiniUPnPc notice 1](https://ubuntu.com/security/CVE-2026-110655),
[MiniUPnPc notice 2](https://ubuntu.com/security/CVE-2026-110656).
