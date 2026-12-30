// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license, see the accompanying COPYING file.
#define BOOST_TEST_MODULE MeglaBit development tests
#include <boost/test/unit_test.hpp>

#include <array>
#include <cstdlib>
#include <config.h>
#include <crypto/sha256.h>
#include <streams.h>
#include <fstream>
#include <amount.h>
#include <base58.h>
#include <cashaddrenc.h>
#include <key.h>
#include <key_io.h>
#include <util/strencodings.h>
#include <chain.h>
#include <chainparams.h>
#include <chainparamsbase.h>
#include <consensus/consensus.h>
#include <consensus/activation.h>
#include <pow.h>
#include <script/script_flags.h>
#include <validation.h>
#include <util/system.h>
#include <test/data/meglabit_testnet_draft.json.h>
#include <univalue.h>

const std::function<std::string(const char *)> G_TRANSLATION_FUN = nullptr;

namespace {
struct IsolatedMainnetTestData {
    fs::path path;
    IsolatedMainnetTestData() {
        path = fs::temp_directory_path() / fs::unique_path("megb-native-%%%%-%%%%");
        fs::create_directory(path); gArgs.ForceSetArg("-datadir", path.string()); ClearDatadirCache();
    }
    ~IsolatedMainnetTestData() {
        SelectParams(CBaseChainParams::REGTEST);
        gArgs.ClearArg("-datadir"); ClearDatadirCache(); fs::remove_all(path);
    }
};
}
BOOST_GLOBAL_FIXTURE(IsolatedMainnetTestData);

BOOST_AUTO_TEST_SUITE(meglabit_tests)

namespace {
UniValue TestnetDraft() {
    const auto &bytes = json_tests::meglabit_testnet_draft;
    // Lock the exact private fixture independently of the JSON field checks.
    std::array<unsigned char, CSHA256::OUTPUT_SIZE> digest{};
    CSHA256().Write(bytes, sizeof(bytes)).Finalize(digest.data());
    BOOST_REQUIRE_EQUAL(HexStr(digest), "60fdf64cbc4108ae7303b1a4f52d0b6b860e2f071451026fffea5d1287bdf33e");
    UniValue draft;
    if (!draft.read(std::string(std::begin(bytes), std::end(bytes)))) {
        throw std::runtime_error("Invalid testnet draft fixture");
    }
    return draft;
}

// Only used with the address codecs. Never installed as the active chain.
class DraftEncoding final : public CChainParams {
public:
    explicit DraftEncoding(const UniValue &encoding) {
        cashaddrPrefix = encoding.at("cashaddr_prefix").get_str();
        const auto &versions = encoding.at("legacy_versions");
        base58Prefixes[PUBKEY_ADDRESS] = {uint8_t(versions.at("p2pkh").get_int())};
        base58Prefixes[SCRIPT_ADDRESS] = {uint8_t(versions.at("p2sh").get_int())};
        base58Prefixes[SECRET_KEY] = {uint8_t(versions.at("wif").get_int())};
        base58Prefixes[EXT_PUBLIC_KEY] = ParseHex(versions.at("xpub_hex").get_str());
        base58Prefixes[EXT_SECRET_KEY] = ParseHex(versions.at("xpriv_hex").get_str());
    }
};
} // namespace

BOOST_AUTO_TEST_CASE(private_testnet_identity) {
    const auto draft = TestnetDraft();
    const auto &network = draft.at("network").get_str();
    const auto &conn = draft.at("connections");
    const DraftEncoding encoding(draft.at("encoding"));
    BOOST_REQUIRE_EQUAL(draft.at("status").get_str(), "private-draft");
    BOOST_CHECK_THROW(CreateChainParams(network), std::runtime_error);
    BOOST_CHECK_THROW(CreateBaseChainParams(network), std::runtime_error);
    BOOST_CHECK_THROW(SelectBaseParams(network), std::runtime_error);
    for (const auto &name : {CBaseChainParams::MAIN, CBaseChainParams::TESTNET,
                            CBaseChainParams::TESTNET4, CBaseChainParams::SCALENET,
                            CBaseChainParams::CHIPNET, CBaseChainParams::REGTEST}) {
        const auto chain = CreateChainParams(name);
        const auto base = CreateBaseChainParams(name);
        BOOST_CHECK_NE(network, chain->NetworkIDString());
        BOOST_CHECK_NE(draft.at("data_directory").get_str(), base->DataDir());
        BOOST_CHECK_NE(encoding.CashAddrPrefix(), chain->CashAddrPrefix());
        for (const auto &magic : {chain->DiskMagic(), chain->NetMagic()}) {
            BOOST_CHECK_NE(draft.at("disk_magic_hex").get_str(), HexStr(magic));
            BOOST_CHECK_NE(conn.at("p2p_magic_hex").get_str(), HexStr(magic));
        }
        for (const auto key : {"p2p_tcp", "rpc_tcp", "onion_tcp"}) {
            const int port = conn.at(key).get_int();
            BOOST_CHECK_NE(port, chain->GetDefaultPort());
            BOOST_CHECK_NE(port, base->RPCPort());
            BOOST_CHECK_NE(port, base->OnionServiceTargetPort());
        }
        for (int i = 0; i < CChainParams::MAX_BASE58_TYPES; ++i) {
            for (int j = 0; j < CChainParams::MAX_BASE58_TYPES; ++j) {
                BOOST_CHECK(encoding.Base58Prefix(CChainParams::Base58Type(i)) !=
                            chain->Base58Prefix(CChainParams::Base58Type(j)));
            }
        }
    }
}

BOOST_AUTO_TEST_CASE(subsidy_boundaries_and_total) {
    const auto params = CreateChainParams(CBaseChainParams::REGTEST);
    const auto &rules = params->GetConsensus();
    BOOST_CHECK_EQUAL(rules.nSubsidyHalvingInterval, 420000);
    BOOST_CHECK(GetBlockSubsidy(0, rules) == Amount::zero());
    BOOST_CHECK(GetBlockSubsidy(-1, rules) == Amount::zero());
    int64_t expected = 2500000000;
    int64_t total = 0;
    for (int era = 0; era < 64; ++era) {
        const int first = era * 420000 + 1;
        const int last = (era + 1) * 420000;
        BOOST_CHECK_EQUAL(GetBlockSubsidy(first, rules) / SATOSHI, expected);
        BOOST_CHECK_EQUAL(GetBlockSubsidy(last, rules) / SATOSHI, expected);
        total += expected * 420000;
        expected /= 2; // Independent oracle: repeated integer division.
    }
    BOOST_CHECK_EQUAL(total, 2099999995380000LL);
    BOOST_CHECK(total * SATOSHI <= MAX_MONEY);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(13020001, rules) / SATOSHI, 1);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(13440001, rules) / SATOSHI, 0);
    BOOST_CHECK_EQUAL(GetBlockSubsidy(std::numeric_limits<int>::max(), rules) / SATOSHI, 0);
    BOOST_CHECK_EQUAL(COINBASE_MATURITY, 100);
}

BOOST_AUTO_TEST_CASE(regtest_genesis_and_work) {
    const auto params = CreateChainParams(CBaseChainParams::REGTEST);
    const auto &genesis = params->GenesisBlock();
    const auto &rules = params->GetConsensus();
    BOOST_CHECK_EQUAL(genesis.GetHash().GetHex(), "7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39");
    BOOST_CHECK(CheckProofOfWork(genesis.GetHash(), genesis.nBits, rules));
    BOOST_CHECK(genesis.vtx[0]->vout[0].nValue == Amount::zero());
    BOOST_CHECK(genesis.vtx[0]->vout[0].scriptPubKey.IsUnspendable());
    BOOST_CHECK_EQUAL(rules.nPowTargetSpacing, 300);
    BOOST_CHECK(rules.fPowNoRetargeting);
    CBlockIndex parent(genesis);
    parent.nHeight = 0;
    CBlockHeader next;
    next.nTime = genesis.nTime + 300;
    BOOST_CHECK_EQUAL(GetNextWorkRequired(&parent, &next, rules), 0x207fffffU);
    BOOST_CHECK_THROW(SelectParams(CBaseChainParams::MAIN), std::runtime_error);
    BOOST_CHECK_THROW(SelectBaseParams(CBaseChainParams::TESTNET), std::runtime_error);
}

BOOST_AUTO_TEST_CASE(cashaddr_namespaces) {
    CashAddrContent fixture;
    fixture.type = PUBKEY_TYPE;
    for (uint8_t i = 0; i < 20; ++i) fixture.hash.push_back(i);
    const std::string expected = "meglabit:qqqqzqsrqszsvpcgpy9qkrqdpc83qygjzvtzkus9rf";
    BOOST_CHECK_EQUAL(EncodeCashAddr("meglabit", fixture), expected);
    BOOST_CHECK(DecodeCashAddrContent(expected, "meglabit").hash == fixture.hash);
    BOOST_CHECK(DecodeCashAddrContent(expected, "meglabitreg").IsNull());
    BOOST_CHECK(DecodeCashAddrContent(expected.substr(0, expected.size() - 1) + "q", "meglabit").IsNull());
    BOOST_CHECK(DecodeCashAddrContent("Meglabit:" + expected.substr(9), "meglabit").IsNull());
    const auto params = CreateChainParams(CBaseChainParams::REGTEST);
    BOOST_CHECK_EQUAL(params->CashAddrPrefix(), "meglabitreg");
    const auto reg = EncodeCashAddr(params->CashAddrPrefix(), fixture);
    BOOST_CHECK(DecodeCashAddrContent(reg, "meglabitreg").hash == fixture.hash);
    BOOST_CHECK(DecodeCashAddrContent(reg, "bitcoincash").IsNull());
}

BOOST_AUTO_TEST_CASE(proposed_address_vectors) {
    const DraftEncoding draft(TestnetDraft().at("encoding"));
    // Python test_framework.cashaddr reference outputs, synthetic byte sequences only.
    const struct Vector { CashAddrType kind; size_t size; const char *address; } cases[] = {
        {PUBKEY_TYPE, 20, "meglabit:qqqqzqsrqszsvpcgpy9qkrqdpc83qygjzvtzkus9rf"},
        {SCRIPT_TYPE, 20, "meglabit:pqqqzqsrqszsvpcgpy9qkrqdpc83qygjzvu8tnhxc5"},
        {SCRIPT_TYPE, 32, "meglabit:pvqqzqsrqszsvpcgpy9qkrqdpc83qygjzv2p29shrqv35xcur50p7376nwe04"},
        {TOKEN_PUBKEY_TYPE, 20, "meglabit:zqqqzqsrqszsvpcgpy9qkrqdpc83qygjzvvg9z7ru6"},
        {TOKEN_SCRIPT_TYPE, 20, "meglabit:rqqqzqsrqszsvpcgpy9qkrqdpc83qygjzvmdcdeq88"},
        {TOKEN_SCRIPT_TYPE, 32, "meglabit:rvqqzqsrqszsvpcgpy9qkrqdpc83qygjzv2p29shrqv35xcur50p7rdxjhck7"},
    };
    const auto params = CreateChainParams(CBaseChainParams::REGTEST);
    for (const auto &item : cases) {
        CashAddrContent content{item.kind, {}};
        for (size_t i = 0; i < item.size; ++i) content.hash.push_back(uint8_t(i));
        const std::string addr = item.address;
        BOOST_CHECK_EQUAL(EncodeCashAddr("meglabit", content), addr);
        for (const auto &format : {addr, ToUpper(addr), addr.substr(9)}) {
            const auto decoded = DecodeCashAddrContent(format, "meglabit");
            BOOST_REQUIRE(decoded.hash == content.hash && decoded.type == item.kind);
            BOOST_CHECK(IsValidDestination(DecodeCashAddrDestination(decoded)));
        }
        BOOST_CHECK(DecodeCashAddrContent(addr, "meglabitreg").IsNull());
        BOOST_CHECK(DecodeCashAddrContent(addr.substr(9), "meglabitreg").IsNull());
        BOOST_CHECK(DecodeCashAddrContent("M" + addr.substr(1), "meglabit").IsNull());
        const auto dest = DecodeCashAddrDestination(content);
        const auto candidate = EncodeCashAddr(draft.CashAddrPrefix(), content);
        for (const auto &text : {candidate, ToUpper(candidate), candidate.substr(candidate.find(':') + 1)}) {
            bool tokens = false;
            BOOST_CHECK(DecodeDestination(text, draft, &tokens) == dest);
            BOOST_CHECK_EQUAL(tokens, content.IsTokenAwareType());
            BOOST_CHECK(!IsValidDestinationString(text, *params));
            BOOST_CHECK(DecodeCashAddrContent(text, "meglabit").IsNull());
        }
        BOOST_CHECK(!IsValidDestinationString(addr, draft));
        BOOST_CHECK(!IsValidDestinationString(EncodeCashAddr(params->CashAddrPrefix(), content), draft));
        const auto candidateLegacy = EncodeLegacyAddr(dest, draft);
        BOOST_CHECK(DecodeLegacyAddr(candidateLegacy, draft) == dest);
        BOOST_CHECK(!IsValidDestinationString(candidateLegacy, *params));
        const auto legacy = EncodeLegacyAddr(dest, *params);
        BOOST_CHECK(!IsValidDestinationString(legacy, draft));
        if (content.IsTokenAwareType()) {
            auto ordinary = content;
            ordinary.type = content.type == TOKEN_PUBKEY_TYPE ? PUBKEY_TYPE : SCRIPT_TYPE;
            BOOST_CHECK_EQUAL(EncodeLegacyAddr(DecodeCashAddrDestination(ordinary), *params), legacy);
            BOOST_CHECK_NE(EncodeCashAddr("meglabit", ordinary), addr);
        }
        BOOST_CHECK(DecodeLegacyAddr(legacy, *params) == dest);
        const auto bch = CreateChainParams(CBaseChainParams::MAIN);
        BOOST_CHECK(!IsValidDestination(DecodeLegacyAddr(legacy, *bch)));
        BOOST_CHECK(!IsValidDestination(DecodeLegacyAddr(EncodeLegacyAddr(dest, *bch), *params)));
    }
    for (const auto kind : {PUBKEY_TYPE, TOKEN_PUBKEY_TYPE}) {
        BOOST_CHECK(!IsValidDestination(DecodeCashAddrDestination({kind, std::vector<uint8_t>(32)})));
    }
    BOOST_CHECK(!IsValidDestination(DecodeCashAddrDestination({SCRIPT_TYPE, std::vector<uint8_t>(24)})));
    BOOST_CHECK(params->Base58Prefix(CChainParams::SECRET_KEY) == std::vector<uint8_t>{193});
    BOOST_CHECK(params->Base58Prefix(CChainParams::EXT_PUBLIC_KEY) == ParseHex("043687cf"));
    BOOST_CHECK(params->Base58Prefix(CChainParams::EXT_SECRET_KEY) == ParseHex("04368394"));
}

BOOST_AUTO_TEST_CASE(development_wallet_versions) {
    const DraftEncoding draft(TestnetDraft().at("encoding"));
    SelectParams(CBaseChainParams::REGTEST);
    struct SigningContext {
        SigningContext() { ECC_Start(); }
        ~SigningContext() { ECC_Stop(); }
    } context;
    const ECCVerifyHandle verification;
    // Public BIP32 test vector 1 seed. No wallet material is read or exported.
    const auto seed = ParseHex("000102030405060708090a0b0c0d0e0f");
    CExtKey master;
    master.SetSeed(seed.data(), seed.size());
    CExtKey account;
    BOOST_REQUIRE(master.Derive(account, 0x80000000U));
    const auto main = CreateChainParams(CBaseChainParams::MAIN);
    const auto test = CreateChainParams(CBaseChainParams::TESTNET);
    const std::array<const CChainParams *, 3> foreign{{main.get(), test.get(), &draft}};
    for (const auto &node : {master, account}) {
        const auto publicNode = node.Neuter();
        const auto secret = EncodeExtKey(node);
        const auto view = EncodeExtPubKey(publicNode);
        BOOST_CHECK(DecodeExtKey(secret) == node);
        BOOST_CHECK(DecodeExtPubKey(view) == publicNode);
        BOOST_CHECK(!DecodeExtKey(view).key.IsValid());
        BOOST_CHECK(!DecodeExtPubKey(secret).pubkey.IsValid());
        CExtKey child;
        CExtPubKey publicChild;
        BOOST_REQUIRE(DecodeExtKey(secret).Derive(child, 7));
        BOOST_REQUIRE(DecodeExtPubKey(view).Derive(publicChild, 7));
        BOOST_CHECK(child.Neuter() == publicChild);

        std::vector<uint8_t> priv, pub;
        BOOST_REQUIRE(DecodeBase58Check(secret, priv, 78));
        BOOST_REQUIRE(DecodeBase58Check(view, pub, 78));
        BOOST_REQUIRE_EQUAL(priv.size(), 78);
        BOOST_REQUIRE_EQUAL(pub.size(), 78);
        BOOST_CHECK(std::vector<uint8_t>(priv.begin(), priv.begin() + 4) == ParseHex("04368394"));
        BOOST_CHECK(std::vector<uint8_t>(pub.begin(), pub.begin() + 4) == ParseHex("043687cf"));
        // Use valid foreign checksums so the network version is the only difference.
        for (const auto *other : foreign) {
            const auto &sk = other->Base58Prefix(CChainParams::EXT_SECRET_KEY);
            const auto &pk = other->Base58Prefix(CChainParams::EXT_PUBLIC_KEY);
            BOOST_REQUIRE_EQUAL(sk.size(), 4);
            BOOST_REQUIRE_EQUAL(pk.size(), 4);
            std::copy(sk.begin(), sk.end(), priv.begin());
            std::copy(pk.begin(), pk.end(), pub.begin());
            BOOST_CHECK(!DecodeExtKey(EncodeBase58Check(priv)).key.IsValid());
            BOOST_CHECK(!DecodeExtPubKey(EncodeBase58Check(pub)).pubkey.IsValid());
        }
        for (bool compressed : {false, true}) {
            CKey key;
            key.Set(node.key.begin(), node.key.end(), compressed);
            const auto local = EncodeSecret(key);
            BOOST_CHECK(DecodeSecret(local) == key);
            std::vector<uint8_t> payload;
            BOOST_REQUIRE(DecodeBase58Check(local, payload, 34));
            BOOST_REQUIRE_EQUAL(payload.size(), compressed ? 34 : 33);
            BOOST_CHECK_EQUAL(payload.front(), 193);
            for (const auto *other : foreign) {
                payload.front() = other->Base58Prefix(CChainParams::SECRET_KEY).at(0);
                BOOST_CHECK(!DecodeSecret(EncodeBase58Check(payload)).IsValid());
            }
        }
    }
}

BOOST_AUTO_TEST_CASE(development_activation_rules) {
    const auto params = CreateChainParams(CBaseChainParams::REGTEST);
    const auto &rules = params->GetConsensus();
    CBlockIndex genesis(params->GenesisBlock());
    genesis.nHeight = 0;
    BOOST_CHECK_EQUAL(rules.BIP16Height, 0);
    BOOST_CHECK_EQUAL(rules.BIP34Height, 1);
    BOOST_CHECK_EQUAL(rules.BIP65Height, 0);
    BOOST_CHECK_EQUAL(rules.BIP66Height, 0);
    BOOST_CHECK_EQUAL(rules.CSVHeight, 1);
    constexpr uint32_t expected = SCRIPT_VERIFY_P2SH | SCRIPT_VERIFY_DERSIG |
        SCRIPT_VERIFY_CHECKLOCKTIMEVERIFY | SCRIPT_VERIFY_CHECKSEQUENCEVERIFY |
        SCRIPT_VERIFY_STRICTENC | SCRIPT_ENABLE_SIGHASH_FORKID |
        SCRIPT_VERIFY_LOW_S | SCRIPT_VERIFY_NULLFAIL | SCRIPT_VERIFY_SIGPUSHONLY |
        SCRIPT_VERIFY_CLEANSTACK | SCRIPT_ENABLE_SCHNORR_MULTISIG |
        SCRIPT_VERIFY_MINIMALDATA | SCRIPT_ENFORCE_SIGCHECKS | SCRIPT_ENABLE_TOKENS |
        SCRIPT_ENABLE_P2SH_32 | SCRIPT_ENABLE_MAY2025 | SCRIPT_ENABLE_MAY2026;
    uint32_t flags = 0;
    GetMemPoolScriptFlags(rules, &genesis, &flags);
    BOOST_CHECK_EQUAL(flags, expected);
    CBlockIndex first;
    first.pprev = &genesis;
    first.nHeight = 1;
    first.nTime = genesis.nTime + 300;
    GetMemPoolScriptFlags(rules, &first, &flags);
    BOOST_CHECK_EQUAL(flags, expected);
    BOOST_CHECK(IsUAHFenabled(rules, &genesis));
    BOOST_CHECK(IsDAAEnabled(rules, &genesis));
    BOOST_CHECK(IsMagneticAnomalyEnabled(rules, &genesis));
    BOOST_CHECK(IsGravitonEnabled(rules, &genesis));
    BOOST_CHECK(IsPhononEnabled(rules, &genesis));
    BOOST_CHECK(IsAxionEnabled(rules, &genesis));
    BOOST_CHECK(IsUpgrade9Enabled(rules, &genesis));
    BOOST_CHECK(IsUpgrade10Enabled(rules, &genesis));
    BOOST_CHECK(IsUpgrade11Enabled(rules, &genesis));
    BOOST_CHECK(IsUpgrade12Enabled(rules, &genesis));
    BOOST_CHECK(!IsUpgrade2027Enabled(rules, &genesis));
    genesis.nTime = std::numeric_limits<uint32_t>::max();
    BOOST_CHECK(!IsUpgrade2027Enabled(rules, &genesis));
}

BOOST_AUTO_TEST_CASE(activation_height_boundaries) {
    const auto profile = CreateChainParams(CBaseChainParams::REGTEST);
    const auto &base = profile->GetConsensus();
    using Rules = Consensus::Params;
    using Check = bool (*)(const Rules &, const CBlockIndex *);
    struct Boundary {
        int Rules::*field;
        Check enabled;
        uint32_t mask;
    };
    // The BCH-era helpers compare the parent height. Test the exact transition
    // with copies so the development profile and runtime defaults stay untouched.
    const Boundary cases[] = {
        {&Rules::uahfHeight, IsUAHFenabled, SCRIPT_VERIFY_STRICTENC | SCRIPT_ENABLE_SIGHASH_FORKID},
        {&Rules::daaHeight, IsDAAEnabled, SCRIPT_VERIFY_LOW_S | SCRIPT_VERIFY_NULLFAIL},
        {&Rules::magneticAnomalyHeight, IsMagneticAnomalyEnabled,
         SCRIPT_VERIFY_SIGPUSHONLY | SCRIPT_VERIFY_CLEANSTACK},
        {&Rules::gravitonHeight, IsGravitonEnabled, SCRIPT_ENABLE_SCHNORR_MULTISIG | SCRIPT_VERIFY_MINIMALDATA},
        {&Rules::phononHeight, IsPhononEnabled, SCRIPT_ENFORCE_SIGCHECKS},
        {&Rules::upgrade9Height, IsUpgrade9Enabled, SCRIPT_ENABLE_TOKENS | SCRIPT_ENABLE_P2SH_32},
        {&Rules::upgrade10Height, IsUpgrade10Enabled, 0}, // ABLA has no script flag.
        {&Rules::upgrade11Height, IsUpgrade11Enabled, SCRIPT_ENABLE_MAY2025},
        {&Rules::upgrade12Height, IsUpgrade12Enabled, SCRIPT_ENABLE_MAY2026},
    };
    CBlockIndex parent(profile->GenesisBlock());
    const auto flags = [&](const Rules &rules) {
        uint32_t value = 0;
        GetMemPoolScriptFlags(rules, &parent, &value);
        return value;
    };
    for (const auto &test : cases) {
        auto rules = base;
        BOOST_REQUIRE_EQUAL(rules.*test.field, 0);
        BOOST_CHECK(!test.enabled(rules, nullptr));
        rules.*test.field = 20;
        for (int h : {19, 20, 21, 19}) {
            parent.nHeight = h;
            BOOST_CHECK_EQUAL(test.enabled(rules, &parent), h >= 20);
            BOOST_CHECK_EQUAL(flags(rules), h >= 20 ? flags(base) : (flags(base) & ~test.mask));
        }
    }
    // These script checks instead compare the candidate height.
    const struct {
        int Rules::*field;
        uint32_t mask;
    } next[] = {
        {&Rules::BIP16Height, SCRIPT_VERIFY_P2SH},
        {&Rules::BIP65Height, SCRIPT_VERIFY_CHECKLOCKTIMEVERIFY},
        {&Rules::BIP66Height, SCRIPT_VERIFY_DERSIG},
        {&Rules::CSVHeight, SCRIPT_VERIFY_CHECKSEQUENCEVERIFY},
    };
    for (const auto &test : next) {
        auto rules = base;
        rules.*test.field = 20;
        for (int h : {18, 19, 20, 18}) {
            parent.nHeight = h;
            BOOST_CHECK_EQUAL(flags(rules), h + 1 >= 20 ? flags(base) : (flags(base) & ~test.mask));
        }
    }
}

BOOST_AUTO_TEST_CASE(activation_median_time_and_anchor) {
    const auto profile = CreateChainParams(CBaseChainParams::REGTEST);
    auto rules = profile->GetConsensus();
    BOOST_REQUIRE(!rules.asertAnchorParams);
    BOOST_REQUIRE_EQUAL(rules.axionActivationTime, 0);
    BOOST_REQUIRE_EQUAL(rules.upgrade2027ActivationTime, int64_t{1} << 32);
    BOOST_CHECK(!IsAxionEnabled(rules, nullptr));
    BOOST_CHECK(!IsUpgrade2027Enabled(rules, nullptr));
    rules.axionActivationTime = 1000;
    rules.upgrade2027ActivationTime = 1000;
    for (int midpoint : {999, 1000, 1001, 999}) {
        // Median time is cached per index. Each branch needs its own history.
        CBlockIndex history[11];
        for (int i = 0; i < 11; ++i) {
            auto &block = history[i];
            block.nHeight = i;
            block.pprev = i ? &history[i - 1] : nullptr;
            block.nTime = midpoint + i - 5;
        }
        // Even when the latest timestamp has crossed the boundary the median governs.
        BOOST_CHECK_GT(history[10].nTime, 1000U);
        BOOST_REQUIRE_EQUAL(history[10].GetMedianTimePast(), midpoint);
        BOOST_CHECK_EQUAL(IsAxionEnabled(rules, &history[10]), midpoint >= 1000);
        BOOST_CHECK_EQUAL(IsUpgrade2027Enabled(rules, &history[10]), midpoint >= 1000);
        auto anchored = rules;
        anchored.asertAnchorParams = Consensus::Params::ASERTAnchor{9, 0x207fffff, 995};
        for (int h : {8, 9, 10, 8}) {
            BOOST_CHECK_EQUAL(IsAxionEnabled(anchored, &history[h]), h >= 9);
            BOOST_CHECK_EQUAL(IsUpgrade2027Enabled(anchored, &history[h]),
                              history[h].GetMedianTimePast() >= 1000);
        }
    }
}

BOOST_AUTO_TEST_CASE(development_block_size_limits) {
    struct LimitConfig final : DummyConfig {
        LimitConfig() : DummyConfig(CBaseChainParams::REGTEST) {}
        uint64_t GetDefaultConsensusBlockSize() const override { return floor; }
        uint64_t floor = 32000000;
    } config;
    const auto &params = config.GetChainParams();
    const auto &rules = params.GetConsensus();
    const auto &cfg = rules.ablaConfig;
    BOOST_REQUIRE(cfg.IsValid() && !cfg.IsFixedSize());
    BOOST_CHECK_EQUAL(rules.nDefaultConsensusBlockSize, config.floor);
    BOOST_CHECK_EQUAL(rules.GetDefaultGeneratedBlockSizeBytes(), 16000000U);
    BOOST_CHECK_EQUAL(cfg.epsilon0, 16000000U);
    BOOST_CHECK_EQUAL(cfg.beta0, 16000000U);
    BOOST_CHECK_EQUAL(cfg.gammaReciprocal, 37938U);
    BOOST_CHECK_EQUAL(cfg.thetaReciprocal, 37938U);
    BOOST_CHECK_EQUAL(cfg.delta, 10U);
    BOOST_CHECK_EQUAL(cfg.zeta_xB7, 192U);
    CBlockIndex parent(params.GenesisBlock());
    parent.SetAblaStateOpt(abla::State(cfg, 200));
    BOOST_REQUIRE(IsUpgrade10Enabled(rules, &parent));
    BOOST_CHECK_EQUAL(GetNextBlockSizeLimit(config, &parent), config.floor);
    // Golden values independently evaluated with test_framework.abla.
    abla::State current(cfg, config.floor);
    BOOST_CHECK_EQUAL(current.GetNextBlockSizeLimit(cfg), 32001889U);
    const auto after32 = current.CalcLookaheadBlockSizeLimit(cfg, 32);
    for (int i = 1; i <= 32; ++i) {
        parent.nHeight = i;
        parent.SetAblaStateOpt(current);
        const auto limit = GetNextBlockSizeLimit(config, &parent);
        current = current.NextBlockState(cfg, i == 32 ? 500 : limit);
        BOOST_CHECK(current.IsValid(cfg));
        BOOST_CHECK_EQUAL(current.GetBlockSizeLimit(), limit);
        CDataStream stream(SER_DISK, 0);
        stream << current;
        abla::State reopened;
        stream >> reopened;
        BOOST_REQUIRE(stream.empty() && reopened == current);
    }
    BOOST_CHECK_EQUAL(after32, 32060419U);
    BOOST_CHECK_EQUAL(current.GetControlBlockSize(), 16006720U);
    BOOST_CHECK_EQUAL(current.GetElasticBufferSize(), 16053699U);
    BOOST_CHECK_EQUAL(current.GetBlockSizeLimit(), after32);
    BOOST_CHECK_EQUAL(current.GetNextBlockSizeLimit(cfg), 32059575U);
    const auto saved = current;
    for (int i = 0; i < 256; ++i) current = current.NextBlockState(cfg, 500);
    BOOST_CHECK_EQUAL(current.GetBlockSizeLimit(), config.floor);
    parent.SetAblaStateOpt(saved);
    BOOST_CHECK_EQUAL(GetNextBlockSizeLimit(config, &parent), 32059575U);
    config.floor = 33000000;
    BOOST_CHECK_EQUAL(GetNextBlockSizeLimit(config, &parent), config.floor);
    const auto large = abla::State::FromTuple({500, 1000000000, 1000000001});
    BOOST_REQUIRE(large.IsValid(cfg));
    BOOST_CHECK_EQUAL(large.GetBlockSizeLimit(), 2000000000U);
    BOOST_CHECK_EQUAL(large.GetBlockSizeLimit(true), 2000000001U);
}

BOOST_AUTO_TEST_CASE(first_reward_anchor) {
    const auto profile = CreateChainParams(CBaseChainParams::REGTEST);
    auto rules = profile->GetConsensus();
    CBlockIndex genesis(profile->GenesisBlock());
    constexpr uint32_t first = 0x1a0266e4;
    rules.powLimit = ArithToUint256(arith_uint256().SetCompact(0x1d00ffff));
    rules.fPowAllowMinDifficultyBlocks = rules.fPowNoRetargeting = false;
    rules.nASERTHalfLife = 14400;
    rules.asertAnchorParams = Consensus::Params::ASERTAnchor{1, first, genesis.GetBlockTime()};
    CBlockHeader candidate;
    candidate.nTime = genesis.nTime + 50000;
    BOOST_REQUIRE_EQUAL(GetNextWorkRequired(&genesis, &candidate, rules), first);
    CBlockIndex regular, delayed;
    for (auto *tip : {&regular, &delayed}) {
        tip->pprev = &genesis;
        tip->nHeight = 1;
        tip->nBits = first;
        tip->nTime = genesis.nTime + 300;
    }
    delayed.nTime += 14400;
    BOOST_CHECK_EQUAL(GetNextWorkRequired(&regular, &candidate, rules), first);
    BOOST_CHECK_EQUAL(GetNextWorkRequired(&delayed, &candidate, rules), 0x1a04cdc8U);
    ResetASERTAnchorBlockCache();
    BOOST_CHECK_EQUAL(GetNextWorkRequired(&regular, &candidate, rules), first);
    regular.nHeight = 100;
    regular.nTime = genesis.nTime + 30000 - 14400;
    BOOST_CHECK_EQUAL(GetNextWorkRequired(&regular, &candidate, rules), 0x1a013372U);
    BOOST_CHECK(!CheckProofOfWork(BlockHash(), 0x207fffff, rules));
    BOOST_CHECK(!CheckProofOfWork(BlockHash(), 0x1a8266e4, rules));
    BOOST_CHECK(!CheckProofOfWork(BlockHash(), 0, rules));
}

// Optional large differential suite generated by contrib/meglabit/asert.py.
BOOST_AUTO_TEST_CASE(asert_vectors) {
    const char *file = std::getenv("MEGB_ASERT_VECTORS");
    if (!file) {
        BOOST_TEST_MESSAGE("External vectors omitted");
        return;
    }
    std::ifstream input(file);
    size_t count, upstream = 0;
    BOOST_REQUIRE(input >> count);
    const auto limit = arith_uint256().SetCompact(0x1d00ffff);
    for (size_t i = 0; i < count; ++i) {
        uint32_t bits, expected;
        int64_t spacing, elapsed, height, half;
        BOOST_REQUIRE(input >> bits >> spacing >> elapsed >> height >> half >> expected);
        upstream += spacing == 600;
        const auto target = CalculateASERT(arith_uint256().SetCompact(bits),
                                           spacing, elapsed, height, limit, half);
        BOOST_REQUIRE_MESSAGE(target.GetCompact() == expected, "vector " << i);
    }
    BOOST_CHECK_EQUAL(upstream, 14000U);
    BOOST_CHECK_GT(count, upstream);
    BOOST_TEST_MESSAGE("Checked " << count << " ASERT targets");
}

BOOST_AUTO_TEST_SUITE_END()
