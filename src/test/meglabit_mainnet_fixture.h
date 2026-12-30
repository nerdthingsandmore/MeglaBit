// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#pragma once
#include <meglabit_mainnet_launch.h>
#include <crypto/common.h>
#include <util/strencodings.h>
#include <algorithm>
#include <cstring>
namespace megb_fixture {
// Historical/synthetic testing only. Never accepted production launch inputs.
inline megb::MainnetLaunchProfile Profile() {
    megb::MainnetLaunchProfile p;
    p.work.pow_limit = uint256S("00000000ffffffffffffffffffffffffffffffffffffffffffffffffffffffff");
    p.work.first_reward_bits = 0x1d00ffff; p.work.asert_half_life_seconds = 7200;
    p.work.genesis_time = 1797593664;
    auto &a = p.activation;
    a.bip16 = a.bip65 = a.bip66 = 0; a.bip34 = a.csv = 1;
    a.uahf = a.daa = a.magnetic = a.graviton = a.phonon = 0;
    a.upgrade9 = a.upgrade10 = a.upgrade11 = a.upgrade12 = 0;
    a.axion_time = 0; a.upgrade2027_time = int64_t{1} << 32;
    a.block_size_floor = 32000000; a.generated_block_percent = 50;
    auto &n = p.network;
    n.disk_magic = {{0x9a, 0xc3, 0x51, 0xe7}}; n.wire_magic = {{0x91, 0xc3, 0x52, 0xe7}};
    n.p2p_port = 30011; n.rpc_port = 30012; n.onion_port = 30013; n.cashaddr_prefix = "meglabit";
    n.base58_prefixes = {{{50}, {63}, {178}, {0x04, 0x70, 0xaa, 0x01}, {0x04, 0x70, 0xaa, 0x02}}};
    auto &g = p.genesis;
    g.beacon_round = 34930100; g.header_time = 1797593664; g.bits = 0x1f0fffff;
    g.work_limit = uint256S("000fffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff");
    g.counters = 256; g.nonces_per_counter = 256; g.message = "MeglaBit offline rehearsal v2";
    p.commitment_sha256 = megb::MainnetCommitmentDigest(p);
    return p;
}
inline megb::MainnetProof Proof(const megb::MainnetLaunchProfile &p) {
    megb::MainnetProof proof{};
    std::memcpy(proof.data(), "MBMN0001", 8);
    std::copy(p.commitment_sha256.begin(), p.commitment_sha256.end(), proof.begin()+8);
    WriteBE64(proof.data()+40, p.genesis.beacon_round);
    const auto bytes = ParseHex("a3365b51aa45bef1d2d6a92f4ff06f78a222af01e59c7a02d4c69f953202dd5a38ede65401dbc758b6e71649fd790dbcf327b826b3ccb7cfee7c5d955384d150cd2654e4a7b1237da4faf72a49c79d3a");
    std::copy(bytes.begin(), bytes.end(), proof.begin()+48);
    return proof;
}
} // namespace megb_fixture
