// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#include <meglabit_mainnet_launch.h>
#include <arith_uint256.h>
#include <consensus/merkle.h>
#include <crypto/common.h>
#include <crypto/sha256.h>
#include <streams.h>
#include <util/strencodings.h>
#include <util/system.h>
#ifdef MEGB_HAVE_BLST
#include <blst.h>
#endif
#include <algorithm>
#include <cstring>
#include <limits>
#include <stdexcept>
#ifndef WIN32
#include <cerrno>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace {
void Require(bool ok, const char *reason) {
    if (!ok) throw std::invalid_argument(reason);
}
constexpr uint64_t QUICKNET_START = 1692803367;
constexpr uint64_t MAX_GENESIS_TRIALS = 16 * 1024 * 1024;
const char QUICKNET_KEY[] =
    "83cf0f2896adee7eb8b5f01fcad3912212c437e0073e911fb90022d3e760183c"
    "8c4b450b6a0a6c3ac6a5776a2d1064510d1fec758c921cc22b0e17e63aaf4bc"
    "b5ed66304de9cf809bd274ca73bab4af5a6e9c76a4bc09e76eae8991ef5ece45a";
const char QUICKNET_CHAIN[] = "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971";
const char QUICKNET_SCHEME[] = "bls-unchained-g1-rfc9380";

void Validate(const megb::MainnetLaunchProfile &p) {
    megb::ValidateMainnetNetwork(p.network);
    megb::ValidateMainnetConsensusPolicy(p.work, p.activation);
    const auto &g = p.genesis;
    Require(p.work.committed_genesis_hash.IsNull(), "A future-round profile cannot preload a genesis hash");
    Require(g.beacon_round > 0 && g.beacon_round <= (uint64_t(std::numeric_limits<uint32_t>::max()) - QUICKNET_START) / 3 + 1,
            "Mainnet beacon round is outside the header-time range");
    const uint64_t scheduled = QUICKNET_START + 3 * (g.beacon_round - 1);
    Require(g.header_time >= scheduled && p.work.genesis_time == g.header_time,
            "Mainnet header time conflicts with its beacon/work commitment");
    Require(g.counters > 0 && g.nonces_per_counter > 0 &&
            uint64_t(g.counters) * g.nonces_per_counter <= MAX_GENESIS_TRIALS,
            "Mainnet canonical genesis reconstruction exceeds its fixed work budget");
    Require(!g.message.empty() && g.message.size() <= 50 &&
            std::all_of(g.message.begin(), g.message.end(), [](unsigned char c) { return c >= 32 && c <= 126; }),
            "Mainnet genesis message must be bounded printable ASCII");
    bool negative = false, overflow = false;
    arith_uint256 target;
    target.SetCompact(g.bits, &negative, &overflow);
    Require(!negative && !overflow && target > 0 && target.GetCompact() == g.bits &&
            !g.work_limit.IsNull() && target <= UintToArith256(g.work_limit), "Mainnet genesis target is invalid");
    Require(std::any_of(p.commitment_sha256.begin(), p.commitment_sha256.end(), [](uint8_t v) { return v != 0; }) &&
            megb::MainnetCommitmentDigest(p) == p.commitment_sha256, "Mainnet commitment digest mismatch");
}
std::array<uint8_t, 32> VerifyBeacon(const megb::MainnetLaunchProfile &p, const megb::MainnetProof &proof) {
    Require(std::memcmp(proof.data(), "MBMN0002", 8) == 0 &&
            std::equal(p.commitment_sha256.begin(), p.commitment_sha256.end(), proof.begin() + 8) &&
            ReadBE64(proof.data() + 40) == p.genesis.beacon_round, "Wrong mainnet proof domain, commitment or round");
    std::array<uint8_t, 32> randomness{};
    const uint8_t *sig = proof.data() + 48;
    CSHA256().Write(sig, 48).Finalize(randomness.data());
    Require(std::equal(randomness.begin(), randomness.end(), proof.begin() + 96), "Mainnet proof randomness mismatch");
#ifdef MEGB_HAVE_BLST
    const auto pk = ParseHex(QUICKNET_KEY);
    blst_p2_affine key;
    blst_p1_affine signature;
    uint8_t message[32];
    CSHA256().Write(proof.data() + 40, 8).Finalize(message);
    constexpr uint8_t dst[] = "BLS_SIG_BLS12381G1_XMD:SHA-256_SSWU_RO_NUL_";
    Require(blst_p2_uncompress(&key, pk.data()) == BLST_SUCCESS &&
            !blst_p2_affine_is_inf(&key) && blst_p2_affine_in_g2(&key) &&
            blst_p1_uncompress(&signature, sig) == BLST_SUCCESS &&
            !blst_p1_affine_is_inf(&signature) && blst_p1_affine_in_g1(&signature) &&
            blst_core_verify_pk_in_g2(&key, &signature, true, message, sizeof(message), dst, sizeof(dst)-1,
                                     nullptr, 0) == BLST_SUCCESS, "Invalid mainnet beacon signature");
#else
    throw std::runtime_error("Mainnet beacon verification requires the pinned blst build");
#endif
    return randomness;
}
std::unique_ptr<CChainParams> MakeMainnetDescription(const megb::MainnetLaunchProfile &profile,
                                                    const CBlock &genesis, const Consensus::Params &consensus) {
    class ProductionParams final : public CChainParams {
    public:
        ProductionParams(const megb::MainnetLaunchProfile &p, const CBlock &block, const Consensus::Params &rules) {
            consensus = rules; genesis = block; strNetworkID = CBaseChainParams::MAIN;
            diskMagic = p.network.disk_magic; netMagic = p.network.wire_magic; nDefaultPort = p.network.p2p_port;
            nPruneAfterHeight = 1000; m_assumed_blockchain_size = 0; m_assumed_chain_state_size = 0;
            vSeeds = p.network.dns_seeds;
            vFixedSeeds.clear(); for (const auto &endpoint : p.network.fixed_seeds) vFixedSeeds.emplace_back(endpoint);
            cashaddrPrefix = p.network.cashaddr_prefix;
            for (size_t i = 0; i < p.network.base58_prefixes.size(); ++i) base58Prefixes[i] = p.network.base58_prefixes[i];
            fDefaultConsistencyChecks = false; fRequireStandard = true; m_is_test_chain = false;
            checkpointData = {{{0, genesis.GetHash()}}}; chainTxData = ChainTxData{0, 0, 0};
        }
    };
    return std::make_unique<ProductionParams>(profile, genesis, consensus);
}
} // namespace

namespace megb {
std::array<uint8_t, 32> MainnetCommitmentDigest(const MainnetLaunchProfile &p) {
    CDataStream bytes(SER_NETWORK, 0);
    bytes << std::string("MeglaBit/mainnet/commitment/v2") << std::string(QUICKNET_CHAIN)
          << std::string(QUICKNET_SCHEME) << std::string(QUICKNET_KEY) << uint64_t(QUICKNET_START) << uint32_t(3);
    bytes << uint32_t(300) << uint32_t(420000) << int64_t(2500000000) << int64_t(0) << int64_t(2100000000000000);
    bytes << p.work.pow_limit << p.work.first_reward_bits << p.work.asert_half_life_seconds << p.work.genesis_time;
    const auto &a = p.activation;
    bytes << a.bip16 << a.bip34 << a.bip65 << a.bip66 << a.csv << a.uahf << a.daa << a.magnetic << a.graviton
          << a.phonon << a.upgrade9 << a.upgrade10 << a.upgrade11 << a.upgrade12 << a.axion_time
          << a.upgrade2027_time << a.block_size_floor;
    // Commit the percentage as its exact IEEE-754 binary64 representation.
    static_assert(sizeof(double) == sizeof(uint64_t) && std::numeric_limits<double>::is_iec559);
    uint64_t percent; std::memcpy(&percent, &a.generated_block_percent, sizeof(percent)); bytes << percent;
    const auto &n = p.network;
    bytes << n.disk_magic << n.wire_magic << int32_t(n.p2p_port) << int32_t(n.rpc_port) << int32_t(n.onion_port) << n.cashaddr_prefix;
    for (const auto &prefix : n.base58_prefixes) bytes << prefix;
    // Bootstrap hosts are operational discovery data, not chain identity.
    // A later source release can add peers without replacing genesis.
    const auto &g = p.genesis;
    bytes << g.beacon_round << g.header_time << g.bits << g.work_limit << g.counters << g.nonces_per_counter << g.message;
    std::array<uint8_t, 32> digest{};
    CSHA256().Write(reinterpret_cast<const uint8_t *>(bytes.data()), bytes.size()).Finalize(digest.data());
    return digest;
}
bool MainnetBeaconVerifierAvailable() {
#ifdef MEGB_HAVE_BLST
    return true;
#else
    return false;
#endif
}
CBlock VerifyMainnetGenesis(const MainnetLaunchProfile &p, const MainnetProof &proof) {
    Validate(p);
    const auto randomness = VerifyBeacon(p, proof);
    CBlock block;
    block.nVersion = 1; block.nTime = p.genesis.header_time; block.nBits = p.genesis.bits;
    const auto target = arith_uint256().SetCompact(block.nBits);
    for (uint32_t counter = 0; counter < p.genesis.counters; ++counter) {
        std::vector<uint8_t> encoded(4); WriteLE32(encoded.data(), counter);
        CMutableTransaction tx;
        tx.nVersion = 1; tx.vin.resize(1);
        tx.vin[0].scriptSig = CScript() << std::vector<uint8_t>(p.genesis.message.begin(), p.genesis.message.end())
            << std::vector<uint8_t>(randomness.begin(), randomness.end()) << encoded;
        tx.vout.emplace_back(Amount::zero(), CScript() << OP_RETURN
            << std::vector<uint8_t>(p.commitment_sha256.begin(), p.commitment_sha256.end()));
        block.vtx = {MakeTransactionRef(std::move(tx))};
        block.hashMerkleRoot = BlockMerkleRoot(block);
        for (uint32_t nonce = 0; nonce < p.genesis.nonces_per_counter; ++nonce) {
            block.nNonce = nonce;
            if (UintToArith256(block.GetHash()) <= target) return block;
        }
    }
    throw std::runtime_error("Mainnet canonical genesis reconstruction budget exhausted");
}
MainnetProof ReadMainnetProof(const fs::path &path) {
#ifdef WIN32
    throw std::runtime_error("Mainnet proof file handling requires the supported Ubuntu build");
#else
    const int fd = open(path.c_str(), O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) throw std::runtime_error("Cannot open regular mainnet proof");
    struct Close { int fd; ~Close() { close(fd); } } close_on_exit{fd};
    struct stat meta{};
    MainnetProof proof{};
    Require(fstat(fd, &meta) == 0 && S_ISREG(meta.st_mode) && meta.st_size == int64_t(proof.size()),
            "Mainnet proof must be an exact regular record");
    size_t offset = 0;
    while (offset < proof.size()) {
        const auto count = read(fd, proof.data() + offset, proof.size() - offset);
        if (count < 0 && errno == EINTR) continue;
        Require(count > 0, "Incomplete mainnet proof"); offset += count;
    }
    uint8_t extra;
    Require(read(fd, &extra, 1) == 0, "Trailing mainnet proof bytes");
    return proof;
#endif
}
void VerifySerializedMainnetGenesis(const MainnetLaunchProfile &p, const MainnetProof &proof,
                                   const std::vector<uint8_t> &bytes) {
    CDataStream canonical(SER_NETWORK, 0); canonical << VerifyMainnetGenesis(p, proof);
    Require(bytes.size() == canonical.size() && std::equal(bytes.begin(), bytes.end(), canonical.begin(), [](uint8_t a, char b) { return a == static_cast<uint8_t>(b); }),
            "Serialized mainnet genesis is not the canonical verified block");
}
std::unique_ptr<CChainParams> CreateVerifiedMainnetParams(const MainnetLaunchProfile &profile, const MainnetProof &proof) {
    const auto genesis = VerifyMainnetGenesis(profile, proof);
    auto work = profile.work; work.committed_genesis_hash = genesis.GetHash();
    auto consensus = BuildMainnetConsensus(work, profile.activation);
    consensus.genesisPowLimit = profile.genesis.work_limit;
    return MakeMainnetDescription(profile, genesis, consensus);
}
std::unique_ptr<CChainParams> CreateMainnetHelpParams(const MainnetLaunchProfile &profile) {
    Validate(profile);
    return MakeMainnetDescription(profile, CBlock(), MainnetConsensusTemplate(profile.work, profile.activation));
}
void RejectMainnetConsensusOverrides() {
    for (const char *arg : {"-axionactivationtime", "-upgrade9activationheight", "-upgrade10activationheight",
                           "-upgrade11activationheight", "-upgrade12activationheight", "-upgrade2027activationtime",
                           "-forceblocksize", "-mocktime"}) {
        Require(!gArgs.IsArgSet(arg), "Mainnet consensus/testing overrides are disabled");
    }
}

} // namespace megb
