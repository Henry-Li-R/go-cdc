#!/usr/bin/env python3
"""Prepare and run a bounded, resumable four-workload comparison.

This never downloads data, installs software, or contacts a remote host. A run
requires four explicit, verified dataset manifests and fresh pilot evidence.
"""
import argparse
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import random
import shutil
import signal
import subprocess
import sys
import time

from build import HERE, ROOT, sha
from policies import ALGORITHMS, HORIZONS
from evaluate import command as runner_command

DATASETS = ("CODE", "DEB", "LNX", "WEB")
TARGETS = (512, 1024, 2048, 4096, 8192, 16384, 32768)
CORE = [dict(id="repmax-h8", algorithm="repmax", horizon="8n"),
        dict(id="maxcdc-r2p5", algorithm="maxcdc-reference", maxcdc_ratio=2.5),
        *[dict(id=a, algorithm="native-"+a) for a in ("ae", "ram", "fastcdc", "rabin")],
        dict(id="fixed", algorithm="fixed")]


def active_datasets(plan):
    """Workloads that will run. A missing category must be declared with a reason."""
    return tuple(d for d in DATASETS if d not in plan.get("unavailable_datasets", {}))


def write(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix+".tmp")
    temporary.write_text(json.dumps(value, indent=2)+"\n")
    temporary.replace(path)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def template():
    return {"schema": 1, "purpose": "Algorithm comparison; collaborator plots are unverified references",
            "datasets": {name: {"manifest": None} for name in DATASETS},
            "targets": list(TARGETS), "minimum_targets": [512, 8192, 32768], "methods": CORE,
            "repeats": 5, "mean_tolerance": .01, "max_calibration_trials": 24,
            "rolling_hash_work": True,
            "job_order_seed": 20261123,
            "early_configuration_jobs": [f"{d}-8192-{group}-{method}" for d in ("CODE", "DEB")
                                         for group, method in (("horizon", "h-n"), ("max-ratio", "r1"),
                                                               ("fastcdc-policy", "paper-fastcdc"),
                                                               ("fixed-minimum-horizon", "h-n"),
                                                               ("fixed-minimum-horizon", "h-8n"))],
            "validation": {"repmax": None, "native": None, "preparation": None},
            "index_backend": "sqlite", "max_index_entries": 0,
            "max_index_bytes": 8*1024**3,
            "limits": {"window_seconds": 21600, "reserve_seconds": 5400,
                       "setup_seconds": 1800, "job_timeout_seconds": 120,
                       "pilot_slowdown_factor": 2.0, "ram_bytes": 96*1024**3,
                       "free_disk_bytes": 100*1024**3, "refill_check_bytes": 1048576},
            "diagnostics": [
                {"id": "horizon", "datasets": ["CODE", "DEB"], "targets": [2048, 8192],
                 "methods": [dict(id="h-"+h, algorithm="repmax", horizon=h) for h in HORIZONS]},
                {"id": "fixed-minimum-horizon", "datasets": ["CODE", "DEB"], "targets": [2048, 8192],
                 "methods": [dict(id="h-"+h, algorithm="repmax", horizon=h, fixed_minimum_only=True) for h in HORIZONS]},
                {"id": "max-ratio", "datasets": ["CODE", "DEB"], "targets": [2048, 8192],
                 "methods": [dict(id="r"+str(r).replace(".", "p"), algorithm="maxcdc-reference", maxcdc_ratio=r)
                             for r in (1, 1.5, 2, 2.5, 3, 4, 8, 16)]},
                {"id": "fastcdc-policy", "datasets": ["CODE", "DEB"], "targets": [2048, 8192],
                 "methods": [dict(id=p, algorithm="native-fastcdc", native_profile=p)
                             for p in ("native", "paper-fastcdc")]},
                {"id": "repmax-implementation", "datasets": list(DATASETS), "targets": [8192],
                 "methods": [dict(id="both", algorithm="repmax", horizon="8n", implementation="both")]},
                {"id": "untuned-mean", "datasets": list(DATASETS), "targets": list(TARGETS),
                 "methods": [dict(id="parking", algorithm="repmax", horizon="8n", paper_prediction=True)]}],
            "notes": ["Stage data/adapters before the reservation; pilot on the actual host before admitting the main matrix.",
                      "paper-fastcdc aligns normalization/bounds, not native Gear/mask conventions.",
                      "The minimum package is planned coverage, not a completion guarantee."]}


def load_plan(path):
    path = Path(path).resolve()
    plan = json.loads(path.read_text())
    if plan.get("schema") != 1 or set(plan.get("datasets", {})) != set(DATASETS):
        raise ValueError("Plan must explicitly include CODE, DEB, LNX and WEB")
    if (plan["targets"] != list(TARGETS) or not plan["minimum_targets"] or
            len(set(plan["minimum_targets"])) != len(plan["minimum_targets"]) or not set(plan["minimum_targets"]).issubset(TARGETS)):
        raise ValueError("Preserve the seven common means and declare minimum targets")
    unavailable = plan.get("unavailable_datasets", {})
    if (not isinstance(unavailable, dict) or not set(unavailable) <= set(DATASETS) or len(unavailable) >= len(DATASETS)
            or any(not isinstance(v, str) or len(v) < 20 for v in unavailable.values())
            or any(plan["datasets"][k].get("manifest") for k in unavailable)):
        raise ValueError("unavailable_datasets must name categories with a written reason and no manifest")
    limits = plan["limits"]
    if not 0 < limits["window_seconds"] <= 21600 or not 0 < limits["reserve_seconds"] < limits["window_seconds"]:
        raise ValueError("Session/reserve exceeds the six-hour budget")
    if any(not isinstance(limits[k], (int, float)) or not math.isfinite(limits[k]) or limits[k] <= 0
           for k in ("job_timeout_seconds", "setup_seconds", "ram_bytes", "free_disk_bytes", "pilot_slowdown_factor")):
        raise ValueError("Invalid resource/deadline limits")
    if limits["pilot_slowdown_factor"] < 2 or plan["repeats"] < 5 or not 0 < plan["mean_tolerance"] <= .01:
        raise ValueError("Use >=2x pilot allowance, >=5 repeats and <=1% mean tolerance")
    if not 3 <= plan["max_calibration_trials"] <= 64 or plan["index_backend"] not in ("memory", "sqlite"):
        raise ValueError("Invalid calibration/index policy")
    if plan["max_index_entries"] < 0 or plan["max_index_bytes"] <= 0 or (plan["index_backend"] == "memory" and not plan["max_index_entries"]):
        raise ValueError("Explicit index resource caps required")
    for method in plan["methods"] + [m for d in plan["diagnostics"] for m in d["methods"]]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", method["id"]) or method["algorithm"] not in ALGORITHMS:
            raise ValueError("Invalid method identifier/algorithm")
        if method.get("horizon", "8n") not in HORIZONS or method.get("implementation", "reference") not in ("reference", "both"):
            raise ValueError("Invalid horizon/implementation")
        if method.get("native_profile", "native") not in ("native", "paper-fastcdc"):
            raise ValueError("Invalid native policy profile")
        if not math.isfinite(method.get("maxcdc_ratio", 2.5)) or method.get("maxcdc_ratio", 2.5) < 1:
            raise ValueError("Invalid MaxCDC ratio")
    return path, plan


def jobs(plan):
    result = []
    rng = random.Random(plan.get("job_order_seed", 20261123))
    ordered = plan["minimum_targets"] + [t for t in plan["targets"] if t not in plan["minimum_targets"]]
    for target in ordered:
        for dataset in active_datasets(plan):
            methods = list(plan["methods"])
            rng.shuffle(methods)
            for method in methods:
                result.append(dict(id=f"{dataset}-{target}-{method['id']}", dataset=dataset, target=target,
                                   minimum=target in plan["minimum_targets"], group="core", method=method))
    for diagnostic in plan["diagnostics"]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", diagnostic["id"]):
            raise ValueError("Invalid diagnostic identifier")
        for target in diagnostic["targets"]:
            for dataset in diagnostic["datasets"]:
                if dataset not in DATASETS or target not in TARGETS:
                    raise ValueError("Invalid diagnostic workload/target")
                if dataset not in active_datasets(plan):
                    continue
                for method in diagnostic["methods"]:
                    result.append(dict(id=f"{dataset}-{target}-{diagnostic['id']}-{method['id']}", dataset=dataset,
                                       target=target, minimum=False, group=diagnostic["id"], method=method))
    if len({j["id"] for j in result}) != len(result):
        raise ValueError("Duplicate job identifiers")
    early = plan.get("early_configuration_jobs", [])
    by_id = {j["id"]: j for j in result}
    if len(set(early)) != len(early) or any(identifier not in by_id or by_id[identifier]["minimum"] for identifier in early):
        raise ValueError("Invalid early optional configuration jobs")
    return [j for j in result if j["minimum"]] + [by_id[identifier] for identifier in early] + [j for j in result if not j["minimum"] and j["id"] not in early]


def dataset_manifest(plan_path, spec, name, verify=True):
    if not spec.get("manifest"):
        raise ValueError(name+": no dataset manifest supplied")
    path = Path(spec["manifest"])
    path = path if path.is_absolute() else plan_path.parent/path
    data = json.loads(path.read_text())
    if data.get("dataset") != name or not data.get("representation") or not data.get("source") or not data.get("scope"):
        raise ValueError(name+": declare dataset, representation, source and scope")
    for group in ("inputs", "calibration_inputs"):
        if not data.get(group):
            raise ValueError(name+": missing "+group)
        for entry in data[group]:
            p = Path(entry["path"])
            p = p if p.is_absolute() else path.parent/p
            entry["path"] = str(p.resolve())
            if not entry.get("name") or not isinstance(entry["size_bytes"], int) or entry["size_bytes"] < 0 or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
                raise ValueError(name+": invalid input metadata")
            if verify and (p.stat().st_size != entry["size_bytes"] or sha(p) != entry["sha256"]):
                raise ValueError(name+": input bytes differ from manifest: "+str(p))
        if len({e["path"] for e in data[group]}) != len(data[group]):
            raise ValueError(name+": repeated path in "+group)
    train = {e["sha256"] for e in data["calibration_inputs"]}
    if train & {e["sha256"] for e in data["inputs"]}:
        raise ValueError(name+": calibration/evaluation contents overlap; use a separate descriptive protocol instead")
    if not sum(e["size_bytes"] for e in data["inputs"]) or not sum(e["size_bytes"] for e in data["calibration_inputs"]):
        raise ValueError(name+": empty calibration/evaluation corpus")
    data["manifest_path"], data["manifest_sha256"] = str(path.resolve()), sha(path)
    return data


def readiness(plan_path, plan, runner=None, pilot=None, scratch=None, work_runner=None):
    issues, datasets, warnings = [], {}, []
    for name, reason in plan.get("unavailable_datasets", {}).items():
        warnings.append(f"{name} declared unavailable and excluded: {reason}")
    for name in active_datasets(plan):
        try:
            datasets[name] = dataset_manifest(plan_path, plan["datasets"][name], name)
            if name == "CODE" and len(set(datasets[name].get("families", []))) < 2:
                warnings.append("CODE currently covers one source project; report this narrower scope")
        except (OSError, ValueError, KeyError) as error:
            issues.append(str(error))
    all_jobs = jobs(plan)
    minimum = [j for j in all_jobs if j["minimum"]]
    limits = plan["limits"]
    minimum_seconds = len(minimum)*limits["job_timeout_seconds"]+limits["setup_seconds"]
    admission_seconds = limits["window_seconds"]-limits["reserve_seconds"]
    if minimum_seconds > admission_seconds:
        issues.append("Minimum package exceeds admission window at declared job timeouts")
    largest = max((e["size_bytes"] for d in datasets.values() for g in ("inputs", "calibration_inputs") for e in d[g]), default=0)
    identities = [{e["sha256"] for g in ("inputs", "calibration_inputs") for e in d[g]} for d in datasets.values()]
    if any(a & b for i, a in enumerate(identities) for b in identities[i+1:]):
        issues.append("Workload categories share identical whole-file contents; verify their manifests")
    # Resident C++ still loads one file; mapped Python auditing never loads the
    # whole corpus. Pilot RSS must also be checked because length lists/indexes
    # and adversarial tiny chunks are not bounded by input bytes alone.
    if 3*largest > limits["ram_bytes"]:
        issues.append("Largest resident input exceeds conservative RAM budget")
    if scratch and shutil.disk_usage(scratch).free < limits["free_disk_bytes"]:
        issues.append("Insufficient free scratch disk")
    metadata = None
    if not runner:
        issues.append("No verified native runner supplied")
    else:
        try:
            metadata = json.loads(Path(runner).with_suffix(".build.json").read_text())
            if metadata["sanitize"] or metadata.get("instrumented") or sha(runner) != metadata["binary_sha256"]:
                raise ValueError("Runner is sanitized, instrumented or changed")
            for p, digest in metadata["sources"].items():
                if sha(p) != digest:
                    raise ValueError("Runner source changed: "+p)
        except (OSError, ValueError, KeyError) as error:
            issues.append(str(error))
    if plan.get("rolling_hash_work"):
        try:
            if not work_runner:
                raise ValueError("No verified untimed work-counter runner supplied")
            work_metadata = json.loads(Path(work_runner).with_suffix(".build.json").read_text())
            if not work_metadata.get("instrumented") or work_metadata["sanitize"] or sha(work_runner) != work_metadata["binary_sha256"]:
                raise ValueError("Invalid work-counter runner")
            for p, digest in work_metadata["sources"].items():
                if sha(p) != digest:
                    raise ValueError("Work-counter source changed: "+p)
            if metadata and (metadata["compiler"] != work_metadata["compiler"] or
                             any(d != work_metadata["sources"].get(p) for p, d in metadata["sources"].items())):
                raise ValueError("Timed and instrumented runners do not share original sources/compiler")
        except (OSError, ValueError, KeyError) as error:
            issues.append(str(error))
    for kind in ("repmax", "native", "preparation"):
        try:
            supplied = plan.get("validation", {}).get(kind)
            if not supplied:
                raise ValueError("Missing "+kind+" validation evidence")
            proof_path = Path(supplied)
            proof_path = proof_path if proof_path.is_absolute() else plan_path.parent/proof_path
            proof = json.loads(proof_path.read_text())
            if kind == "preparation":
                if not proof["pass"] or proof["sources"] != source_identity() or proof["runner_sha256"] != (sha(runner) if runner else None):
                    raise ValueError("Preparation validation is stale or failed")
                if proof.get("work_runner_sha256") != (sha(work_runner) if work_runner else None):
                    raise ValueError("Preparation validation used a different work runner")
            else:
                if len(proof["builds"]) != 3:
                    raise ValueError("Missing validation build modes")
                if kind == "native" and proof["test_source_sha256"] != sha(HERE/"test_native.py"):
                    raise ValueError("Native validation test changed")
                if kind == "repmax":
                    for p, digest in proof["source_sha256"].items():
                        if sha(ROOT/p) != digest:
                            raise ValueError("RepMax oracle/validation source changed: "+p)
                for build in proof["builds"]:
                    if kind == "native" and build["cases"] < 304:
                        raise ValueError("Incomplete native validation cases")
                    for p, digest in build["build"]["sources"].items():
                        if sha(p) != digest:
                            raise ValueError("Validation source changed: "+p)
                if kind == "repmax" and proof["cases"] < 2885:
                    raise ValueError("Incomplete RepMax validation cases")
        except (OSError, ValueError, KeyError) as error:
            issues.append(str(error))
    if pilot is None:
        issues.append("No measured pilot evidence; runtime/RSS/export budget is unproven")
    else:
        expected_manifest_hashes = {name: d["manifest_sha256"] for name, d in datasets.items()}
        if pilot.get("plan_sha256") != sha(plan_path) or pilot.get("dataset_manifest_sha256") != expected_manifest_hashes:
            issues.append("Pilot was not measured for this exact plan/dataset set")
        if runner and pilot.get("runner_sha256") != sha(runner):
            issues.append("Pilot used a different runner")
        if work_runner and pilot.get("work_runner_sha256") != sha(work_runner):
            issues.append("Pilot used a different work-counter runner")
        if pilot.get("source_identity") != source_identity():
            issues.append("Pilot used different experiment/audit sources")
        if pilot.get("machine") != machine_identity():
            issues.append("Pilot was measured on a different machine")
        samples = pilot.get("samples", [])
        required = {(name, method["id"]) for name in active_datasets(plan) for method in plan["methods"]}
        measured = {(s["dataset"], s["method_id"]) for s in samples if s["target"] == min(plan["targets"]) and s.get("audit_pass")}
        if not required.issubset(measured):
            issues.append("Pilot needs the 512 B resource-stress case for every workload/core method")
        worst = max((s["elapsed_seconds"] for s in samples), default=math.inf)
        if worst*limits["pilot_slowdown_factor"] > limits["job_timeout_seconds"]:
            issues.append("Pilot duration with slowdown allowance exceeds per-job timeout")
        if max((s["peak_rss_bytes"] for s in samples), default=math.inf)*limits["pilot_slowdown_factor"] > limits["ram_bytes"]:
            issues.append("Pilot peak RSS exceeds RAM budget with allowance")
        artifact_estimate = max((s["artifact_bytes"] for s in samples), default=math.inf)*len(minimum)*limits["pilot_slowdown_factor"]
        if artifact_estimate > limits["free_disk_bytes"]:
            issues.append("Minimum-package artifact estimate exceeds declared scratch budget")
    return {"ready": not issues, "issues": issues, "warnings": warnings, "datasets": datasets,
            "minimum_jobs": len(minimum), "all_jobs": len(all_jobs), "largest_input_bytes": largest,
            "minimum_timeout_budget_seconds": minimum_seconds, "admission_seconds": admission_seconds,
            "warning": "Readiness is a conservative admission check, not a guarantee against hardware failures"}


def machine_identity():
    import platform
    return {"node": platform.node(), "machine": platform.machine(), "system": platform.system(),
            "cpu_affinity": sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None}


def environment_inventory():
    """Record machine conditions; unavailable observations remain explicit."""
    commands = {"uname": ["uname", "-a"], "go": ["go", "version"],
                "cpu": ["lscpu"], "git_status": ["git", "status", "--short"],
                "git_commit": ["git", "rev-parse", "HEAD"]}
    observations = {}
    for name, command in commands.items():
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=10, cwd=ROOT)
            observations[name] = dict(returncode=result.returncode, stdout=result.stdout, stderr=result.stderr)
        except (OSError, subprocess.TimeoutExpired) as error:
            observations[name] = {"unavailable": str(error)}
    observations["cpu_affinity"] = sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None
    observations["timing_order"] = "Seeded shuffled configuration jobs within workload/target; repeats within each job, not interleaved across algorithms"
    observations["cache"] = "Resident warmed inputs; uncontrolled OS cache; no cold-cache claims"
    observations["frequency_and_smt"] = "Inspect lscpu and record governor/SMT/load in operator notes; pin an otherwise idle physical core"
    return observations


def terminate_group(process, signal_number):
    try:
        os.killpg(process.pid, signal_number)
    except ProcessLookupError:
        pass


def run_stage(command, log, timeout):
    """Bound a complete process group; retain logs and reject partial stages."""
    if timeout <= 0:
        raise TimeoutError("Job budget exhausted")
    import resource
    started = time.monotonic()
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    with Path(log).open("x") as stream:
        process = subprocess.Popen(list(map(str, command)), stdout=stream, stderr=subprocess.STDOUT,
                                   cwd=ROOT, start_new_session=True)
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            terminate_group(process, signal.SIGTERM)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                terminate_group(process, signal.SIGKILL)
                process.wait()
            raise TimeoutError("Stage exceeded job budget: "+str(log))
        except BaseException:
            if process.poll() is None:
                terminate_group(process, signal.SIGTERM)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    terminate_group(process, signal.SIGKILL)
                    process.wait()
            raise
    peak = max(before, resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
    peak_bytes = int(peak if sys.platform == "darwin" else peak*1024)
    stage = {"command": list(map(str, command)), "returncode": code,
             "elapsed_seconds": time.monotonic()-started, "peak_rss_bytes": peak_bytes,
             "rss_scope": "conservative maximum child-process high-water mark, not concurrent process-tree sum"}
    if code:
        raise RuntimeError("Stage failed: "+str(log))
    return stage


def verified_completion(directory):
    marker = Path(directory)/"complete.json"
    if not marker.exists():
        return None
    complete = json.loads(marker.read_text())
    for name, digest in complete["files"].items():
        if sha(Path(directory)/name) != digest:
            raise RuntimeError("Completed job changed: "+str(directory))
    return complete


def execute_job(plan, job, dataset, out, runner, dedupbench, timeout, work_runner=None):
    job_dir = out/"jobs"/job["id"]
    job_dir.mkdir(parents=True, exist_ok=True)
    complete = verified_completion(job_dir)
    identity = fingerprint(dict(plan=plan, job=job, dataset=dataset, sources=source_identity(),
                                runner_sha256=sha(runner), work_runner_sha256=sha(work_runner) if work_runner else None))
    if complete:
        if complete.get("identity") != identity:
            raise RuntimeError("Completed job belongs to different settings/data/sources; use a fresh output directory")
        return complete
    attempt = job_dir/("attempt-"+str(len(list(job_dir.glob("attempt-*")))+1).zfill(3))
    attempt.mkdir()
    evaluation, calibration = attempt/"evaluation.json", attempt/"calibration.json"
    write(evaluation, {"inputs": dataset["inputs"]})
    write(calibration, {"inputs": dataset["calibration_inputs"]})
    method = job["method"]
    result_dir = attempt/"result"
    command = [sys.executable, HERE/"evaluate.py", "--manifest", evaluation, "--calibration-manifest", calibration,
               "--out", result_dir, "--dedupbench", dedupbench, "--runner", runner,
               "--prefix-bytes", "0", "--reuse-inputs", "--target", str(job["target"]),
               "--algorithms", method["algorithm"], "--horizons", method.get("horizon", "8n"),
               "--repmax-implementation", method.get("implementation", "reference"),
               "--native-profile", method.get("native_profile", "native"), "--maxcdc-ratio", str(method.get("maxcdc_ratio", 2.5)),
               "--calibration-policy", "fixed-family", "--max-calibration-trials", str(plan["max_calibration_trials"]),
               "--mean-tolerance", str(plan["mean_tolerance"]), "--repeats", str(plan["repeats"]),
               "--index-backend", plan["index_backend"], "--max-index-entries", str(plan["max_index_entries"]),
               "--max-index-bytes", str(plan["max_index_bytes"]),
               "--refill-check-bytes", str(plan["limits"]["refill_check_bytes"]),
               "--machine-note", "Four-workload calibrated session; resident native loop; Go correctness oracle only"]
    command.append("--fixed-minimum-only" if method.get("fixed_minimum_only") else "--skip-fixed-minimum")
    if method.get("paper_prediction"):
        command.append("--paper-prediction")
    started = time.monotonic()
    stages = []
    try:
        stages.append(run_stage(command, attempt/"evaluate.log", timeout))
        audit_cmd = [sys.executable, HERE/"audit.py", result_dir/"results.json", "--go-oracle-summary", "--scratch", attempt]
        stages.append(run_stage(audit_cmd, attempt/"audit.log", timeout-(time.monotonic()-started)))
        audit = json.loads((result_dir/"audit-go-summary.json").read_text())
        if not audit["pass"] or audit["results_sha256"] != sha(result_dir/"results.json"):
            raise RuntimeError("Job did not pass independent audit")
        result = json.loads((result_dir/"results.json").read_text())
        work = {"definition": "Input-byte submissions to rolling-hash updates; updates count rescans, covered bytes count distinct input positions. Not abstract full-coverage C or total CPU operations.",
                "rows": [], "timed": False}
        if plan.get("rolling_hash_work"):
            if not work_runner:
                raise ValueError("Missing work-counter runner")
            for row in result["records"]:
                if row["config"]["algorithm"] in ("native-ae", "native-ram", "fixed"):
                    continue
                for i, entry in enumerate(result["inputs"]):
                    log = attempt/f"work-{row['label']}-{i}.json"
                    stages.append(run_stage(runner_command(work_runner, "work", row["config"], entry["path"]), log,
                                            timeout-(time.monotonic()-started)))
                    measured = json.loads(log.read_text())
                    expected = row["quality"]["files"][i]
                    if any(measured[k] != expected[k] for k in ("bytes", "chunks", "boundary_digest")):
                        raise RuntimeError("Instrumentation changed chunk boundaries")
                    work["rows"].append(dict(measured, label=row["label"], input_index=i))
            work["build"] = json.loads(Path(work_runner).with_suffix(".build.json").read_text())
        write(result_dir/"work.json", work)
        # SQLite is an acceleration structure: raw lengths/fingerprints are the
        # retained evidence. Exclude rebuildable indexes from transfer budgets.
        artifact_bytes = sum(p.stat().st_size for p in attempt.rglob("*") if p.is_file())
        export_bytes = sum(p.stat().st_size for p in attempt.rglob("*") if p.is_file() and "dedup-index.sqlite3" not in p.name)
        relative_result = result_dir.relative_to(job_dir)
        files = {str(relative_result/n): sha(result_dir/n) for n in ("results.json", "audit-go-summary.json", "work.json")}
        for row in result["records"]:
            for entry in row["quality"]["files"]:
                for suffix, key in (("lengths.bin", "lengths_sha256"), ("sha256.txt", "fingerprints_sha256")):
                    files[str(relative_result/row["label"]/f"{entry['input_index']}.{suffix}")] = entry[key]
        complete = {"pass": True, "identity": identity, "job": job, "result": str(relative_result/"results.json"), "files": files,
                    "elapsed_seconds": time.monotonic()-started, "peak_rss_bytes": max(s["peak_rss_bytes"] for s in stages),
                    "export_bytes": export_bytes, "artifact_bytes": artifact_bytes, "stages": stages, "audit_pass": True,
                    "dataset": job["dataset"], "method_id": method["id"], "target": job["target"]}
        write(job_dir/"complete.json", complete)
        return complete
    except (OSError, RuntimeError, TimeoutError, ValueError) as error:
        write(attempt/"failure.json", {"error": str(error), "stages": stages,
                                      "elapsed_seconds": time.monotonic()-started})
        raise


def source_identity():
    sources = list(HERE.glob("*.py"))+list(HERE.glob("*.hpp"))+[HERE/"runner.cpp", HERE/"oracle/main.go"]
    return {str(p.relative_to(ROOT)): sha(p) for p in sources}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("template", "check", "pilot", "run"))
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--runner", type=Path)
    parser.add_argument("--work-runner", type=Path, help="Separate instrumented build; never used for timings")
    parser.add_argument("--dedupbench", type=Path)
    parser.add_argument("--pilot", type=Path, help="Completed pilot evidence from this machine and plan")
    parser.add_argument("--job", help="Pilot one exact job ID; without this, pilot all 512 B core jobs")
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--deadline", help="Actual reservation end, ISO 8601 with timezone; required for a new run")
    args = parser.parse_args()
    if args.action == "template":
        if args.out.exists():
            raise SystemExit("Preserve the existing plan")
        write(args.out, template())
        return
    if args.plan is None:
        parser.error("--plan is required")
    plan_path, plan = load_plan(args.plan)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.cpu is not None:
        if not hasattr(os, "sched_setaffinity"):
            parser.error("CPU affinity requires Linux")
        os.sched_setaffinity(0, {args.cpu})
    pilot = json.loads(args.pilot.read_text()) if args.pilot else None
    check = readiness(plan_path, plan, args.runner, pilot, out, args.work_runner)
    write(out/"readiness.json", check)
    if args.action == "check":
        print(json.dumps({k: v for k, v in check.items() if k != "datasets"}, indent=2))
        raise SystemExit(0 if check["ready"] else 2)
    if not args.runner or not args.dedupbench:
        parser.error("--runner and --dedupbench required for pilot/run")
    runner, dedupbench = args.runner.resolve(), args.dedupbench.resolve()
    all_jobs = jobs(plan)
    if args.action == "pilot":
        unsafe = [issue for issue in check["issues"] if not issue.startswith("No measured pilot evidence")]
        if unsafe:
            raise SystemExit("Pilot prerequisites failed: "+"; ".join(unsafe))
        selected = [j for j in all_jobs if j["id"] == args.job] if args.job else [j for j in all_jobs if j["group"] == "core" and j["target"] == min(plan["targets"])]
        if not selected:
            parser.error("Pilot job not found")
        write(out/"environment.json", environment_inventory())
        samples = []
        for job in selected:
            dataset = check["datasets"].get(job["dataset"])
            if dataset is None:
                raise SystemExit("Selected pilot dataset is not ready")
            samples.append(execute_job(plan, job, dataset, out, runner, dedupbench, plan["limits"]["job_timeout_seconds"], args.work_runner))
        write(out/"pilot.json", {"plan_sha256": sha(plan_path), "machine": machine_identity(),
              "runner_sha256": sha(runner), "source_identity": source_identity(),
              "work_runner_sha256": sha(args.work_runner) if args.work_runner else None,
              "dataset_manifest_sha256": {n: d["manifest_sha256"] for n, d in check["datasets"].items()}, "samples": samples})
        print(out/"pilot.json")
        return
    if not check["ready"]:
        raise SystemExit("Readiness failed; inspect "+str(out/"readiness.json"))
    identity = {"plan_sha256": sha(plan_path), "runner_sha256": sha(runner), "sources": source_identity(),
                "work_runner_sha256": sha(args.work_runner) if args.work_runner else None,
                "dataset_manifest_sha256": {n: d["manifest_sha256"] for n, d in check["datasets"].items()}}
    state_path = out/"status.json"
    if state_path.exists():
        state = json.loads(state_path.read_text())
        if not args.resume or state["identity"] != identity:
            raise SystemExit("Use a fresh output directory; resume requires identical plan, data and sources")
    else:
        if not args.deadline:
            parser.error("A new run requires the actual --deadline; setup/pilot time cannot reset the reservation")
        deadline = datetime.datetime.fromisoformat(args.deadline)
        if deadline.tzinfo is None:
            parser.error("Deadline requires an explicit timezone")
        deadline_unix = deadline.timestamp()
        if not 0 < deadline_unix-time.time() <= plan["limits"]["window_seconds"]:
            parser.error("Deadline must be in the future, at most six hours away")
        state = {"schema": 1, "started_unix": deadline_unix-plan["limits"]["window_seconds"],
                 "deadline_unix": deadline_unix, "identity": identity,
                 "jobs": all_jobs, "completed": {}, "minimum_expected": sum(j["minimum"] for j in all_jobs)}
        write(out/"plan.json", plan)
        write(out/"datasets.json", check["datasets"])
        write(out/"environment.json", environment_inventory())
    state.pop("finished_unix", None)
    state.pop("stop_reason", None)
    (out/"driver.pid").write_text(str(os.getpid())+"\n")
    write(state_path, state)
    cutoff = state["deadline_unix"]-plan["limits"]["reserve_seconds"]
    remaining_minimum = sum(j["minimum"] and verified_completion(out/"jobs"/j["id"]) is None for j in all_jobs)
    if remaining_minimum*plan["limits"]["job_timeout_seconds"] > cutoff-time.time():
        state["stop_reason"] = "Too late to admit the minimum package at declared worst-case job timeouts"
        state["finished_unix"] = time.time()
        write(state_path, state)
        raise SystemExit(state["stop_reason"])
    try:
        for job in all_jobs:
            if job["id"] in state["completed"]:
                if verified_completion(out/"jobs"/job["id"]) is None:
                    raise RuntimeError("Status references a missing completion marker: "+job["id"])
                continue
            remaining = cutoff-time.time()
            if remaining < plan["limits"]["job_timeout_seconds"]:
                state["stop_reason"] = "Admission cutoff: preserve audit/report/export reserve"
                break
            allowance = max((s["artifact_bytes"] for s in pilot["samples"]), default=0)*plan["limits"]["pilot_slowdown_factor"]
            if shutil.disk_usage(out).free < allowance:
                state["stop_reason"] = "Scratch budget cannot admit another complete job"
                break
            print("Running", job["id"], flush=True)
            complete = execute_job(plan, job, check["datasets"][job["dataset"]], out, runner, dedupbench,
                                   min(remaining, plan["limits"]["job_timeout_seconds"]), args.work_runner)
            state["completed"][job["id"]] = complete
            state["minimum_completed"] = sum(j["minimum"] for j in all_jobs if j["id"] in state["completed"])
            state["minimum_complete"] = state["minimum_completed"] == state["minimum_expected"]
            state["export_bytes"] = sum(c["export_bytes"] for c in state["completed"].values())
            write(state_path, state)
        state["all_complete"] = len(state["completed"]) == len(all_jobs)
    except (OSError, RuntimeError, TimeoutError, ValueError) as error:
        state["stop_reason"] = str(error)
        raise
    finally:
        state["finished_unix"] = time.time()
        write(state_path, state)
    print(json.dumps({k: state.get(k) for k in ("minimum_expected", "minimum_completed", "minimum_complete", "all_complete", "stop_reason")}))


if __name__ == "__main__":
    main()
