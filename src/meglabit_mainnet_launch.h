// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#pragma once
#include <meglabit_mainnet_profile.h>
#include <fs.h>
#include <array>
#include <optional>

namespace megb {
struct MainnetGenesisPolicy {
    uint64_t beacon_round{0};
    uint32_t header_time{0}, bits{0};
    // An explicitly committed height-zero limit; rewarded blocks use work.pow_limit.
    uint256 work_limit{};
    uint32_t counters{0}, nonces_per_counter{0};
    std::string message;
};
struct MainnetLaunchProfile {
    MainnetWorkPolicy work;
    MainnetActivationPolicy activation;
    MainnetNetworkPolicy network;
    MainnetGenesisPolicy genesis;
    std::array<uint8_t, 32> commitment_sha256{};
};
using MainnetProof = std::array<uint8_t, 128>;
std::array<uint8_t, 32> MainnetCommitmentDigest(const MainnetLaunchProfile &profile);
bool MainnetBeaconVerifierAvailable();
/** Returns a block only after exact commitment/proof/BLS checks and bounded
 * canonical reconstruction. No sockets, active parameters or files are changed. */
CBlock VerifyMainnetGenesis(const MainnetLaunchProfile &profile, const MainnetProof &proof);
MainnetProof ReadMainnetProof(const fs::path &path);
void VerifySerializedMainnetGenesis(const MainnetLaunchProfile &profile,
                                   const MainnetProof &proof, const std::vector<uint8_t> &bytes);
/** Dedicated independent parameters, built only from a verified launch. */
std::unique_ptr<CChainParams> CreateVerifiedMainnetParams(const MainnetLaunchProfile &profile,
                                                        const MainnetProof &proof);
/** Empty until the actual accepted commitment is placed in the release source.
 * It is never read from a config file, environment variable or command line. */
const std::optional<MainnetLaunchProfile> &CompiledMainnetProfile();
// Metadata for argument help, without an active or valid genesis block.
std::unique_ptr<CChainParams> CreateMainnetHelpParams(const MainnetLaunchProfile &profile);
void RejectMainnetConsensusOverrides();
} // namespace megb
