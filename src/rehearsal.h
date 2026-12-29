#pragma once
#include <fs.h>
#include <primitives/block.h>

CBlock VerifyRehearsal(const fs::path &path);
void SelectOfflineBaseParams();
void SelectOfflineRehearsal(const CBlock &block);
