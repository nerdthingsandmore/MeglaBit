// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license; see COPYING.
#include <meglabit_mainnet_launch.h>
#include <crypto/common.h>
#include <univalue.h>
#include <util/strencodings.h>
#include <util/system.h>
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <functional>
#include <set>
#include <stdexcept>
#ifndef WIN32
#include <cerrno>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#endif
const std::function<std::string(const char *)> G_TRANSLATION_FUN = nullptr;
namespace {
void Require(bool ok, const char *reason) { if (!ok) throw std::invalid_argument(reason); }
std::vector<uint8_t> Hex(const UniValue &record, const std::string &key, size_t size) {
    const auto &value = record.at(key);
    Require(value.isStr() && value.get_str().size() == size*2 &&
            value.get_str().find_first_not_of("0123456789abcdef") == std::string::npos, "Invalid proof hexadecimal field");
    return ParseHex(value.get_str());
}
void WriteProof(const fs::path &path, const megb::MainnetProof &proof) {
#ifdef WIN32
    throw std::runtime_error("Use the supported Ubuntu proof utility");
#else
    const int fd = open(path.c_str(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) throw std::runtime_error("Cannot create new proof output; existing files are preserved");
    size_t offset = 0; bool ok = true;
    while (offset < proof.size()) {
        auto count = write(fd, proof.data()+offset, proof.size()-offset);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) { ok = false; break; }
        offset += count;
    }
    ok = fsync(fd) == 0 && ok; ok = close(fd) == 0 && ok;
    if (!ok) { unlink(path.c_str()); throw std::runtime_error("Proof output write failed"); }
#endif
}
}
int main(int argc, char **argv) {
    try {
        Require(argc == 3, "Usage: meglabit-proof BEACON_JSON NEW_OUTPUT_PROOF");
        const auto &profile = megb::CompiledMainnetProfile();
        Require(profile.has_value(), "No accepted production profile is compiled into this release");
        // Read a bounded regular file; no downloader or executable verifier is invoked.
#ifndef WIN32
        const int fd = open(argv[1], O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
        if (fd < 0) throw std::runtime_error("Cannot open regular beacon input");
        struct Close { int fd; ~Close() { close(fd); } } closer{fd};
        struct stat meta{};
        Require(fstat(fd, &meta) == 0 && S_ISREG(meta.st_mode) && meta.st_size > 0 && meta.st_size <= 4096,
                "Invalid beacon input file type or size");
        std::string bytes(size_t(meta.st_size), '\0'); size_t offset = 0;
        while (offset < bytes.size()) {
            const auto count = read(fd, bytes.data()+offset, bytes.size()-offset);
            if (count < 0 && errno == EINTR) continue;
            Require(count > 0, "Incomplete beacon input"); offset += count;
        }
        char extra; Require(read(fd, &extra, 1) == 0, "Trailing beacon input");
        UniValue record;
        Require(record.read(bytes) && record.isObject() && record.size() == 3, "Invalid beacon object");
        std::set<std::string> keys;
        for (const auto &entry : record.get_obj()) keys.insert(entry.first);
        Require(keys == std::set<std::string>{"round", "signature", "randomness"}, "Invalid or duplicate beacon fields");
        Require(record.at("round").isNum() && record.at("round").get_int64() > 0 &&
                uint64_t(record.at("round").get_int64()) == profile->genesis.beacon_round, "Wrong committed beacon round");
        const auto signature = Hex(record, "signature", 48), randomness = Hex(record, "randomness", 32);
        megb::MainnetProof proof{}; std::memcpy(proof.data(), "MBMN0002", 8);
        std::copy(profile->commitment_sha256.begin(), profile->commitment_sha256.end(), proof.begin()+8);
        WriteBE64(proof.data()+40, profile->genesis.beacon_round);
        std::copy(signature.begin(), signature.end(), proof.begin()+48);
        std::copy(randomness.begin(), randomness.end(), proof.begin()+96);
        const auto genesis = megb::VerifyMainnetGenesis(*profile, proof);
        WriteProof(argv[2], proof);
        std::printf("Verified proof and canonical genesis %s\n", genesis.GetHash().GetHex().c_str());
        return 0;
#else
        throw std::runtime_error("Use the supported Ubuntu proof utility");
#endif
    } catch (const std::exception &e) { std::fprintf(stderr, "Error: %s\n", e.what()); return 1; }
}
