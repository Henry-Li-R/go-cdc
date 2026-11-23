#!/usr/bin/env python3
"""Check harness cutpoints against DedupBench's unchanged stream driver."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import subprocess

from build import HERE, build, sha
from evaluate import command, config, cuts, check_lengths, unpack, boundary_digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dedupbench", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=HERE / "artifacts/native-conformance")
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit("Choose a new --out directory")
    args.out.mkdir(parents=True)
    rng = random.Random(20261115)
    samples = []
    for size in (0, 1, 63, 64, 255, 256, 257, 511, 512, 513, 2047, 2048, 4095, 4096, 4097, 16383, 16384, 16385, 65543):
        for pattern in ("random", "zero", "ff", "periodic"):
            data = rng.randbytes(size) if pattern == "random" else bytes(size) if pattern == "zero" else b"\xff"*size if pattern == "ff" else (bytes(range(256))*(size//256+1))[:size]
            path = args.out / f"{size}-{pattern}.bin"
            path.write_bytes(data)
            samples.append({"path": str(path.resolve()), "size": size, "sha256": hashlib.sha256(data).hexdigest()})
    builds = []
    baseline = {}
    for sanitize, unsigned in ((False, False), (False, True), (True, False)):
        binary = build(sanitize, unsigned, args.dedupbench)
        cases = 0
        for algorithm in ("native-ae", "native-ram", "native-fastcdc", "native-rabin"):
            c = config(algorithm, 1024, "none", 1024, args.out.resolve(), args.out / "unused")
            for sample in samples:
                path = sample["path"]
                actual = cuts(binary, c, path, block=7)
                check_lengths(actual, sample["size"], c)
                counted = json.loads(subprocess.check_output(command(binary, "count", c, path), text=True))
                if counted != {"bytes": sample["size"], "chunks": len(actual), "boundary_digest": boundary_digest(actual)}:
                    raise RuntimeError("Resident calibration count differs from buffered native cuts")
                shipped = unpack(subprocess.check_output(command(binary, "native-stream", c, path)))
                if actual != shipped:
                    raise RuntimeError(f"Harness/native stream mismatch: {algorithm}, {path}")
                key = (algorithm, path)
                if key in baseline and actual != baseline[key]:
                    raise RuntimeError("Compiler char/sanitizer build changed native boundaries")
                baseline[key] = actual
                cases += 1
        builds.append({"build": json.loads(binary.with_suffix(".build.json").read_text()), "cases": cases})
        print(f"{binary.name}: {cases} native stream comparisons passed", flush=True)
    summary = {"seed": 20261115, "inputs": samples, "builds": builds, "test_source_sha256": sha(Path(__file__))}
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
