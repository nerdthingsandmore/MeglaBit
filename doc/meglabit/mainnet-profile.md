# Mainnet parameter implementation — development candidate

`meglabit_mainnet_profile` constructs explicit candidate consensus settings and
checks connection/encoding metadata. It does not select a network or enable
mainnet. The default daemon remains regtest-only.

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
or live mining. The actual serialized genesis, proof binding and production
startup integration still need implementation, final inputs and validation.
The public pool, payout policy and outside hardware checks are separate work.

Do not remove the current startup restriction to use inherited CMainParams.

CI builds the native test target and requires all 18 cases, including the existing
29,105 ASERT correctness vectors. The retained numeric fixture is checked into
`src/test/data/meglabit_asert_vectors.txt`; the source manifest covers its exact
bytes. Address/key collision checks compare every encoding role across inherited
profiles, including a new address prefix matching an inherited script prefix.
