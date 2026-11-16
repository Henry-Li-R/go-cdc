#!/usr/bin/env python3
"""Generate deterministic Go oracles and verify both native RepMaxCDC ports."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import struct
import subprocess
import time

from build import HERE, ROOT, build, sha


def oracle(requests, output):
    command = ["go", "run", "./cpp-eval/oracle"]
    request_path = output.with_suffix(".requests.jsonl")
    request_path.write_text("".join(json.dumps(q) + "\n" for q in requests))
    with request_path.open() as source, output.open("w") as destination:
        subprocess.run(command, stdin=source, stdout=destination, check=True, cwd=ROOT)
    return command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "artifacts/conformance")
    parser.add_argument("--real-manifest", type=Path)
    parser.add_argument("--fuzz-cases", type=int, default=300)
    parser.add_argument("--dedupbench", type=Path)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit("Choose a new --out directory to preserve raw artifacts")
    args.out.mkdir(parents=True)
    data_dir = args.out / "inputs"
    data_dir.mkdir()
    rng = random.Random(0x5245504D4158)
    requests, inputs = [], {}

    def save(data):
        digest = hashlib.sha256(data).hexdigest()
        path = data_dir / (digest + ".bin")
        if digest not in inputs:
            path.write_bytes(data)
            inputs[digest] = {"path": str(path.resolve()), "size_bytes": len(data), "sha256": digest}
        return str(path.resolve())

    for n in (64, 65, 127, 257, 2048):
        for h in (0, 1, n-1, n, 2*n-3, 2*n-2, 2*n-1, 8*n):
            peek = 2*n+h
            for size in sorted({0, 1, 63, n-1, n, n+1, 2*n-1, 2*n, 2*n+1, 3*n-1, peek-1, peek, peek+1, 3*peek+7}):
                for pattern in ("random", "zero", "ff", "periodic", "ramp"):
                    if pattern == "random":
                        data = rng.randbytes(size)
                    elif pattern == "zero":
                        data = bytes(size)
                    elif pattern == "ff":
                        data = b"\xff" * size
                    else:
                        period = b"\x00\x01\xff\x80\x81\x7f" if pattern == "periodic" else bytes(range(256))
                        data = (period * (size//len(period)+1))[:size]
                    path = save(data)
                    # Seeded/default matrices each cover all policies, lengths and patterns.
                    seeds = (None, "", "RepMax C++ parity 🧪")
                    seed = seeds[len(requests) % len(seeds)]
                    requests.append({"path": path, "n": n, "h": h, "seed": seed,
                                     "buffer": peek + len(requests) % 2,
                                     "block": (1, 7, 4096)[len(requests) % 3]})
    for i in range(args.fuzz_cases):
        n = rng.randrange(64, 4097)
        h = rng.randrange(0, 8*n+1)
        size = rng.randrange(0, 24*n)
        data = rng.randbytes(size)
        if i % 3 == 0:
            period = rng.randbytes(rng.randrange(1, 80))
            data = (period * (size//len(period)+1))[:size]
        requests.append({"path": save(data), "n": n, "h": h, "seed": f"fuzz-{i}", "block": 7})

    real_inputs = []
    if args.real_manifest:
        manifest = json.loads(args.real_manifest.read_text())
        for entry in manifest["inputs"]:
            # Explicit prefix fixtures, not claims about full-corpus equivalence.
            path = Path(entry["path"])
            with path.open("rb") as source:
                data = source.read(1024*1024)
            prefix = save(data)
            real_inputs.append({"source": str(path), "source_size_bytes": path.stat().st_size,
                                "prefix_size_bytes": len(data), "prefix_sha256": sha(prefix)})
            for n in (2048, 6124):
                for h in (0, n, 2*(n-1), 8*n):
                    requests.append({"path": prefix, "n": n, "h": h, "seed": None, "block": 4096})
    (args.out / "inputs.json").write_text(json.dumps(list(inputs.values()), indent=2) + "\n")
    raw = args.out / "go-oracles.jsonl"
    started = time.time()
    print(f"Generating {len(requests)} Go simple/optimized oracle pairs", flush=True)
    oracle_command = oracle(requests, raw)
    fixtures = args.out / "fixtures.bin"
    with raw.open() as responses, fixtures.open("wb") as binary:
        binary.write(b"CDC1")
        count = 0
        for line in responses:
            response = json.loads(line)
            q = response["request"]
            data = Path(q["path"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != response["sha256"]:
                raise RuntimeError("Oracle input changed")
            lengths = response["lengths"]
            # Independently validate stored chunk SHA-256 against input bytes.
            offset = 0
            for length, digest in zip(lengths, response["chunk_sha256"], strict=True):
                if hashlib.sha256(data[offset:offset+length]).hexdigest() != digest:
                    raise RuntimeError("Oracle chunk hash mismatch")
                offset += length
            if offset != len(data):
                raise RuntimeError("Oracle reconstruction failed")
            binary.write(struct.pack("<QQQQ", q["n"], q["h"], len(data), len(lengths)))
            binary.write(struct.pack("<256Q", *(int(v, 16) for v in response["gear"])))
            binary.write(struct.pack(f"<{len(lengths)}Q", *lengths))
            binary.write(data)
            count += 1
    if count != len(requests):
        raise RuntimeError("Missing oracle responses")
    builds = []
    for sanitize, unsigned in ((False, False), (False, True), (True, False)):
        binary = build(sanitize, unsigned, args.dedupbench)
        command = [str(binary), "verify", str(fixtures)]
        print(f"Verifying {binary.name}", flush=True)
        result = subprocess.check_output(command, text=True)
        (args.out / (binary.name + ".log")).write_text(result)
        metadata = json.loads(binary.with_suffix(".build.json").read_text())
        builds.append({"command": command, "build": metadata, "result": json.loads(result)})
    summary = {"schema": 1, "seed": "0x5245504d4158", "cases": count,
               "oracle_command": oracle_command, "go_version": subprocess.check_output(["go", "version"], text=True).strip(),
               "oracle_sha256": sha(raw), "fixtures_sha256": sha(fixtures), "real_prefixes": real_inputs,
               "elapsed_seconds": time.time()-started, "builds": builds,
               "source_sha256": {str(p.relative_to(ROOT)): sha(p) for p in
                                  [ROOT / "rep_max_content_defined_chunker.go", ROOT / "simple_rep_max_content_defined_chunker.go",
                                   ROOT / "gear_table.go", HERE / "oracle/main.go", HERE / "verify.py"]}}
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"cases": count, "builds_passed": len(builds), "summary": str(args.out / "summary.json")}))


if __name__ == "__main__":
    main()
