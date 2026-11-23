#!/usr/bin/env python3
"""Build the C++ runner locally, optionally linking actual native DedupBench code."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build(sanitize=False, unsigned_char=False, dedupbench=None, instrumented=False):
    compiler = shlex.split(os.environ.get("CXX", "c++"))
    version = subprocess.check_output(compiler + ["--version"], text=True)
    flags = ["-std=c++17", "-O3", "-Wall", "-Wextra", "-Wpedantic",
             "-fsigned-char" if not unsigned_char else "-funsigned-char"]
    sources = [HERE / "runner.cpp"]
    originals = []
    includes, link, native_headers = [], [], []
    if dedupbench:
        dedupbench = Path(dedupbench).resolve()
        flags += ["-DWITH_DEDUPBENCH", "-Wno-unused-parameter",
                  "-U__ARM_NEON", "-U__ARM_NEON__"]
        flags += (["-fno-vectorize", "-fno-slp-vectorize"] if "clang" in version.lower()
                  else ["-fno-tree-vectorize", "-fno-tree-slp-vectorize"])
        sources += [dedupbench / "dedup/src/chunking" / (s + ".cpp") for s in
                    ("chunking_common", "avx_chunking_common", "ae_chunking", "ram_chunking", "fastcdc", "rabins_chunking")]
        sources += sorted((dedupbench / "dedup/src/config").glob("*.cpp"))
        sources += [dedupbench / "dedup/src/hashing" / (s + ".cpp") for s in ("hash", "sha256_hashing")]
        for directory in ("chunking", "config", "hashing"):
            includes += ["-I", str(dedupbench / "dedup/include" / directory)]
        native_headers = sorted((dedupbench / "dedup/include").rglob("*.hpp"))
        link = ["-lcrypto"]
        for base in (Path("/opt/homebrew/opt/openssl@3"), Path("/usr/local/opt/openssl@3")):
            if base.exists():
                includes += ["-I", str(base / "include")]
                link = ["-L", str(base / "lib"), "-lcrypto"]
                break
    if instrumented:
        flags += ["-DCDC_COUNT_WORK"]
        includes += ["-I", str(HERE)]
        copies = HERE / "build/work-sources"
        copies.mkdir(parents=True, exist_ok=True)
        for i, source in enumerate(sources):
            if source.name not in ("fastcdc.cpp", "rabins_chunking.cpp"):
                continue
            text = source.read_text()
            needle = ("fp = (fp << 1) + GEAR_TABLE[static_cast<uint8_t>(data[i])];" if source.name == "fastcdc.cpp"
                      else "char b = *buf++;")
            count = 2 if source.name == "fastcdc.cpp" else 1
            if text.count(needle) != count:
                raise RuntimeError("Upstream instrumentation site changed; review before building: "+str(source))
            event = "CDC_HASH_INPUT(data+i); " if source.name == "fastcdc.cpp" else "CDC_HASH_INPUT(buf); "
            copied = copies/source.name
            copied.write_text('#include "work.hpp"\n'+text.replace(needle, event+needle))
            originals.append(source)
            sources[i] = copied
    if sanitize:
        flags += ["-O1", "-g", "-fsanitize=address,undefined", "-fno-omit-frame-pointer"]
    name = "runner" + ("-native" if dedupbench else "") + ("-work" if instrumented else "") + ("-sanitized" if sanitize else "") + ("-unsigned" if unsigned_char else "")
    output = HERE / "build" / name
    output.parent.mkdir(exist_ok=True)
    command = compiler + flags + includes + list(map(str, sources)) + link + ["-o", str(output)]
    subprocess.run(command, check=True)
    recorded = sources + originals + [HERE / "repmax.hpp", HERE / "maxcdc.hpp", HERE / "work.hpp", HERE / "build.py"] + native_headers
    metadata = {"command": command, "compiler": version, "sanitize": sanitize,
                "unsigned_char": unsigned_char, "binary_sha256": sha(output),
                "instrumented": instrumented,
                "sources": {str(p): sha(p) for p in recorded},
                "go_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()}
    if dedupbench:
        metadata["dedupbench_commit"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=dedupbench, text=True).strip()
        metadata["dedupbench_status"] = subprocess.check_output(["git", "status", "--porcelain"], cwd=dedupbench, text=True)
    output.with_suffix(".build.json").write_text(json.dumps(metadata, indent=2) + "\n")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--unsigned-char", action="store_true")
    parser.add_argument("--dedupbench", type=Path)
    parser.add_argument("--instrumented", action="store_true", help="Untimed hash-input counters; bench mode is rejected")
    args = parser.parse_args()
    print(build(args.sanitize, args.unsigned_char, args.dedupbench, args.instrumented))
