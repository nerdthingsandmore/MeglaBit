// Historical offline exercise only. No network or production selectors.
#include <rehearsal.h>
#include <arith_uint256.h>
#include <consensus/merkle.h>
#include <crypto/common.h>
#include <crypto/sha256.h>
#include <util/strencodings.h>
#include <blst.h>

#include <array>
#include <cstring>
#include <stdexcept>

CBlock VerifyRehearsal(const fs::path &path) {
    // MBQR0001 || uint64be(round) || signature || randomness
    std::array<uint8_t, 96> proof{};
    if (!fs::is_regular_file(fs::symlink_status(path))) {
        throw std::runtime_error("Missing regular rehearsal proof");
    }
    fs::ifstream input(path, std::ios::binary);
    if (!input.read(reinterpret_cast<char *>(proof.data()), proof.size()) ||
        input.peek() != EOF || input.bad()) {
        throw std::runtime_error("Invalid rehearsal proof length");
    }
#ifdef MEGB_CEREMONY_V2
    // Offline experiment only. No beacon output or genesis hash is preloaded.
    constexpr uint64_t round = 34930100;
    constexpr char domain[] = "MBQR0002";
    const std::string text = "MeglaBit offline rehearsal v2";
#else
    constexpr uint64_t round = 30000000;
    constexpr char domain[] = "MBQR0001";
    const std::string text = "MeglaBit offline rehearsal v1";
#endif
    if (std::memcmp(proof.data(), domain, 8) || ReadBE64(proof.data()+8) != round) {
        throw std::runtime_error("Wrong rehearsal profile or round");
    }
    const auto pk = ParseHex(
        "83cf0f2896adee7eb8b5f01fcad3912212c437e0073e911fb90022d3e760183c"
        "8c4b450b6a0a6c3ac6a5776a2d1064510d1fec758c921cc22b0e17e63aaf4bc"
        "b5ed66304de9cf809bd274ca73bab4af5a6e9c76a4bc09e76eae8991ef5ece45a");
    const uint8_t *sig = proof.data() + 16;
    uint8_t digest[32], message[32];
    CSHA256().Write(sig, 48).Finalize(digest);
    if (std::memcmp(digest, proof.data()+64, 32)) {
        throw std::runtime_error("Invalid rehearsal randomness");
    }
    CSHA256().Write(proof.data()+8, 8).Finalize(message);
    constexpr uint8_t dst[] = "BLS_SIG_BLS12381G1_XMD:SHA-256_SSWU_RO_NUL_";
    blst_p2_affine key;
    blst_p1_affine signature;
    if (pk.size() != 96 || blst_p2_uncompress(&key, pk.data()) != BLST_SUCCESS ||
        blst_p2_affine_is_inf(&key) || !blst_p2_affine_in_g2(&key) ||
        blst_p1_uncompress(&signature, sig) != BLST_SUCCESS ||
        blst_p1_affine_is_inf(&signature) || !blst_p1_affine_in_g1(&signature) ||
        blst_core_verify_pk_in_g2(&key, &signature, true, message, sizeof(message),
                                  dst, sizeof(dst)-1, nullptr, 0) != BLST_SUCCESS) {
        throw std::runtime_error("Invalid rehearsal signature");
    }

    CBlock block;
    block.nVersion = 1;
    block.nTime = 1692803367 + 3 * (round - 1);
    block.nBits = 0x1f0fffff;
    const auto target = arith_uint256().SetCompact(block.nBits);
    for (uint32_t counter = 0; counter < 256; ++counter) {
        std::vector<uint8_t> encoded(4);
        WriteLE32(encoded.data(), counter);
        CMutableTransaction tx;
        tx.nVersion = 1;
        tx.vin.resize(1);
        tx.vin[0].scriptSig = CScript() << std::vector<uint8_t>(text.begin(), text.end())
            << std::vector<uint8_t>(digest, digest+32) << encoded;
        tx.vout.emplace_back(Amount::zero(), CScript() << OP_RETURN);
        block.vtx = {MakeTransactionRef(std::move(tx))};
        block.hashMerkleRoot = BlockMerkleRoot(block);
        for (block.nNonce = 0; block.nNonce < 256; ++block.nNonce) {
            const auto hash = block.GetHash();
            if (UintToArith256(hash) > target) {
                continue;
            }
#ifndef MEGB_CEREMONY_V2
            if (hash != uint256S("000b5f0f99dd8153c79decba3599f39277a399bae7f66e9a6e17d39c60551d83")) {
                throw std::runtime_error("Unexpected rehearsal genesis");
            }
#endif
            return block;
        }
    }
    throw std::runtime_error("Rehearsal work range exhausted");
}
