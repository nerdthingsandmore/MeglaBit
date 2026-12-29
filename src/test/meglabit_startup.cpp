// Copyright (c) 2026 The MeglaBit developers
// Distributed under the MIT software license, see the accompanying COPYING file.
#if !defined(MEGB_STARTUP_TEST) || !defined(MEGB_OFFLINE_REHEARSAL) || !defined(MEGB_CEREMONY_V2)
#error Only for the isolated, genesis-only historical startup test.
#endif
#include <chain.h>
#include <chainparams.h>
#include <config.h>
#include <node/blockstorage.h>
#include <rpc/jsonrpcrequest.h>
#include <rpc/server.h>
#include <shutdown.h>
#include <util/system.h>
#include <util/time.h>
#include <validation.h>

#include <cstdio>
#include <stdexcept>

namespace {
int scenario;
void Require(bool ok, const char *reason) {
    if (!ok) throw std::runtime_error(reason);
}
} // namespace

void PrepareStartupTest() {
    // No existing blocks, block imports, configuration or external peers.
    Require(!fs::exists(GetDataDir(false) / "offline-v1"), "Startup test requires a fresh directory");
    scenario = std::getchar();
    Require((scenario == 'F' || scenario == 'B' || scenario == 'S' || scenario == 'W') &&
            std::getchar() == EOF && !std::ferror(stdin), "Unknown startup test");
    const auto &genesis = Params().GenesisBlock();
    const int age = scenario == 'S' ? DEFAULT_MAX_TIP_AGE + 1 :
                    scenario == 'B' ? DEFAULT_MAX_TIP_AGE : 300;
    gArgs.ForceSetArg("-mocktime", std::to_string(genesis.GetBlockTime() + age));
    auto work = GetBlockProof(CBlockIndex(genesis));
    if (scenario == 'W') ++work;
    gArgs.ForceSetArg("-minimumchainwork", work.GetHex());
}

void CheckStartupTest(Config &config, RPCServer &rpc) {
    for (int i = 0; i < 200 && fImporting; ++i) MilliSleep(25);
    const auto &params = config.GetChainParams();
    Require(!params.MineBlocksOnDemand() && !params.GetConsensus().fPowAllowMinDifficultyBlocks &&
            !ShutdownRequested() && !fImporting && !fReindex, "Wrong startup state");
    const auto &genesis = params.GenesisBlock();
    const auto age = GetTime() - genesis.GetBlockTime();
    const bool hold = scenario == 'S' || scenario == 'W';
    {
        LOCK(cs_main);
        const auto *tip = ChainActive().Tip();
        Require(tip && tip->nHeight == 0 && tip->GetBlockHash() == genesis.GetHash(), "Expected only genesis");
        Require((tip->nChainWork < nMinimumChainWork) == (scenario == 'W') &&
                (age > nMaxTipAge) == (scenario == 'S') && nMaxTipAge == 86400, "Wrong test condition");
    }
    Require(IsInitialBlockDownload() == hold, "Initial download status mismatch");
    JSONRPCRequest request;
    request.strMethod = "getblocktemplate";
    request.params.setArray();
    auto denied = [&](RPCErrorCode code) {
        try {
            rpc.ExecuteCommand(config, request);
        } catch (const JSONRPCError &err) {
            Require(err.code == code, "Unexpected job refusal");
            return;
        }
        throw std::runtime_error("Unexpected disconnected job");
    };
    Require(!config.GetAllowUnconnectedMining(), "Expected peer requirement");
    denied(RPC_CLIENT_NOT_CONNECTED);
    // Exercise the existing explicit offline option in memory for this test only.
    config.SetAllowUnconnectedMining(true);
    if (hold) {
        denied(RPC_CLIENT_IN_INITIAL_DOWNLOAD);
        std::printf("HELD %c %lld\n", scenario, static_cast<long long>(age));
    } else {
        try {
            const auto job = rpc.ExecuteCommand(config, request);
            Require(job.at("height").get_int() == 1 &&
                    job.at("previousblockhash").get_str() == genesis.GetHash().GetHex() &&
                    job.at("bits").get_str() == "1a0266e4" &&
                    job.at("coinbasevalue").get_int64() == 2500000000LL &&
                    job.at("transactions").empty(), "Invalid first job");
            std::printf("READY %c %lld %s\n", scenario, static_cast<long long>(age), UniValue::stringify(job).c_str());
        } catch (const JSONRPCError &err) {
            throw std::runtime_error("First job refused " + std::to_string(err.code));
        }
    }
    config.SetAllowUnconnectedMining(false);
    denied(RPC_CLIENT_NOT_CONNECTED);
}
