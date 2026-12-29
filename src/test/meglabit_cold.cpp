// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license, see the accompanying COPYING file.
// Only linked into the opt-in, wallet-free, offline historical proof test.
#if !defined(MEGB_COLD_TEST) || !defined(MEGB_OFFLINE_REHEARSAL) || !defined(MEGB_CEREMONY_V2)
#error This test requires the offline v2 proof verifier.
#endif
#include <amount.h>
#include <chain.h>
#include <chainparams.h>
#include <config.h>
#include <miner.h>
#include <pow.h>
#include <shutdown.h>
#include <txmempool.h>
#include <util/time.h>
#include <validation.h>

#include <cstdio>
#include <memory>
#include <stdexcept>

void TestOfflineFirstJob(const Config &config) {
    const auto &params = config.GetChainParams();
    const auto &rules = params.GetConsensus();
    if (!params.MineBlocksOnDemand() || !rules.fPowNoRetargeting ||
        params.GenesisBlock().nBits != 0x1f0fffffU || params.CashAddrPrefix() != "meglabitoffline") {
        throw std::runtime_error("Unexpected offline profile");
    }
    // Respect the node's import and initial synchronization checks.
    for (int i = 0; i < 100 && IsInitialBlockDownload() && !ShutdownRequested(); ++i) {
        MilliSleep(50);
    }
    if (ShutdownRequested() || IsInitialBlockDownload()) {
        throw std::runtime_error("Cold test still in initial download");
    }
    const CBlockIndex *parent = nullptr;
    const CScript sink = CScript() << OP_RETURN;
    auto job = BlockAssembler(config, g_mempool).CreateNewBlock(sink, 1.0, true, &parent);
    if (!job || !parent || (parent->nHeight != 0 && parent->nHeight != 1) ||
        parent->GetAncestor(0)->GetBlockHash() != rules.hashGenesisBlock) {
        throw std::runtime_error("Wrong parent for historical proof");
    }
    auto &block = job->block;
    if (block.hashPrevBlock != parent->GetBlockHash() || block.nBits != 0x1f0fffffU ||
        block.vtx.size() != 1 || !block.vtx.front()->IsCoinBase() ||
        block.vtx.front()->GetValueOut() != 25 * COIN ||
        block.vtx.front()->vout.front().scriptPubKey != sink) {
        throw std::runtime_error("Unexpected offline job");
    }
    if (parent->nHeight == 1) {
        std::printf("COLD_REOPEN %s %s\n", rules.hashGenesisBlock.GetHex().c_str(),
                    parent->GetBlockHash().GetHex().c_str());
        return;
    }
    // Fixed fixture time and an unspendable output for cross-run comparison.
    block.nTime = parent->nTime + 300;
    unsigned int extra = 0;
    IncrementExtraNonce(&block, parent, config, extra);
    for (block.nNonce = 0; block.nNonce < 200000 && !ShutdownRequested(); ++block.nNonce) {
        if (!CheckProofOfWork(block.GetHash(), block.nBits, rules)) {
            continue;
        }
        if (!ProcessNewBlock(config, std::make_shared<const CBlock>(block), true, nullptr)) {
            throw std::runtime_error("Offline candidate rejected");
        }
        LOCK(cs_main);
        if (ChainActive().Height() != 1 || ChainActive().Tip()->GetBlockHash() != block.GetHash()) {
            throw std::runtime_error("Offline candidate is not canonical");
        }
        std::printf("COLD_ACCEPT %s %s\n", rules.hashGenesisBlock.GetHex().c_str(), block.GetHash().GetHex().c_str());
        return;
    }
    throw std::runtime_error("No solution in bounded test range");
}
