// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#include <meglabit_mainnet_launch.h>

const std::optional<megb::MainnetLaunchProfile> &megb::CompiledMainnetProfile() {
    // This absence is intentional. Final network/work/activation values and the
    // future-round commitment are not accepted yet. Do not insert test fixtures.
    static const std::optional<MainnetLaunchProfile> profile;
    return profile;
}
