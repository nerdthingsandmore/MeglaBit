# Mainnet parameter implementation — development candidate

`meglabit_mainnet_profile` constructs explicit candidate consensus settings and
checks connection/encoding metadata. It does not select a network or enable
mainnet. The activation branch now includes the production profile in `mainnet-production.json`; ordinary startup still requires its actual verified proof.

This replaces reliance on inherited upstream mainnet defaults for the parameter
construction layer. Inputs are required for initial work, ASERT half-life,
committed genesis identity/time, every activation, block limits, ports, wire/disk
identity and legacy encodings. Confirmed MeglaBit spacing and rewarded-height
halving rules remain fixed. Existing ASERT representation constraints and
canonical compact target checks run before a candidate is constructed.

Connection checks cover collisions with all inherited/development profiles and
bounded canonical seed names; they do not resolve DNS or establish reachability.
No chain selection, RPC, wallet, socket, rental or signing operation is performed.

The tests use synthetic configuration fixtures. Their hashes, targets, half-life,
ports and encoding versions are not chosen production values or a mined genesis.
A populated configuration is not proof of a beacon, signature, independent review
or live mining. The launch module implements canonical proof/genesis verification and the trusted-profile
startup path. Final production inputs and connected launch validation remain outstanding.
The public pool, payout policy and outside hardware checks are separate work.

Do not remove the current startup restriction to use inherited CMainParams.

CI builds the native test target and requires all 26 cases, including the existing
29,105 ASERT correctness vectors. The retained numeric fixture is checked into
`src/test/data/meglabit_asert_vectors.txt`; the source manifest covers its exact
bytes. Address/key collision checks compare every encoding role across inherited
profiles, including a new address prefix matching an inherited script prefix.


The owner requested activation on 30 December 2026. The release source contains
the published production profile and future-round commitment. Config files, environment variables and
CLI arguments cannot replace that profile. A populated source profile is verified
before mainnet chain parameters/data are selected. Regtest remains separately available with `-regtest`.

`mainnet.proof` is an exact 128-byte regular file: ASCII `MBMN0002`, raw 32-byte
commitment SHA-256, uint64 big-endian round, compressed 48-byte signature and raw
32-byte randomness. The pinned Quicknet key/scheme verify the round digest through
blst 0.3.16 at commit e7f90de551e8df682f3cc99067d204d8b90d27ad. Proof loading refuses
symlinks, directories, pipes, short/trailing data; it performs no HTTP requests.

Genesis construction uses the first successful counter/nonce in committed order,
with no more than 16,777,216 trials. Each coinbase has a null input, canonical pushes
of the printable message, raw randomness and a four-byte little-endian counter,
a zero-value OP_RETURN output containing the raw 32-byte commitment digest,
version 1 and locktime zero. Different commitments produce different genesis
identities even when the same public beacon is repackaged. The header has version
1 and a zero previous hash. Exact serialized-byte validation rejects alternatives.

An explicit genesis work limit is included in the commitment. If it differs from
the rewarded-block limit, it is confined to the exact derived genesis hash;
height one and later use the ordinary limit and committed first reward target.
This is an available candidate mechanism, not approval of a production exception.
Legacy networks have no such optional limit. Production cannot use testing
activation, force-block-size or mock-time arguments, including config entries.

The commitment digest is single SHA-256 over the v2 field order in
MainnetCommitmentDigest, using BCHN serialization (little-endian fixed integers,
CompactSize-prefixed strings/vectors and fixed arrays without a length prefix).
The generation percentage is committed as its IEEE-754 binary64 bit pattern.
The digest excludes itself and the future genesis hash. It includes the pinned
beacon identity/key/scheme and timing, fixed economics, work/activation settings,
stable wire/encoding/default-port metadata and all genesis reconstruction fields.
DNS and numeric bootstrap peers are deliberately outside consensus identity, so
new servers can be added without replacing genesis. Artifact
signatures and actual pre-round publication/independent acceptance remain separate
release evidence; a digest alone does not establish them.


The separate `meglabit-proof` utility accepts `BEACON_JSON NEW_OUTPUT_PROOF`.
It uses only the compiled profile, validates the exact public JSON fields and BLS
proof, reconstructs genesis, then writes an owner-only new file. Existing outputs
are preserved. It refuses any beacon not matching the compiled release profile.
No external verifier executable, URL, private key or runtime profile is trusted.

`meglabit-mainnet-fixture`, `meglabit-mainnet-client-fixture` and
`meglabit-proof-fixture` are EXCLUDE_FROM_ALL integration targets. Only these
explicit targets link the historical test factory. It refuses host/public network
namespaces, and its simulated clock is restored after normal parameter handling.
The ordinary daemon, CLI and proof tool never link this factory. The integration
checks canonical proof-before-startup behavior, two matching peers, normal IBD and
peer requirements, the height-one job, mainnet CashAddr, encrypted backup and CLI
cookie handling, restart proof requirements, config/CLI overrides and malformed
inputs. It produces no rewarded blocks and is not actual mainnet/hardware evidence.


The v2 preparation adds numeric fixed-seed discovery and explicit RPC identity
fields (`cashaddr_prefix` and mainnet-only `chain_commitment_sha256`). Seed data is
checked for bounded canonical/routable entries but does not enter the commitment.
The historical test checks fresh, one-day-delayed and expired bootstrap cases.
An operator may set a bounded 172800-second tip-age policy during bootstrap; this
does not relax work validation. Default stale-tip protection remains unchanged.

Production activation uses 300-second spacing, a 7200-second ASERT half-life,
first rewarded bits 1a280830 and the 6 TH/s planning reference. The first target
is fixed; later ASERT targets use the committed genesis clock. A late first
miner can therefore encounter faster subsequent blocks during catch-up. Reward
maturity is 100 blocks, not a guaranteed wall-clock duration. The real future
proof, production deployment and actual ASIC results are separate evidence.
