// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#include <boost/test/unit_test.hpp>
#include <meglabit_mainnet_profile.h>
#include <chainparamsbase.h>
#include <consensus/consensus.h>
#include <consensus/abla.h>
#include <limits>
#include <stdexcept>

namespace {
// These are synthetic parameter fixtures, not approved genesis or launch inputs.
megb::MainnetWorkPolicy Work() {
    megb::MainnetWorkPolicy w;
    w.pow_limit = uint256S("00000000ffffffffffffffffffffffffffffffffffffffffffffffffffffffff");
    w.first_reward_bits = 0x1d00ffff;
    w.asert_half_life_seconds = 7200;
    w.committed_genesis_hash = BlockHash::fromHex("0000000000000000000000000000000000000000000000000000000000000123");
    w.genesis_time = 1700000000;
    return w;
}
megb::MainnetActivationPolicy Activation() {
    megb::MainnetActivationPolicy a;
    a.bip16 = a.bip65 = a.bip66 = 0;
    a.bip34 = a.csv = 1;
    a.uahf = a.daa = a.magnetic = a.graviton = a.phonon = 0;
    a.upgrade9 = a.upgrade10 = a.upgrade11 = a.upgrade12 = 0;
    a.axion_time = 0;
    a.upgrade2027_time = int64_t{1} << 32;
    a.block_size_floor = DEFAULT_CONSENSUS_BLOCK_SIZE;
    a.generated_block_percent = 50;
    return a;
}
megb::MainnetNetworkPolicy CandidateNetwork() {
    megb::MainnetNetworkPolicy n;
    n.disk_magic = {{0x9a, 0xc3, 0x51, 0xe7}};
    n.wire_magic = {{0x91, 0xc3, 0x52, 0xe7}};
    n.p2p_port = 30011; n.rpc_port = 30012; n.onion_port = 30013;
    n.cashaddr_prefix = "meglabit";
    n.base58_prefixes = {{{50}, {63}, {178}, {0x04, 0x70, 0xaa, 0x01}, {0x04, 0x70, 0xaa, 0x02}}};
    n.dns_seeds = {"seed-one.example.invalid", "seed-two.example.invalid"};
    return n;
}
std::array<std::string, 6> Chains() {
    return {CBaseChainParams::MAIN, CBaseChainParams::TESTNET, CBaseChainParams::TESTNET4,
            CBaseChainParams::SCALENET, CBaseChainParams::CHIPNET, CBaseChainParams::REGTEST};
}
}

BOOST_AUTO_TEST_SUITE(meglabit_mainnet_profile)
BOOST_AUTO_TEST_CASE(independent_consensus_candidate_preserves_confirmed_rules) {
    const auto work = Work(); const auto a = Activation();
    const auto p = megb::BuildMainnetConsensus(work, a);
    BOOST_CHECK(p.hashGenesisBlock == work.committed_genesis_hash);
    BOOST_CHECK_EQUAL(p.nPowTargetSpacing, 300);
    BOOST_CHECK_EQUAL(p.nSubsidyHalvingInterval, 420000);
    BOOST_CHECK(!p.fPowAllowMinDifficultyBlocks);
    BOOST_CHECK(!p.fPowNoRetargeting);
    BOOST_CHECK_EQUAL(p.nASERTHalfLife, 7200);
    BOOST_CHECK(p.powLimit == work.pow_limit);
    BOOST_REQUIRE(p.asertAnchorParams);
    BOOST_CHECK_EQUAL(p.asertAnchorParams->nHeight, 1);
    BOOST_CHECK_EQUAL(p.asertAnchorParams->nBits, work.first_reward_bits);
    BOOST_CHECK_EQUAL(p.asertAnchorParams->nPrevBlockTime, work.genesis_time);
    BOOST_CHECK_EQUAL(p.BIP34Height, a.bip34);
    BOOST_CHECK_EQUAL(p.CSVHeight, a.csv);
    BOOST_CHECK_EQUAL(p.upgrade12Height, a.upgrade12);
    BOOST_CHECK_EQUAL(p.upgrade2027ActivationTime, a.upgrade2027_time);
    BOOST_CHECK(p.defaultAssumeValid.IsNull());
    BOOST_CHECK(p.nMinimumChainWork.IsNull());
    BOOST_CHECK(!p.ablaConfig.IsFixedSize());
    BOOST_CHECK_EQUAL(abla::State(p.ablaConfig, 0).GetBlockSizeLimit(), DEFAULT_CONSENSUS_BLOCK_SIZE);
    BOOST_CHECK_EQUAL(p.GetDefaultGeneratedBlockSizeBytes(), DEFAULT_CONSENSUS_BLOCK_SIZE / 2);
}
BOOST_AUTO_TEST_CASE(work_input_failures_refused_before_asert) {
    const auto a = Activation();
    BOOST_CHECK_THROW(megb::BuildMainnetConsensus({}, a), std::invalid_argument);
    for (const uint32_t bits : {0U, 0x1d80ffffU, 0x23000001U, 0x1e00ffffU, 0x1e0000ffU}) {
        auto w = Work(); w.first_reward_bits = bits;
        BOOST_CHECK_THROW(megb::BuildMainnetConsensus(w, a), std::invalid_argument);
    }
    for (const int64_t half : {int64_t{0}, int64_t{-1}}) {
        auto w = Work(); w.asert_half_life_seconds = half;
        BOOST_CHECK_THROW(megb::BuildMainnetConsensus(w, a), std::invalid_argument);
    }
    auto w = Work(); w.pow_limit = uint256S("7fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff");
    BOOST_CHECK_THROW(megb::BuildMainnetConsensus(w, a), std::invalid_argument);
    w = Work(); w.committed_genesis_hash = BlockHash();
    BOOST_CHECK_THROW(megb::BuildMainnetConsensus(w, a), std::invalid_argument);
    for (const auto &chain : Chains()) {
        w = Work(); w.committed_genesis_hash = CreateChainParams(chain)->GetConsensus().hashGenesisBlock;
        BOOST_CHECK_THROW(megb::BuildMainnetConsensus(w, a), std::invalid_argument);
    }
    for (const int64_t stamp : {int64_t{0}, int64_t{-1}, int64_t{1} << 32}) {
        w = Work(); w.genesis_time = stamp;
        BOOST_CHECK_THROW(megb::BuildMainnetConsensus(w, a), std::invalid_argument);
    }
}
BOOST_AUTO_TEST_CASE(explicit_activation_policy_required) {
    BOOST_CHECK_THROW(megb::BuildMainnetConsensus(Work(), {}), std::invalid_argument);
    std::array<int megb::MainnetActivationPolicy::*, 14> fields{
        &megb::MainnetActivationPolicy::bip16, &megb::MainnetActivationPolicy::bip34,
        &megb::MainnetActivationPolicy::bip65, &megb::MainnetActivationPolicy::bip66,
        &megb::MainnetActivationPolicy::csv, &megb::MainnetActivationPolicy::uahf,
        &megb::MainnetActivationPolicy::daa, &megb::MainnetActivationPolicy::magnetic,
        &megb::MainnetActivationPolicy::graviton, &megb::MainnetActivationPolicy::phonon,
        &megb::MainnetActivationPolicy::upgrade9, &megb::MainnetActivationPolicy::upgrade10,
        &megb::MainnetActivationPolicy::upgrade11, &megb::MainnetActivationPolicy::upgrade12};
    for (const auto field : fields) {
        auto a = Activation(); a.*field = -1;
        BOOST_CHECK_THROW(megb::BuildMainnetConsensus(Work(), a), std::invalid_argument);
    }
    auto a = Activation(); a.axion_time = int64_t{1} << 32;
    BOOST_CHECK_THROW(megb::BuildMainnetConsensus(Work(), a), std::invalid_argument);
    a = Activation(); a.upgrade2027_time = -1;
    BOOST_CHECK_THROW(megb::BuildMainnetConsensus(Work(), a), std::invalid_argument);
    for (const double percent : {0.0, -1.0, 101.0, std::numeric_limits<double>::infinity(), std::numeric_limits<double>::quiet_NaN()}) {
        a = Activation(); a.generated_block_percent = percent;
        BOOST_CHECK_THROW(megb::BuildMainnetConsensus(Work(), a), std::invalid_argument);
    }
    a = Activation(); a.block_size_floor = MAX_CONSENSUS_BLOCK_SIZE + 1;
    BOOST_CHECK_THROW(megb::BuildMainnetConsensus(Work(), a), std::invalid_argument);
}
BOOST_AUTO_TEST_CASE(network_inputs_and_known_collision_checks) {
    BOOST_CHECK_NO_THROW(megb::ValidateMainnetNetwork(CandidateNetwork()));
    BOOST_CHECK_THROW(megb::ValidateMainnetNetwork({}), std::invalid_argument);
    for (const auto &chain : Chains()) {
        const auto p = CreateChainParams(chain);
        auto n = CandidateNetwork(); n.wire_magic = p->NetMagic();
        BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
        n = CandidateNetwork(); n.disk_magic = p->DiskMagic();
        BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
        n = CandidateNetwork(); n.p2p_port = p->GetDefaultPort();
        BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
        n = CandidateNetwork(); n.rpc_port = CreateInheritedBaseChainParams(chain)->RPCPort();
        BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
        // Different address/key roles must not reuse another network's bytes either.
        for (size_t own = 0; own < n.base58_prefixes.size(); ++own) {
            for (size_t other = 0; other < n.base58_prefixes.size(); ++other) {
                const auto &inherited = p->Base58Prefix(CChainParams::Base58Type(other));
                if (inherited.size() != CandidateNetwork().base58_prefixes[own].size()) continue;
                n = CandidateNetwork(); n.base58_prefixes[own] = inherited;
                BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
            }
        }
    }
    for (const int port : {-1, 0, 1023, 65536}) {
        auto n = CandidateNetwork(); n.p2p_port = port;
        BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
    }
    auto n = CandidateNetwork(); n.rpc_port = n.p2p_port;
    BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
    n = CandidateNetwork(); n.disk_magic = n.wire_magic;
    BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
    n = CandidateNetwork(); n.cashaddr_prefix = "meglabitreg";
    BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
    n = CandidateNetwork(); n.base58_prefixes[0].clear();
    BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
    n = CandidateNetwork(); n.base58_prefixes[1] = n.base58_prefixes[0];
    BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
}
BOOST_AUTO_TEST_CASE(seed_input_is_not_a_resolution_or_authorization_action) {
    const std::vector<std::string> bad_names{"", "https://example.invalid", "example..invalid", "-bad.example", "bad-.example", "UPPER.example", "name:123", "name\nvalue", "name.example.", std::string(64, 'a') + ".invalid"};
    for (const auto &name : bad_names) {
        auto n = CandidateNetwork(); n.dns_seeds = {name};
        BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
    }
    auto n = CandidateNetwork(); n.dns_seeds.push_back(n.dns_seeds.front());
    BOOST_CHECK_THROW(megb::ValidateMainnetNetwork(n), std::invalid_argument);
    n = CandidateNetwork(); n.dns_seeds.clear();
    BOOST_CHECK_NO_THROW(megb::ValidateMainnetNetwork(n)); // explicit manual peer discovery is separate
}
BOOST_AUTO_TEST_CASE(candidate_construction_cannot_select_a_network) {
    SelectParams(CBaseChainParams::REGTEST);
    const auto before = Params().GenesisBlock().GetHash();
    BOOST_CHECK_NO_THROW(megb::BuildMainnetConsensus(Work(), Activation()));
    BOOST_CHECK_NO_THROW(megb::ValidateMainnetNetwork(CandidateNetwork()));
    BOOST_CHECK(Params().GenesisBlock().GetHash() == before);
    BOOST_CHECK_EQUAL(Params().NetworkIDString(), CBaseChainParams::REGTEST);
    BOOST_CHECK_EQUAL(BaseParams().RPCPort(), 29443);
    BOOST_CHECK_NO_THROW(SelectBaseParams(CBaseChainParams::MAIN));
    BOOST_CHECK_EQUAL(BaseParams().RPCPort(), 19332);
    SelectParams(CBaseChainParams::REGTEST);
}
BOOST_AUTO_TEST_SUITE_END()
