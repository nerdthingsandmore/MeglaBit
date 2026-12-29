#!/usr/bin/env python3
"""Check BCHN/MEGB copied chain-data rejection using disposable local fixtures."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--fork", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    binaries = {"bchn": args.upstream.resolve(), "megb": args.fork.resolve()}
    results = {"binary_sha256": {key: hashlib.sha256(path.read_bytes()).hexdigest()
                                 for key, path in binaries.items()}}

    def run(binary, datadir, label):
        command = [str(binary), "-regtest", f"-datadir={datadir.resolve()}",
                   "-listen=0", "-server=0", "-disablewallet", "-dnsseed=0",
                   "-discover=0", "-listenonion=0", "-maxconnections=0",
                   "-stopafterblockimport", "-printtoconsole=1"]
        result = subprocess.run(command, capture_output=True, text=True, timeout=90)
        (args.output / f"{label}.log").write_text(result.stdout + result.stderr)
        results[label] = {"command": command, "exit_code": result.returncode}
        return result

    for name, binary in binaries.items():
        datadir = args.output / name
        datadir.mkdir()
        result = run(binary, datadir, f"initialize-{name}")
        # stopafterblockimport can request shutdown before AppInitMain returns,
        # producing status 1 despite a completed genesis import and clean stop.
        # Verify the exact initialization markers rather than masking any error.
        expected_genesis = {"bchn": "0f9188f13cb7b2c71f2a335e3a4fc328bf5beb436012afca590b1a11466e2206",
                            "megb": "7a6e4d7e0a7c97071c2ca945dc5a9be1e8f476171eabdd819b2af84ba1636c39"}[name]
        assert result.returncode in (0, 1), f"{name} fixture process failed"
        assert f"UpdateTip: new best={expected_genesis} height=0" in result.stdout
        assert "Stopping after block import" in result.stdout
        assert "Shutdown: done" in result.stdout
        assert "Error:" not in result.stderr
        assert (datadir / "regtest" / "blocks" / "index").is_dir()
    for binary_name, data_name in [("megb", "bchn"), ("bchn", "megb")]:
        result = run(binaries[binary_name], args.output / data_name,
                     f"reject-{binary_name}-on-{data_name}")
        assert result.returncode != 0
        assert "Incorrect or no genesis block found" in result.stdout + result.stderr
    results["passed"] = True
    (args.output / "result.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
