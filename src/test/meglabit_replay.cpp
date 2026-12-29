// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license, see the accompanying COPYING file.
#if !defined(MEGB_REPLAY_TEST) || !defined(MEGB_OFFLINE_REHEARSAL) || !defined(MEGB_CEREMONY_V2)
#error Only for the isolated historical proof replay.
#endif
#include <amount.h>
#include <chain.h>
#include <chainparams.h>
#include <coins.h>
#include <config.h>
#include <consensus/validation.h>
#include <miner.h>
#include <node/blockstorage.h>
#include <shutdown.h>
#include <streams.h>
#include <txmempool.h>
#include <util/strencodings.h>
#include <util/time.h>
#include <validation.h>

#include <array>
#include <cstdio>
#include <memory>
#include <stdexcept>
#include <vector>

namespace {
using Outputs = std::array<CScript, 3>;
constexpr int LAST = 102;
constexpr Amount REWARD = 25 * COIN;
constexpr Amount FIRST_FEE = 1200 * SATOSHI;
constexpr Amount SECOND_FEE = 1500 * SATOSHI;

void Require(bool ok, const std::string &reason) {
    if (!ok) {
        throw std::runtime_error("Replay rejected: " + reason);
    }
}

std::vector<uint8_t> Read(size_t count) {
    std::vector<uint8_t> bytes(count);
    Require(std::fread(bytes.data(), 1, count, stdin) == count, "short input");
    return bytes;
}

// Accept only a bounded test batch from the parent process. No RPC or peer input.
std::vector<CBlock> ReadBatch(Outputs &outputs) {
    for (auto &dest : outputs) {
        dest << OP_DUP << OP_HASH160 << Read(20) << OP_EQUALVERIFY << OP_CHECKSIG;
    }
    Require(outputs[0] != outputs[1] && outputs[0] != outputs[2] && outputs[1] != outputs[2],
            "reused destination");
    const auto count = Read(1)[0];
    Require(count <= LAST, "too many blocks");
    std::vector<CBlock> blocks(count);
    for (auto &block : blocks) {
        const auto length = Read(2);
        const size_t size = length[0] + 256U * length[1];
        Require(size >= 81 && size <= 4096, "block length");
        const auto data = Read(size);
        CDataStream in(data, SER_NETWORK, PROTOCOL_VERSION);
        in >> block;
        Require(in.empty(), "trailing block data");
    }
    Require(std::fgetc(stdin) == EOF && !std::ferror(stdin), "trailing input");
    return blocks;
}

void CheckPayments(const Config &config, const Outputs &outputs) {
    LOCK(cs_main);
    const auto &active = ChainActive();
    const auto &rules = config.GetChainParams().GetConsensus();
    const int height = active.Height();
    Require(height >= 0 && height <= LAST && active[0]->GetBlockHash() == rules.hashGenesisBlock,
            "chain identity");
    Require(pcoinsTip->GetBestBlock() == active.Tip()->GetBlockHash(), "coins tip");
    Require(CVerifyDB().VerifyDB(config, pcoinsTip.get(), 4, 0), "database verification");
    const std::array<int, 3> heights{{1, 101, 102}};
    const std::array<Amount, 3> fees{{Amount::zero(), FIRST_FEE, SECOND_FEE}};
    COutPoint previous;
    Amount value = REWARD;
    for (size_t i = 0; i < heights.size() && heights[i] <= height; ++i) {
        CBlock block;
        Require(ReadBlockFromDisk(block, active[heights[i]], rules), "missing payment block");
        Require(block.vtx.size() == (i == 0 ? 1 : 2) && block.vtx[0]->IsCoinBase() &&
                    block.vtx[0]->GetValueOut() == REWARD + fees[i], "subsidy and fees");
        const auto &tx = *block.vtx.back();
        if (i != 0) {
            Require(tx.vin.size() == 1 && tx.vin[0].prevout == previous && tx.vout.size() == 1,
                    "payment linkage");
        }
        value -= fees[i];
        Require(!tx.vout.empty() && tx.vout[0].scriptPubKey == outputs[i] &&
                    tx.vout[0].nValue == value && tx.GetValueOut() == value, "payment destination or amount");
        previous = COutPoint(tx.GetId(), 0);
        Coin coin;
        const bool found = pcoinsTip->GetCoin(previous, coin);
        const bool spent = i + 1 < heights.size() && height >= heights[i+1];
        Require(spent ? !found : (found && coin.GetTxOut() == tx.vout[0] &&
                    coin.GetHeight() == uint32_t(heights[i]) && coin.IsCoinBase() == (i == 0)),
                "unspent output");
        std::printf("REPLAY_OUTPUT %d %s %s\n", heights[i], tx.GetId().GetHex().c_str(),
                    spent ? "spent" : "available");
    }
    std::printf("REPLAY_TIP %d %s\n", height, active.Tip()->GetBlockHash().GetHex().c_str());
}
} // namespace

void TestOfflineFirstJob(const Config &config) {
    const auto &params = config.GetChainParams();
    const auto &rules = params.GetConsensus();
    Require(params.MineBlocksOnDemand() && rules.fPowNoRetargeting &&
                params.GenesisBlock().nBits == 0x1f0fffffU && params.CashAddrPrefix() == "meglabitoffline",
            "unexpected profile");
    for (int i = 0; i < 100 && IsInitialBlockDownload() && !ShutdownRequested(); ++i) {
        MilliSleep(50);
    }
    Require(!ShutdownRequested() && !IsInitialBlockDownload(), "initial synchronization");
    Outputs outputs;
    auto blocks = ReadBatch(outputs);
    CheckPayments(config, outputs);
    if (blocks.empty() && WITH_LOCK(cs_main, return ChainActive().Height() == 0)) {
        const CBlockIndex *parent = nullptr;
        auto job = BlockAssembler(config, g_mempool).CreateNewBlock(outputs[0], 1.0, true, &parent);
        Require(job && parent && parent->nHeight == 0 && parent->GetBlockHash() == rules.hashGenesisBlock,
                "genesis-only job");
        // Fix only the test timestamp for a byte comparison across clean starts.
        auto &block = job->block;
        block.nTime = parent->nTime + 300;
        block.nNonce = 0;
        unsigned int extra = 0;
        IncrementExtraNonce(&block, parent, config, extra);
        CDataStream out(SER_NETWORK, PROTOCOL_VERSION);
        out << block;
        std::printf("REPLAY_JOB %s\n", HexStr(out).c_str());
        return;
    }
    for (const auto &block : blocks) {
        Require(!ShutdownRequested(), "shutdown");
        {
            LOCK(cs_main);
            auto *parent = ChainActive().Tip();
            Require(parent->nHeight < LAST && block.hashPrevBlock == parent->GetBlockHash(), "wrong parent");
            Require(block.nTime == parent->nTime + 300 && block.nBits == 0x1f0fffffU, "unexpected header");
            CValidationState state;
            if (!TestBlockValidity(state, params, block, parent, BlockValidationOptions(config))) {
                throw std::runtime_error("Replay rejected: " + state.GetRejectReason());
            }
        }
        Require(ProcessNewBlock(config, std::make_shared<const CBlock>(block), true, nullptr), "block submission");
        LOCK(cs_main);
        Require(ChainActive().Tip()->GetBlockHash() == block.GetHash(), "inactive block");
    }
    if (!blocks.empty()) {
        CheckPayments(config, outputs);
    }
}
