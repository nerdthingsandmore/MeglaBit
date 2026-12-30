// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#ifndef MEGB_MAINNET_FIXTURE_BUILD
#error This is a separate historical integration-test configuration only.
#endif
#include <test/meglabit_mainnet_fixture.h>
#include <util/time.h>
#include <net/if.h>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <charconv>
#include <stdexcept>

const std::optional<megb::MainnetLaunchProfile> &megb::CompiledMainnetProfile() {
    // This executable must never run in a public/host network namespace.
    static const std::optional<MainnetLaunchProfile> fixture = [] {
        auto *interfaces = if_nameindex();
        if (!interfaces) { std::fprintf(stderr, "Fixture requires a loopback-only namespace\n"); std::exit(1); }
        bool only_loopback = true;
        for (auto *i = interfaces; i->if_index; ++i) {
            if (std::strcmp(i->if_name, "lo")) only_loopback = false;
        }
        if_freenameindex(interfaces);
        if (!only_loopback) { std::fprintf(stderr, "Fixture requires a loopback-only namespace\n"); std::exit(1); }
        auto p = megb_fixture::Profile();
        // A historical mock clock belongs only to this explicitly linked test
        // factory. Neither this factory nor its fixtures enter the release binary.
        SetMockTime(p.genesis.header_time + 300);
        return std::optional<MainnetLaunchProfile>(p);
    }();
    return fixture;
}

void RestoreMainnetFixtureClock() {
    int64_t age = 300;
    if (const char *value = std::getenv("MEGB_TEST_FIXTURE_AGE")) {
        // Interoperability tests need the real wall clock while retaining an
        // explicitly historical genesis and a separate large tip-age policy.
        if (!std::strcmp(value, "system")) { SetMockTime(0); return; }
        const char *end = value + std::strlen(value);
        const auto parsed = std::from_chars(value, end, age);
        if (parsed.ec != std::errc() || parsed.ptr != end || age < 0 || age > 7*86400) {
            std::fprintf(stderr, "Invalid historical fixture clock age\n"); std::exit(1);
        }
    }
    SetMockTime(megb::CompiledMainnetProfile()->genesis.header_time + age);
}
