# Command-line runtime assessment

29 December 2026

**Dependency review remains open.** This assessment concerns the recorded
Ubuntu 24.04 x86-64 local regtest candidate built from source commit
`aa14f3d4adcf2d2623a11df4541545dd92180615`. It does not approve
a binary release, a public network or the older desktop package.

## What was checked

Both recorded executable hashes, their dynamic library requirements and the
resolved installed package versions matched the 12-package inventory. Qt,
UPnP, NAT-PMP and ZeroMQ are absent from this candidate. The
[machine-readable receipt](headless-runtime-assessment.json) gives the exact
program and feed digests, package versions, coverage and results.

- All 1,987 definitions in Canonical’s Noble USN feed were evaluated. None
  matched a missing published patch for this runtime.
- All 43,601 definitions in the separate CVE feed were indexed. Every rule
  matching a recorded package was retained with its complete input closure.
  The selected 113 definitions passed schema validation and evaluation:
  14 source-package signals and 99 false results.
- Old-libc positive and empty-manifest negative controls passed for both
  assessments. Ten report-parser checks passed.
- Three runtime packages have no matching USN or CVE rules:
  `libdb5.3++t64`, `libgmp10` and `libgmpxx4ldbl`. They remain coverage gaps.

The USN feed is dated `2026-12-28T14:15:06` and the CVE feed
`2026-12-28T14:50:09`. These are different datasets: a clear
published-patch result does not clear unresolved CVE findings.

## Matched source-package findings

These rows identify further review work. They are not confirmed MeglaBit
exploits or a determination that every binary from a named source package
contains the affected code. In particular, compiler findings need separate
toolchain and runtime-library review. The source status was checked on the
linked Ubuntu page where available.

| Advisory | Matched source package | Noble source status |
| --- | --- | --- |
| [CVE-2016-20013](https://ubuntu.com/security/CVE-2016-20013) | glibc | Page unavailable; status not verified |
| [CVE-2026-114690](https://ubuntu.com/security/CVE-2026-114690) | gcc-14 | Vulnerable |
| [CVE-2026-114691](https://ubuntu.com/security/CVE-2026-114691) | gcc-14 | Vulnerable |
| [CVE-2026-115455](https://ubuntu.com/security/CVE-2026-115455) | gcc-14 | Vulnerable |
| [CVE-2026-115456](https://ubuntu.com/security/CVE-2026-115456) | gcc-14 | Vulnerable |
| [CVE-2026-120664](https://ubuntu.com/security/CVE-2026-120664) | openssl | Needs evaluation |
| [CVE-2026-120666](https://ubuntu.com/security/CVE-2026-120666) | openssl | Vulnerable work in progress in 3.0.13-0ubuntu3.19~surge1 |
| [CVE-2026-121481](https://ubuntu.com/security/CVE-2026-121481) | openssl | Vulnerable, fix deferred |
| [CVE-2026-121757](https://ubuntu.com/security/CVE-2026-121757) | glibc | Vulnerable, fix deferred |
| [CVE-2026-125709](https://ubuntu.com/security/CVE-2026-125709) | gcc-14 | Vulnerable |
| [CVE-2026-145112](https://ubuntu.com/security/CVE-2026-145112) | glibc | Vulnerable, fix deferred |
| [CVE-2026-159686](https://ubuntu.com/security/CVE-2026-159686) | gcc-14 | Needs evaluation |
| [CVE-2026-63387](https://ubuntu.com/security/CVE-2026-63387) | libevent | Ignored changes too intrusive |
| [CVE-2026-95690](https://ubuntu.com/security/CVE-2026-95690) | openssl | Vulnerable, fix deferred |

## Before accepting a release

Review each signal against the actual linked binaries and build toolchain.
Record a supported remediation or a justified, independently reviewed
disposition. Review the three coverage gaps, embedded components and
distribution terms. Rerun the inventory, assessment and affected functional
tests after a dependency change. Do not install a proposed work-in-progress
package or replace the system runtime merely because its version is named
on an advisory page.

Current configured package metadata offers the recorded versions for the
four flagged source families. That observation is not a claim that all
possible update channels were checked. The desktop still needs its separate
Qt remediation and complete review. Independent acceptance and owner signing
remain required.

Local source testing stays limited to disposable regtest data. A later
documentation commit does not change the identity of the candidate assessed
here. Reassess the actual programs and runtime used for a future candidate.

Method: [Canonical OVAL documentation](https://documentation.ubuntu.com/security/security-updates/oval/).
The complete matching CVE subset was evaluated; no full-feed CVE scan or
full-feed CVE schema-validation pass is claimed. Extra Schematron validation
was omitted. Release security acceptance remains unset.
