// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#ifndef MEGB_MAINNET_FIXTURE_BUILD
#error This is a separate historical integration-test configuration only.
#endif
#include <test/meglabit_mainnet_fixture.h>
#include <util/time.h>
#include <net/if.h>
#include <cstring>
#include <stdexcept>

const std::optional<megb::MainnetLaunchProfile> &megb::CompiledMainnetProfile() {
    // This executable must never run in a public/host network namespace.
    static const std::optional<MainnetLaunchProfile> fixture = [] {
        auto *interfaces = if_nameindex();
        if (!interfaces) throw std::runtime_error("Fixture requires a loopback-only namespace");
        bool only_loopback = true;
        for (auto *i = interfaces; i->if_index; ++i) {
            if (std::strcmp(i->if_name, "lo")) only_loopback = false;
        }
        if_freenameindex(interfaces);
        if (!only_loopback) throw std::runtime_error("Fixture requires a loopback-only namespace");
        auto p = megb_fixture::Profile();
        // A historical mock clock belongs only to this explicitly linked test
        // factory. Neither this factory nor its fixtures enter the release binary.
        SetMockTime(p.genesis.header_time + 300);
        return std::optional<MainnetLaunchProfile>(p);
    }();
    return fixture;
}
