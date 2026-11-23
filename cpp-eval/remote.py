#!/usr/bin/env python3
"""Run the frozen, serial full-file native matrix on an already prepared host.

Run from this checkout with a compatible Go toolchain on PATH. The base directory
contains kit/{vmdk,source-history,source-calibration}.json and the immutable data.
Preflight verification must finish before this driver is started.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from build import ROOT, HERE, build, sha

TARGETS = [512, 1024, 2048, 4096, 8192, 16384, 32768]
HORIZONS = "zero,n,sync,4n,8n,16n"


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--cpu", type=int, default=2)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--resume", action="store_true", help="Reuse passing smoke/completed target stages; never overwrite partial target output")
    args = parser.parse_args()
    base = args.base.resolve()
    out = base / "results"
    os.chdir(ROOT)
    os.sched_setaffinity(0, {args.cpu})
    environment = {"created_unix": time.time(), "cpu_affinity": sorted(os.sched_getaffinity(0)),
                   "commands": {}, "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                   "source_status": subprocess.check_output(["git", "status", "--porcelain"], text=True),
                   "sources": {str(p.relative_to(ROOT)): sha(p) for p in HERE.glob("*.py")}}
    for command in (["lscpu"], ["free", "-b"], ["df", "-B1", str(base)], ["uname", "-a"],
                    ["go", "version"], ["c++", "--version"], ["uptime"],
                    ["ps", "-eo", "user,pid,pcpu,pmem,comm", "--sort=-pcpu"]):
        environment["commands"][" ".join(command)] = subprocess.check_output(command, text=True)
    for name in ("scaling_governor", "scaling_driver", "scaling_min_freq", "scaling_max_freq"):
        path = Path(f"/sys/devices/system/cpu/cpu{args.cpu}/cpufreq/{name}")
        environment[name] = path.read_text().strip() if path.exists() else "unavailable"
    environment_path = out / ("preparation-environment.json" if args.prepare_only else "environment.json")
    write(out / f"resume-environment-{time.time_ns()}.json" if args.resume else environment_path, environment)
    if args.prepare_only:
        checks = []
        for manifest in ("vmdk", "source-history"):
            for entry in json.loads((base / "kit" / (manifest+".json")).read_text())["inputs"]:
                path = Path(entry["path"])
                if not path.exists() and path.suffix == ".tar":
                    archive = path.with_suffix(".tar.xz")
                    with path.open("xb") as destination:
                        subprocess.run(["xz", "-dc", str(archive)], stdout=destination, check=True)
                if path.stat().st_size != entry["size_bytes"] or sha(path) != entry["sha256"]:
                    raise RuntimeError("Dataset integrity failure: "+str(path))
                checks.append(entry)
                print("Verified", path, flush=True)
        write(out / "input-integrity.json", {"pass": True, "inputs": checks})
        return
    integrity = json.loads((out / "input-integrity.json").read_text())
    if not integrity["pass"]:
        raise RuntimeError("Input preparation did not pass")
    verification = json.loads((out / "repmax-conformance/summary.json").read_text())
    native = json.loads((out / "native-conformance/summary.json").read_text())
    if len(verification["builds"]) != 3 or len(native["builds"]) != 3:
        raise RuntimeError("Missing preflight build modes")
    plan = {"goal": "Reproduce and assess the bundled RepMaxCDC paper's results; explicitly separate aligned properties from workload/implementation extensions",
            "paper": "Ed Schouten, Content-Defined Chunking with tight chunk size bounds, August 2026",
            "paper_sha256": sha(ROOT / "papers/cdc.pdf"),
            "targets": TARGETS, "horizons": HORIZONS.split(","), "repeats": 5,
            "primary_repmax": "reference", "native_baselines": ["AE-Max", "RAM", "FastCDC", "Rabin"],
            "controls": ["conventional fixed-size", "reserved-tail RepMax h=0", "whole-file"],
            "calibration": {"vmdk": "same-corpus descriptive", "source": "first two official tars; freeze for four-release history; separately audit held-out pair"},
            "calibration_engine": "count-only resident next-cut; selected counts checked against complete quality cuts",
            "mean_tolerance": 0.01, "index_entry_cap": 16000000,
            "paper_prediction": "Untuned reference h=8n, n=round(target*0.7475979202534114); test mean drift separately from calibrated settings",
            "refill_checks": "Supplemental 1 MiB prefixes only; complete quality cuts and full-input Go parity at all selected settings",
            "timing": "Full-file resident loops; one warmup; five shuffled repeats; exclude I/O, buffering, SHA256, dedup and output; include dispatch, bounds checks, boundary digest",
            "cpu_affinity": [args.cpu], "cache": "warm resident; OS page cache uncontrolled; frequency and SMT not disabled",
            "resource_budget": "One evaluator/audit at a time; 16 million exact-index entries; 125 GiB host RAM; shared inputs; local root filesystem; no raw expansion",
            "order": [[workload, target] for target in TARGETS for workload in ("vmdk", "source")]}
    plan_path = out / "plan.json"
    if plan_path.exists() and json.loads(plan_path.read_text()) != plan:
        raise RuntimeError("Existing plan differs; preserve it")
    write(plan_path, plan)
    binary = build(dedupbench=base / "dedup-bench")
    stages = json.loads((out / "stages.json").read_text()) if args.resume and (out / "stages.json").exists() else []

    def run(command, log):
        start = time.time()
        print("Running", " ".join(map(str, command)), flush=True)
        with log.open("x") as output:
            process = subprocess.Popen(list(map(str, command)), stdout=output, stderr=subprocess.STDOUT)
            _, status, usage = os.wait4(process.pid, 0)
            process.returncode = os.waitstatus_to_exitcode(status)
        stage = {"command": list(map(str, command)), "started_unix": start, "elapsed_seconds": time.time()-start,
                 "returncode": process.returncode, "peak_rss_bytes": usage.ru_maxrss*1024,
                 "user_seconds": usage.ru_utime, "system_seconds": usage.ru_stime, "log": str(log)}
        stages.append(stage)
        write(out / "stages.json", stages)
        if process.returncode:
            raise RuntimeError("Stage failed: "+str(log))

    # Exercise frozen subset calibration, shared full inputs and the legacy
    # both-implementation matrix before spending full-corpus passes.
    smoke_inputs = json.loads((out / "smoke-count/inputs.json").read_text())[:4]
    smoke_manifest, smoke_calibration = out / "smoke-transfer-inputs.json", out / "smoke-transfer-calibration.json"
    write(smoke_manifest, {"inputs": smoke_inputs})
    write(smoke_calibration, {"inputs": smoke_inputs[:2]})
    smoke_case = out / "smoke-transfer"
    if args.resume:
        smoke_audit = json.loads((smoke_case / "audit-go-summary.json").read_text())
        if not smoke_audit["pass"] or smoke_audit["results_sha256"] != sha(smoke_case / "results.json"):
            raise RuntimeError("Cannot resume without passing transfer smoke audit")
    else:
        run([sys.executable, HERE / "evaluate.py", "--manifest", smoke_manifest,
             "--calibration-manifest", smoke_calibration, "--dedupbench", base / "dedup-bench",
             "--runner", binary, "--out", smoke_case, "--prefix-bytes", "0", "--reuse-inputs",
             "--target", "512", "--repeats", "1"], out / "smoke-transfer.log")
        run([sys.executable, HERE / "audit.py", smoke_case / "results.json", "--go-oracle-summary"], out / "smoke-transfer-audit.log")
    # Render all report branches from audited real prefixes before the long
    # matrix. Mirrored workload labels here are only a figure smoke fixture.
    report_smoke = out / "smoke-report"
    if args.resume:
        if not (report_smoke / "REPORT.md").exists():
            raise RuntimeError("Cannot resume without passing figure smoke check")
    else:
        report_smoke.mkdir()
        write(report_smoke / "plan.json", dict(plan, targets=[512], order=[["vmdk", 512], ["source", 512]]))
        (report_smoke / "vmdk-512").symlink_to(out / "smoke-count", target_is_directory=True)
        (report_smoke / "source-512").symlink_to(out / "smoke-count", target_is_directory=True)
        (report_smoke / "SMOKE-ONLY.txt").write_text("Mirrored real prefix results for report rendering checks only. Not full-workload evidence.\n")
        run([sys.executable, HERE / "report.py", report_smoke], out / "smoke-report.log")

    for workload, target in plan["order"]:
        case = out / f"{workload}-{target}"
        if args.resume and (case / "audit-go-summary.json").exists():
            audit = json.loads((case / "audit-go-summary.json").read_text())
            if audit["pass"] and audit["results_sha256"] == sha(case / "results.json"):
                print("Preserving completed target", case, flush=True)
                continue
            raise RuntimeError("Completed target audit is invalid")
        manifest = base / "kit" / ("vmdk.json" if workload == "vmdk" else "source-history.json")
        command = [sys.executable, HERE / "evaluate.py", "--manifest", manifest, "--dedupbench", base / "dedup-bench",
                   "--out", case, "--runner", binary, "--prefix-bytes", "0", "--reuse-inputs",
                   "--target", target, "--repmax-implementation", "reference", "--horizons", HORIZONS,
                   "--paper-prediction",
                   "--repeats", "5", "--max-index-entries", "16000000", "--refill-check-bytes", "1048576",
                   "--machine-note", "CloudLab AMD EPYC 7302P, 125 GiB RAM, Ubuntu 22.04; pinned CPU "+str(args.cpu)+"; environment.json records full details"]
        if workload == "source":
            command += ["--calibration-manifest", base / "kit/source-calibration.json"]
        run(command, out / f"{workload}-{target}.log")
        run([sys.executable, HERE / "audit.py", case / "results.json", "--go-oracle-summary"], out / f"{workload}-{target}-audit.log")
    run([sys.executable, HERE / "report.py", out], out / "report.log")
    write(out / "complete.json", {"pass": True, "completed_unix": time.time(), "plan_sha256": sha(plan_path),
                                  "results": {str(p.relative_to(out)): sha(p) for p in out.glob("*-*/results.json")}})


if __name__ == "__main__":
    main()
