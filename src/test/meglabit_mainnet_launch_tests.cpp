// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#include <boost/test/unit_test.hpp>
#include <test/meglabit_mainnet_fixture.h>
#include <chain.h>
#include <consensus/merkle.h>
#include <crypto/sha256.h>
#include <pow.h>
#include <streams.h>
#include <util/system.h>
#include <fstream>
#ifndef WIN32
#include <sys/stat.h>
#endif

namespace {
std::vector<uint8_t> Bytes(const CBlock &block) {
    CDataStream stream(SER_NETWORK, 0); stream << block;
    return {stream.begin(), stream.end()};
}
}
BOOST_AUTO_TEST_SUITE(meglabit_mainnet_launch)
BOOST_AUTO_TEST_CASE(canonical_historical_proof_has_one_zero_reward_genesis) {
    const auto p = megb_fixture::Profile(); const auto proof = megb_fixture::Proof(p);
    BOOST_REQUIRE(megb::MainnetBeaconVerifierAvailable());
    // Independent Python serialization, not a digest copied from this function.
    BOOST_CHECK_EQUAL(HexStr(p.commitment_sha256), "da45b351dd435db1157f1f17f21cbc2eb84437886671af2c5a831be09f83aa9a");
    const auto block = megb::VerifyMainnetGenesis(p, proof);
    BOOST_CHECK_EQUAL(block.GetHash().GetHex(), "000fb479dbf6e90d95e98e36def4b8e92211be84ef22919a9affd9834ce7f56a");
    BOOST_CHECK_EQUAL(block.nNonce, 233U);
    BOOST_CHECK(block.hashPrevBlock.IsNull());
    BOOST_REQUIRE_EQUAL(block.vtx.size(), 1U);
    const auto &tx = *block.vtx[0];
    BOOST_CHECK_EQUAL(ReadLE32(tx.vin[0].scriptSig.data()+tx.vin[0].scriptSig.size()-4), 6U);
    BOOST_CHECK(tx.IsCoinBase()); BOOST_CHECK_EQUAL(tx.nVersion, 1); BOOST_CHECK_EQUAL(tx.nLockTime, 0U);
    BOOST_REQUIRE_EQUAL(tx.vout.size(), 1U); BOOST_CHECK(tx.vout[0].nValue == Amount::zero());
    BOOST_CHECK(tx.vout[0].scriptPubKey == (CScript() << OP_RETURN << std::vector<uint8_t>(p.commitment_sha256.begin(), p.commitment_sha256.end())));
    BOOST_CHECK_EQUAL(tx.vin[0].nSequence, std::numeric_limits<uint32_t>::max());
    BOOST_CHECK(block.hashMerkleRoot == BlockMerkleRoot(block));
    BOOST_CHECK_EQUAL(block.hashMerkleRoot.GetHex(), "8e0d7c80f4ba6eed384cd8e1194dcd7eb6b4f21914b5b81f996ae148bb729f92");
    const auto serialized = Bytes(block); std::array<uint8_t, 32> serialized_sha{};
    CSHA256().Write(serialized.data(), serialized.size()).Finalize(serialized_sha.data());
    BOOST_CHECK_EQUAL(HexStr(serialized_sha), "be2134635ada80e0829b70632c9609364dfc0ae83bcfbde11f049f31e331235d");
    BOOST_CHECK_NO_THROW(megb::VerifySerializedMainnetGenesis(p, proof, Bytes(block)));
    auto raw = Bytes(block); raw.back() ^= 1;
    BOOST_CHECK_THROW(megb::VerifySerializedMainnetGenesis(p, proof, raw), std::invalid_argument);
    raw = Bytes(block); raw.push_back(0);
    BOOST_CHECK_THROW(megb::VerifySerializedMainnetGenesis(p, proof, raw), std::invalid_argument);
}
BOOST_AUTO_TEST_CASE(beacon_and_network_commitment_rejections) {
    const auto p = megb_fixture::Profile();
    for (const size_t offset : {size_t(0), size_t(8), size_t(40), size_t(96)}) {
        auto proof = megb_fixture::Proof(p); proof[offset] ^= 1;
        BOOST_CHECK_THROW(megb::VerifyMainnetGenesis(p, proof), std::invalid_argument);
    }
    auto proof = megb_fixture::Proof(p); proof[48] ^= 0x20;
    CSHA256().Write(proof.data()+48, 48).Finalize(proof.data()+96);
    BOOST_CHECK_THROW(megb::VerifyMainnetGenesis(p, proof), std::invalid_argument);
    auto other = p; ++other.genesis.beacon_round; other.genesis.header_time += 3; other.work.genesis_time += 3;
    other.commitment_sha256 = megb::MainnetCommitmentDigest(other);
    BOOST_CHECK_THROW(megb::VerifyMainnetGenesis(other, megb_fixture::Proof(other)), std::invalid_argument);
    other = p; other.network.p2p_port += 100; other.commitment_sha256 = megb::MainnetCommitmentDigest(other);
    BOOST_CHECK_THROW(megb::VerifyMainnetGenesis(other, megb_fixture::Proof(p)), std::invalid_argument);
    // Repackaging the same beacon for a different commitment yields a distinct genesis.
    BOOST_CHECK(megb::VerifyMainnetGenesis(other, megb_fixture::Proof(other)).GetHash() !=
                megb::VerifyMainnetGenesis(p, megb_fixture::Proof(p)).GetHash());
    other = p; other.work.first_reward_bits = 0x1c00ffff;
    BOOST_CHECK_THROW(megb::VerifyMainnetGenesis(other, megb_fixture::Proof(p)), std::invalid_argument);
}
BOOST_AUTO_TEST_CASE(commitment_and_reconstruction_bounds) {
    const auto p = megb_fixture::Profile();
    auto rejected = [&](megb::MainnetLaunchProfile candidate) {
        candidate.commitment_sha256 = megb::MainnetCommitmentDigest(candidate);
        BOOST_CHECK_THROW(megb::VerifyMainnetGenesis(candidate, megb_fixture::Proof(candidate)), std::invalid_argument);
    };
    auto q = p; q.genesis.counters = 0; rejected(q);
    q = p; q.genesis.counters = std::numeric_limits<uint32_t>::max(); rejected(q);
    q = p; q.genesis.message = std::string(51, 'x'); rejected(q);
    q = p; q.genesis.message = "bad\nmessage"; rejected(q);
    q = p; q.genesis.bits = 0x1f8fffff; rejected(q);
    q = p; q.genesis.work_limit.SetNull(); rejected(q);
    q = p; q.genesis.header_time -= 1; q.work.genesis_time -= 1; rejected(q);
    q = p; q.work.committed_genesis_hash = BlockHash::fromHex("0000000000000000000000000000000000000000000000000000000000000001"); rejected(q);
    q = p; q.work.first_reward_bits = 0x1f0fffff; rejected(q);
    q = p; q.activation.bip34 = -1; rejected(q);
    q = p; q.genesis.counters = 1; q.genesis.nonces_per_counter = 1; q.genesis.bits = 0x01010000; q.commitment_sha256 = megb::MainnetCommitmentDigest(q);
    BOOST_CHECK_THROW(megb::VerifyMainnetGenesis(q, megb_fixture::Proof(q)), std::runtime_error);
}
BOOST_AUTO_TEST_CASE(independent_parameters_enforce_rewarded_block_work) {
    const auto p = megb_fixture::Profile(); const auto params = megb::CreateVerifiedMainnetParams(p, megb_fixture::Proof(p));
    const auto &rules = params->GetConsensus(); const auto &block = params->GenesisBlock();
    BOOST_CHECK_EQUAL(params->NetworkIDString(), CBaseChainParams::MAIN);
    BOOST_CHECK(!params->IsTestChain() && !params->MineBlocksOnDemand());
    BOOST_CHECK_EQUAL(params->CashAddrPrefix(), "meglabit");
    BOOST_CHECK(params->DNSSeeds().empty() && params->FixedSeeds().empty());
    BOOST_CHECK_EQUAL(params->GetDefaultPort(), p.network.p2p_port);
    BOOST_CHECK(params->NetMagic() == p.network.wire_magic && params->DiskMagic() == p.network.disk_magic);
    BOOST_CHECK_EQUAL(params->Checkpoints().mapCheckpoints.size(), 1U);
    BOOST_CHECK(CheckProofOfWork(block.GetHash(), block.nBits, rules));
    BOOST_CHECK(!CheckProofOfWork(BlockHash(), block.nBits, rules));
    BOOST_CHECK(!CheckProofOfWork(BlockHash::fromHex("00047474bf82579c8d44ba15c5f46da21e7a383b7da1351627047167b6acc1ce"), block.nBits, rules));
    CBlockIndex genesis(block); genesis.nHeight = 0;
    CBlockHeader first; first.nTime = block.nTime + 300; first.nBits = p.work.first_reward_bits;
    BOOST_CHECK_EQUAL(GetNextWorkRequired(&genesis, &first, rules), p.work.first_reward_bits);
    CBlockIndex rewarded(first); rewarded.nHeight = 1; rewarded.pprev = &genesis;
    CBlockHeader next; next.nTime = first.nTime + 300;
    BOOST_CHECK_EQUAL(GetNextWorkRequired(&rewarded, &next, rules), p.work.first_reward_bits);
}
BOOST_AUTO_TEST_CASE(proof_file_shape_and_type) {
#ifndef WIN32
    const auto directory = fs::temp_directory_path() / fs::unique_path("megb-proof-%%%%-%%%%");
    fs::create_directory(directory);
    struct Cleanup { fs::path directory; ~Cleanup() { fs::remove_all(directory); } } cleanup{directory};
    const auto path = directory / "mainnet.proof"; const auto proof = megb_fixture::Proof(megb_fixture::Profile());
    BOOST_CHECK_THROW(megb::ReadMainnetProof(path), std::runtime_error);
    { fs::ofstream f(path, std::ios::binary); f.write(reinterpret_cast<const char *>(proof.data()), proof.size()); }
    BOOST_CHECK(megb::ReadMainnetProof(path) == proof);
    fs::create_symlink(path, directory / "link");
    BOOST_CHECK_THROW(megb::ReadMainnetProof(directory / "link"), std::runtime_error);
    BOOST_CHECK_THROW(megb::ReadMainnetProof(directory), std::invalid_argument);
    { fs::ofstream f(path, std::ios::binary | std::ios::app); f.put(0); }
    BOOST_CHECK_THROW(megb::ReadMainnetProof(path), std::invalid_argument);
    fs::remove(path); BOOST_REQUIRE_EQUAL(mkfifo(path.c_str(), 0600), 0);
    BOOST_CHECK_THROW(megb::ReadMainnetProof(path), std::invalid_argument);
#endif
}
BOOST_AUTO_TEST_CASE(production_profile_is_not_filled_with_fixture_values) {
    BOOST_CHECK(!megb::CompiledMainnetProfile());
    SelectParams(CBaseChainParams::REGTEST);
    const auto before = Params().GenesisBlock().GetHash();
    BOOST_CHECK_THROW(SelectParams(CBaseChainParams::MAIN), std::runtime_error);
    BOOST_CHECK(Params().GenesisBlock().GetHash() == before);
}
BOOST_AUTO_TEST_CASE(testing_overrides_are_refused) {
    BOOST_CHECK_NO_THROW(megb::RejectMainnetConsensusOverrides());
    for (const char *arg : {"-axionactivationtime", "-upgrade9activationheight", "-upgrade10activationheight",
                           "-upgrade11activationheight", "-upgrade12activationheight", "-upgrade2027activationtime",
                           "-forceblocksize", "-mocktime"}) {
        gArgs.ForceSetArg(arg, "0");
        BOOST_CHECK_THROW(megb::RejectMainnetConsensusOverrides(), std::invalid_argument);
        gArgs.ClearArg(arg);
    }
}
BOOST_AUTO_TEST_SUITE_END()
