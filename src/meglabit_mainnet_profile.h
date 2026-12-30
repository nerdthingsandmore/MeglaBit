// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#pragma once

#include <chainparams.h>
#include <consensus/params.h>
#include <array>
#include <cstdint>
#include <string>
#include <vector>

namespace megb {
/** Explicit candidate inputs. No production values are defaulted or activated. */
struct MainnetWorkPolicy {
    uint256 pow_limit{};
    uint32_t first_reward_bits{0};
    int64_t asert_half_life_seconds{0};
    BlockHash committed_genesis_hash{};
    int64_t genesis_time{0};
};
struct MainnetActivationPolicy {
    int bip16{-1}, bip34{-1}, bip65{-1}, bip66{-1}, csv{-1};
    int uahf{-1}, daa{-1}, magnetic{-1}, graviton{-1}, phonon{-1};
    int upgrade9{-1}, upgrade10{-1}, upgrade11{-1}, upgrade12{-1};
    int64_t axion_time{-1}, upgrade2027_time{-1};
    uint64_t block_size_floor{0};
    double generated_block_percent{0};
};
struct MainnetNetworkPolicy {
    CMessageHeader::MessageMagic disk_magic{}, wire_magic{};
    int p2p_port{0}, rpc_port{0}, onion_port{0};
    std::string cashaddr_prefix;
    std::array<std::vector<uint8_t>, CChainParams::MAX_BASE58_TYPES> base58_prefixes{};
    std::vector<std::string> dns_seeds;
    std::vector<std::string> fixed_seeds;
};
/**
 * Build independent candidate consensus settings, not inherited BCH mainnet
 * settings. Throws std::invalid_argument for incomplete/inconsistent input.
 * This does not verify a serialized genesis, a beacon proof, a release signature
 * or acceptance evidence, and cannot select or start a network.
 */
/** Validate numeric/activation settings before a future genesis is known. */
void ValidateMainnetConsensusPolicy(const MainnetWorkPolicy &work,
                                   const MainnetActivationPolicy &activation);
/** Numeric defaults for help; this does not verify a genesis identity. */
Consensus::Params MainnetConsensusTemplate(const MainnetWorkPolicy &work,
                                         const MainnetActivationPolicy &activation);
Consensus::Params BuildMainnetConsensus(const MainnetWorkPolicy &work,
                                      const MainnetActivationPolicy &activation);
/** Validate connection/encoding shape and collisions with inherited profiles.
 * Does not resolve DNS, bind a socket, approve inputs or alter active Params(). */
void ValidateMainnetNetwork(const MainnetNetworkPolicy &network);
} // namespace megb
