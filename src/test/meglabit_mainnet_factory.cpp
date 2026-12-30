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
    SetMockTime(megb::CompiledMainnetProfile()->genesis.header_time + 300);
}
