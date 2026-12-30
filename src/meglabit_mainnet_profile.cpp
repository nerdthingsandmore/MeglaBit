// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#include <meglabit_mainnet_profile.h>
#include <arith_uint256.h>
#include <consensus/consensus.h>
#include <algorithm>
#include <cmath>
#include <limits>
#include <set>
#include <stdexcept>

namespace {
void Require(bool condition, const char *message) {
    if (!condition) throw std::invalid_argument(message);
}
const std::array<std::string, 6> &InheritedNetworks() {
    static const std::array<std::string, 6> names{
        CBaseChainParams::MAIN, CBaseChainParams::TESTNET,
        CBaseChainParams::TESTNET4, CBaseChainParams::SCALENET,
        CBaseChainParams::CHIPNET, CBaseChainParams::REGTEST};
    return names;
}
bool Nonzero(const CMessageHeader::MessageMagic &magic) {
    return std::any_of(magic.begin(), magic.end(), [](uint8_t x) { return x != 0; });
}
bool SeedName(const std::string &name) {
    if (name.empty() || name.size() > 253 || name.front() == '.' || name.back() == '.') return false;
    size_t length = 0;
    char previous = '.';
    for (const unsigned char c : name) {
        if (c == '.') {
            if (length == 0 || previous == '-') return false;
            length = 0;
        } else {
            if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-')) return false;
            if ((length == 0 && c == '-') || ++length > 63) return false;
        }
        previous = c;
    }
    return length != 0 && previous != '-';
}
} // namespace

namespace megb {
void ValidateMainnetConsensusPolicy(const MainnetWorkPolicy &work,
                                   const MainnetActivationPolicy &activation) {
    const auto limit = UintToArith256(work.pow_limit);
    Require(limit > 0 && (limit >> 224) == 0,
            "Mainnet work limit must satisfy the existing ASERT representation bound");
    bool negative = false, overflow = false;
    arith_uint256 target;
    target.SetCompact(work.first_reward_bits, &negative, &overflow);
    Require(!negative && !overflow && target > 0 && target <= limit &&
            target.GetCompact() == work.first_reward_bits,
            "Mainnet first reward target is invalid, noncanonical or exceeds its limit");
    Require(work.asert_half_life_seconds > 0, "Mainnet ASERT half-life is missing or invalid");
    Require(work.genesis_time > 0 && work.genesis_time <= std::numeric_limits<uint32_t>::max(),
            "Mainnet genesis time must fit the block header");
    const std::array<int, 14> heights{
        activation.bip16, activation.bip34, activation.bip65, activation.bip66, activation.csv,
        activation.uahf, activation.daa, activation.magnetic, activation.graviton, activation.phonon,
        activation.upgrade9, activation.upgrade10, activation.upgrade11, activation.upgrade12};
    Require(std::all_of(heights.begin(), heights.end(), [](int h) { return h >= 0; }),
            "Mainnet activation heights must all be explicitly supplied");
    Require(activation.axion_time >= 0 && activation.axion_time <= std::numeric_limits<int>::max() &&
            activation.upgrade2027_time >= 0 && activation.upgrade2027_time <= (int64_t{1} << 32),
            "Mainnet activation times must be explicit header-range values or the disabled sentinel");
    Require(activation.block_size_floor >= LEGACY_MAX_BLOCK_SIZE &&
            activation.block_size_floor <= MAX_CONSENSUS_BLOCK_SIZE,
            "Mainnet block-size floor is outside supported bounds");
    Require(std::isfinite(activation.generated_block_percent) &&
            activation.generated_block_percent > 0 && activation.generated_block_percent <= 100,
            "Mainnet generated-block percentage is invalid");

}

Consensus::Params BuildMainnetConsensus(const MainnetWorkPolicy &work,
                                      const MainnetActivationPolicy &activation) {
    ValidateMainnetConsensusPolicy(work, activation);
    Require(!work.committed_genesis_hash.IsNull(), "Mainnet genesis commitment is missing");
    for (const auto &chain : InheritedNetworks()) {
        Require(work.committed_genesis_hash != CreateChainParams(chain)->GetConsensus().hashGenesisBlock,
                "Mainnet must not reuse an inherited or development genesis");
    }
    return MainnetConsensusTemplate(work, activation);
}

Consensus::Params MainnetConsensusTemplate(const MainnetWorkPolicy &work,
                                         const MainnetActivationPolicy &activation) {
    ValidateMainnetConsensusPolicy(work, activation);
    auto result = Consensus::Params();
    result.hashGenesisBlock = work.committed_genesis_hash;
    result.nSubsidyHalvingInterval = 420000;
    result.BIP16Height = activation.bip16;
    result.BIP34Height = activation.bip34;
    result.BIP34Hash = BlockHash();
    result.BIP65Height = activation.bip65;
    result.BIP66Height = activation.bip66;
    result.CSVHeight = activation.csv;
    result.uahfHeight = activation.uahf;
    result.daaHeight = activation.daa;
    result.magneticAnomalyHeight = activation.magnetic;
    result.gravitonHeight = activation.graviton;
    result.phononHeight = activation.phonon;
    result.axionActivationTime = int(activation.axion_time);
    result.upgrade9Height = activation.upgrade9;
    result.upgrade10Height = activation.upgrade10;
    result.upgrade11Height = activation.upgrade11;
    result.upgrade12Height = activation.upgrade12;
    result.upgrade2027ActivationTime = activation.upgrade2027_time;
    result.powLimit = work.pow_limit;
    result.fPowAllowMinDifficultyBlocks = false;
    result.fPowNoRetargeting = false;
    result.nPowTargetSpacing = 300;
    result.nPowTargetTimespan = 14 * 24 * 60 * 60;
    result.nASERTHalfLife = work.asert_half_life_seconds;
    result.nMinimumChainWork = uint256();
    result.defaultAssumeValid = BlockHash();
    result.asertAnchorParams = Consensus::Params::ASERTAnchor{1, work.first_reward_bits, work.genesis_time};
    result.nDefaultConsensusBlockSize = activation.block_size_floor;
    result.nDefaultGeneratedBlockSizePercent = activation.generated_block_percent;
    result.ablaConfig = abla::Config::MakeDefault(activation.block_size_floor, false);
    return result;
}

void ValidateMainnetNetwork(const MainnetNetworkPolicy &network) {
    Require(Nonzero(network.disk_magic) && Nonzero(network.wire_magic) &&
            network.disk_magic != network.wire_magic, "Mainnet disk/wire identities are incomplete or equal");
    Require(network.p2p_port >= 1024 && network.p2p_port <= 65535 &&
            network.rpc_port >= 1024 && network.rpc_port <= 65535 &&
            network.onion_port >= 1024 && network.onion_port <= 65535 &&
            network.p2p_port != network.rpc_port && network.onion_port != network.p2p_port &&
            network.onion_port != network.rpc_port, "Mainnet listener ports are invalid or equal");
    Require(network.cashaddr_prefix == "meglabit", "Mainnet requires the confirmed meglabit CashAddr prefix");
    std::set<std::vector<uint8_t>> encodings;
    for (size_t i = 0; i < network.base58_prefixes.size(); ++i) {
        const auto &prefix = network.base58_prefixes[i];
        Require(prefix.size() == (i < CChainParams::EXT_PUBLIC_KEY ? 1U : 4U),
                "Mainnet legacy encoding versions are incomplete");
        Require(encodings.insert(prefix).second, "Mainnet legacy encoding versions must be distinct");
    }
    Require(network.dns_seeds.size() <= 64, "Mainnet seed list exceeds the reviewed bound");
    std::set<std::string> names;
    for (const auto &name : network.dns_seeds) {
        Require(SeedName(name) && names.insert(name).second, "Mainnet seed names must be bounded canonical names");
    }
    Require(network.fixed_seeds.size() <= 64, "Mainnet fixed seed list exceeds the reviewed bound");
    std::set<std::string> endpoints;
    for (const auto &endpoint : network.fixed_seeds) {
        const SeedSpec6 seed(endpoint); // Numeric only; constructor refuses non-routable peers.
        Require(seed.ToStringIPPort() == endpoint && endpoints.insert(endpoint).second,
                "Mainnet fixed seeds must be unique canonical numeric endpoints");
    }
    for (const auto &chain : InheritedNetworks()) {
        const auto params = CreateChainParams(chain);
        const auto base = CreateInheritedBaseChainParams(chain);
        Require(network.disk_magic != params->DiskMagic() && network.disk_magic != params->NetMagic() &&
                network.wire_magic != params->DiskMagic() && network.wire_magic != params->NetMagic(),
                "Mainnet identity collides with an inherited or development network");
        for (const int port : {params->GetDefaultPort(), int(base->RPCPort()), int(base->OnionServiceTargetPort())}) {
            Require(network.p2p_port != port && network.rpc_port != port && network.onion_port != port,
                    "Mainnet port collides with an inherited or development default");
        }
        for (const auto &prefix : network.base58_prefixes) {
            for (size_t i = 0; i < network.base58_prefixes.size(); ++i) {
                Require(prefix != params->Base58Prefix(CChainParams::Base58Type(i)),
                        "Mainnet legacy encoding collides with an inherited or development network");
            }
        }
    }
}
} // namespace megb
