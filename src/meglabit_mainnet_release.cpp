// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#include <meglabit_mainnet_launch.h>

const std::optional<megb::MainnetLaunchProfile> &megb::CompiledMainnetProfile() {
    // Owner-authorized production activation. The future beacon remains
    // mandatory: neither a CLI argument nor a historical fixture can enable it.
    static const std::optional<MainnetLaunchProfile> profile = [] {
        MainnetLaunchProfile p;
        p.work.pow_limit = uint256(std::vector<uint8_t>{0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0x00,0x00,0x00,0x00});
        p.work.first_reward_bits = 0x1a280830;
        p.work.asert_half_life_seconds = 7200;
        p.work.genesis_time = 1798667100;
        auto &a = p.activation;
        a.bip16 = a.bip65 = a.bip66 = 0; a.bip34 = a.csv = 1;
        a.uahf = a.daa = a.magnetic = a.graviton = a.phonon = 0;
        a.upgrade9 = a.upgrade10 = a.upgrade11 = a.upgrade12 = 0;
        a.axion_time = 0; a.upgrade2027_time = int64_t{1} << 32;
        a.block_size_floor = 32000000; a.generated_block_percent = 50;
        auto &n = p.network;
        n.disk_magic = {{0xce,0x4d,0x47,0x42}};
        n.wire_magic = {{0xd7,0x4d,0x47,0x42}};
        n.p2p_port = 19333; n.rpc_port = 19332; n.onion_port = 19334;
        n.cashaddr_prefix = "meglabit";
        n.base58_prefixes = {{{50},{63},{178},{0x04,0x70,0xbc,0x01},{0x04,0x70,0xbc,0x02}}};
        n.fixed_seeds = {"135.126.197.16:19333","169.58.9.231:19333","66.42.52.242:19333"};
        auto &g = p.genesis;
        g.beacon_round = 35287912; g.header_time = 1798667100;
        g.bits = 0x1f0fffff;
        g.work_limit = uint256(std::vector<uint8_t>{0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0xff,0x0f,0x00});
        g.counters = 4096; g.nonces_per_counter = 4096;
        g.message = "MeglaBit public mining starts at block 1";
        p.commitment_sha256 = {{0x2c,0xa9,0x1a,0x9f,0xe3,0xb9,0x45,0xe0,0x75,0x7c,0xc8,0xad,0x1e,0xc3,0xb9,0x0b,0x70,0x3a,0x7e,0x32,0xfb,0x07,0x33,0xcf,0xd6,0x25,0x43,0xe6,0xfd,0xdc,0xe8,0x38}};
        return p;
    }();
    return profile;
}
