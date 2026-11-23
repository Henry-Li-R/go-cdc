#!/usr/bin/env python3
"""Regression checks for policy fidelity, resource safety and session admission."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from build import HERE, ROOT, sha
from evaluate import config, cuts, command, boundary_digest, check_lengths
from policies import validate_config
from session import template, jobs, load_plan, readiness, verified_completion, run_stage, source_identity, dataset_manifest, execute_job
from storage import ExactIndex, lengths_from_file
from verify import oracle

RUNNER = WORK_RUNNER = None


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="cdc-preparation-")
        self.path = Path(self.temporary.name)
        import re
        table = [int(v, 16) for v in re.findall(r"0x[0-9a-f]+", (ROOT/"gear_table.go").read_text())]
        self.gear = self.path/"gear.bin"
        self.gear.write_bytes(struct.pack("<256Q", *table))

    def tearDown(self):
        self.temporary.cleanup()

    def make(self, algorithm, n, target=8192, horizon="none", **kwargs):
        return config(algorithm, n, horizon, target, self.path, self.gear, **kwargs)

    def test_declared_maximum_not_target_caps_native_search(self):
        for algorithm, nominal in (("native-rabin", 16384), ("native-ram", 527), ("native-fastcdc", 16384)):
            c = self.make(algorithm, nominal, target=512)
            self.assertEqual(c["peek"], 4*nominal)
            validate_config(c, 512)
            c["peek"] = 4*512
            with self.assertRaises(ValueError):
                validate_config(c, 512)
        paper = self.make("native-fastcdc", 16384, profile="paper-fastcdc")
        self.assertEqual(paper["peek"], 8*16384)
        self.assertEqual(paper["native_config"]["fastcdc_normalization_level"], 2)

    def test_native_physical_capacity_and_stream_parity(self):
        rng = random.Random(20261123)
        data = bytes(rng.randrange(256) for _ in range(131089))
        path = self.path/"input.bin"
        path.write_bytes(data)
        for algorithm, nominal in (("native-ae", 613), ("native-ram", 527),
                                   ("native-fastcdc", 5794), ("native-rabin", 16384)):
            c = self.make(algorithm, nominal, target=512)
            expected = cuts(RUNNER, c, path)
            self.assertEqual(cuts(RUNNER, c, path, capacity=2*c["peek"]+17, block=7), expected)
            shipped = subprocess.check_output(command(RUNNER, "native-stream", c, path))
            self.assertEqual(shipped, struct.pack(f"<{len(expected)}Q", *expected))
            check_lengths(expected, len(data), c)

    def test_rabin_old_extra_cap_changes_boundaries(self):
        path = self.path/"constant.bin"
        c = self.make("native-rabin", 16384)
        legacy = self.make("native-rabin", 16384, legacy_lookahead=True)
        found = False
        for value in (255, 128, 127, 1, 2, 3):
            path.write_bytes(bytes([value])*131072)
            actual, old = cuts(RUNNER, c, path), cuts(RUNNER, legacy, path)
            if actual != old:
                self.assertGreater(max(actual), legacy["peek"])
                found = True
                break
        self.assertTrue(found, "Regression fixture must exercise the old unintended cap")

    def test_maxcdc_matches_both_go_implementations_at_edges(self):
        requests, cases = [], []
        rng = random.Random(0x4d4158434443)
        for n in (64, 257):
            for ratio in (1, 1.5, 2.5, 8):
                c = self.make("maxcdc-reference", n, maxcdc_ratio=ratio)
                for size in sorted({0, 1, n-1, n, 2*n-1, 2*n, c["peek"]-1, c["peek"], c["peek"]+1, 5*c["peek"]+7}):
                    for periodic in (False, True):
                        data = (b"\x00\x80\xff\x7f"*((size+3)//4))[:size] if periodic else rng.randbytes(size)
                        path = self.path/f"max-{len(cases)}.bin"
                        path.write_bytes(data)
                        requests.append({"path": str(path), "n": n, "h": 0, "algorithm": "maxcdc", "maximum": c["h"], "seed": None})
                        cases.append((c, path, len(data)))
        raw = self.path/"oracles.jsonl"
        oracle(requests, raw)
        for (c, path, size), line in zip(cases, raw.read_text().splitlines(), strict=True):
            expected = json.loads(line)
            for binary in (RUNNER, RUNNER.with_name("runner-native-unsigned"), RUNNER.with_name("runner-native-sanitized")):
                self.assertTrue(binary.exists(), "Run the three-build preflight before preparation validation")
                actual = cuts(binary, c, path, capacity=c["peek"]*2+17, block=7)
                self.assertEqual(actual, expected["lengths"])
                check_lengths(actual, size, c)
                if size < c["n"]:
                    self.assertEqual(actual, [size] if size else [])

    def test_work_counters_preserve_boundaries_and_are_untimed(self):
        path = self.path/"input.bin"
        data = random.Random(17).randbytes(131089)
        path.write_bytes(data)
        configurations = [self.make("repmax-reference", 383, horizon="8n"),
                          self.make("repmax-optimized", 383, horizon="8n"),
                          self.make("maxcdc-reference", 383), self.make("native-fastcdc", 2048),
                          self.make("native-rabin", 4096)]
        for c in configurations:
            lengths = cuts(RUNNER, c, path)
            measured = json.loads(subprocess.check_output(command(WORK_RUNNER, "work", c, path), text=True))
            self.assertEqual(measured["chunks"], len(lengths))
            self.assertEqual(measured["boundary_digest"], boundary_digest(lengths))
            self.assertLessEqual(measured["hash_covered_bytes"], len(data))
            self.assertGreaterEqual(measured["hash_input_updates"], measured["hash_covered_bytes"])
            self.assertGreater(measured["hash_input_updates"], 0)
            if c["algorithm"] == "native-rabin":
                self.assertEqual(measured["hash_input_updates"], len(data))
                self.assertEqual(measured["hash_covered_bytes"], len(data))
            if c["algorithm"] == "native-fastcdc":
                offset, expected = 0, 0
                minimum = c["native_config"]["fastcdc_min_block_size"]
                for length in lengths:
                    available = min(c["peek"], len(data)-offset)
                    expected += max(0, length-minimum+int(length < available))
                    offset += length
                self.assertEqual(measured["hash_input_updates"], expected)
        failed = subprocess.run(command(WORK_RUNNER, "bench", configurations[0], path), capture_output=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn(b"Never time", failed.stderr)

    def test_exact_indexes_agree_and_enforce_caps(self):
        memory = ExactIndex("memory", 4)
        sqlite = ExactIndex("sqlite", 0, self.path/"index.sqlite3", 1048576)
        for i, length in ((1, 5), (1, 5), (2, 5), (1, 6), (2, 5)):
            digest = hashlib.sha256(bytes([i])).hexdigest()
            self.assertEqual(memory.add(digest, length), sqlite.add(digest, length))
        self.assertEqual(len(memory), 3)
        self.assertEqual(len(sqlite), 3)
        memory.close()
        sqlite.close()
        limited = ExactIndex("memory", 1)
        limited.add("00"*32, 1)
        self.assertFalse(limited.add("00"*32, 1))
        with self.assertRaises(RuntimeError):
            limited.add("01"*32, 1)
        with self.assertRaises(ValueError):
            ExactIndex("memory", 0)
        tiny = ExactIndex("sqlite", 0, self.path/"tiny.sqlite3", 1)
        with self.assertRaises(RuntimeError):
            tiny.add("00"*32, 1)
        with self.assertRaises(RuntimeError):
            tiny.close()

    def test_truncated_length_stream_rejected(self):
        path = self.path/"lengths.bin"
        path.write_bytes(struct.pack("<Q", 64)+b"x")
        with self.assertRaises(RuntimeError):
            list(lengths_from_file(path))

    def test_complete_marker_verifies_raw_evidence(self):
        path = self.path/"lengths.bin"
        path.write_bytes(struct.pack("<Q", 64))
        (self.path/"complete.json").write_text(json.dumps({"files": {path.name: sha(path)}}))
        self.assertIsNotNone(verified_completion(self.path))
        path.write_bytes(struct.pack("<Q", 65))
        with self.assertRaises(RuntimeError):
            verified_completion(self.path)

    def test_session_minimum_and_missing_data_are_explicit(self):
        plan = template()
        all_jobs = jobs(plan)
        self.assertEqual(sum(j["minimum"] for j in all_jobs), 84)
        self.assertEqual(sum(j["group"] == "core" for j in all_jobs), 196)
        self.assertTrue(all(j["minimum"] for j in all_jobs[:84]))
        self.assertEqual(jobs(plan), all_jobs)
        self.assertNotEqual([j["method"]["id"] for j in all_jobs[:7]], [m["id"] for m in plan["methods"]])
        fixed_horizons = {j["method"]["horizon"] for j in all_jobs if j["group"] == "fixed-minimum-horizon"}
        self.assertIn("n", fixed_horizons)
        path = self.path/"plan.json"
        path.write_text(json.dumps(plan))
        _, loaded = load_plan(path)
        result = readiness(path, loaded, RUNNER, scratch=self.path, work_runner=WORK_RUNNER)
        self.assertFalse(result["ready"])
        self.assertTrue(any("CODE: no dataset manifest" in s for s in result["issues"]))
        self.assertTrue(any("No measured pilot" in s for s in result["issues"]))
        plan["limits"]["window_seconds"] = 21601
        path.write_text(json.dumps(plan))
        with self.assertRaises(ValueError):
            load_plan(path)

    def test_manifest_rejects_calibration_overlap_and_changed_bytes(self):
        a, b = self.path/"a.bin", self.path/"b.bin"
        a.write_bytes(b"training")
        b.write_bytes(b"held out")
        entry = lambda p: dict(path=p.name, name=p.name, size_bytes=p.stat().st_size, sha256=sha(p))
        data = dict(dataset="CODE", representation="test fixture", source="unit test", scope="synthetic smoke only",
                    inputs=[entry(b)], calibration_inputs=[entry(a)])
        path = self.path/"data.json"
        path.write_text(json.dumps(data))
        dataset_manifest(self.path/"plan.json", {"manifest": path.name}, "CODE")
        data["calibration_inputs"] = data["inputs"]
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            dataset_manifest(self.path/"plan.json", {"manifest": path.name}, "CODE")
        b.write_bytes(b"modified")
        with self.assertRaises(ValueError):
            dataset_manifest(self.path/"plan.json", {"manifest": path.name}, "CODE")

    def test_deadline_admission_is_persisted_and_resume_cannot_extend_it(self):
        import datetime
        import session
        plan = template()
        plan_path = self.path/"plan.json"
        plan_path.write_text(json.dumps(plan))
        pilot = self.path/"pilot.json"
        pilot.write_text("{}")
        deadline = (datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(seconds=5500)).isoformat()
        out = self.path/"session"
        argv = ["session.py", "run", "--plan", str(plan_path), "--out", str(out), "--runner", str(RUNNER),
                "--work-runner", str(WORK_RUNNER), "--dedupbench", str(ROOT.parent/"dedup-bench"),
                "--pilot", str(pilot), "--deadline", deadline]
        with patch.object(session, "readiness", return_value=dict(ready=True, datasets={})), patch.object(session, "environment_inventory", return_value={}):
            with patch.object(sys, "argv", argv), self.assertRaises(SystemExit):
                session.main()
            state = json.loads((out/"status.json").read_text())
            self.assertIn("Too late", state["stop_reason"])
            with patch.object(sys, "argv", argv+["--resume"]), self.assertRaises(SystemExit):
                session.main()
            self.assertEqual(json.loads((out/"status.json").read_text())["deadline_unix"], state["deadline_unix"])

    def test_fixed_minimum_job_is_audited_and_resumes_without_rerun(self):
        inputs = []
        for i in range(2):
            path = self.path/f"horizon-{i}.bin"
            path.write_bytes(random.Random(i).randbytes(8192))
            inputs.append(dict(name=path.name, path=str(path), size_bytes=8192, sha256=sha(path)))
        plan = template()
        plan["max_index_bytes"] = 1048576
        job = next(j for j in jobs(plan) if j["group"] == "fixed-minimum-horizon" and j["method"]["horizon"] == "n")
        dataset = dict(inputs=inputs[1:], calibration_inputs=inputs[:1])
        complete = execute_job(plan, job, dataset, self.path, RUNNER, ROOT.parent/"dedup-bench", 30, WORK_RUNNER)
        self.assertTrue(complete["audit_pass"])
        result = json.loads((self.path/"jobs"/job["id"]/complete["result"]).read_text())
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["records"][0]["series"], "fixed-minimum")
        self.assertEqual(result["records"][0]["config"]["h"], result["records"][0]["config"]["n"])
        self.assertEqual(json.loads((self.path/"jobs"/job["id"]/complete["result"]).with_name("calibration.json").read_text()), [])
        with patch("session.run_stage", side_effect=AssertionError("Completed job must not run again")):
            self.assertEqual(execute_job(plan, job, dataset, self.path, RUNNER, ROOT.parent/"dedup-bench", 30, WORK_RUNNER), complete)
        plan["repeats"] += 1
        with self.assertRaises(RuntimeError):
            execute_job(plan, job, dataset, self.path, RUNNER, ROOT.parent/"dedup-bench", 30, WORK_RUNNER)

    def test_timeout_kills_child_process_group(self):
        marker = self.path/"should-not-exist"
        child = f"import time,pathlib; time.sleep(.3); pathlib.Path({str(marker)!r}).write_text('orphan')"
        parent = "import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',"+repr(child)+"]); time.sleep(10)"
        with self.assertRaises(TimeoutError):
            run_stage([sys.executable, "-c", parent], self.path/"timeout.log", .1)
        time.sleep(.4)
        self.assertFalse(marker.exists())

    def test_disjoint_calibration_and_sqlite_evaluation_audit(self):
        inputs = []
        for i in range(4):
            data = random.Random(100+i).randbytes(16384)
            path = self.path/f"input-{i}.bin"
            path.write_bytes(data)
            inputs.append(dict(name=path.name, path=str(path), size_bytes=len(data), sha256=sha(path)))
        evaluation, training = self.path/"evaluation.json", self.path/"training.json"
        evaluation.write_text(json.dumps({"inputs": inputs[2:]}))
        training.write_text(json.dumps({"inputs": inputs[:2]}))
        cmd = [sys.executable, HERE/"evaluate.py", "--manifest", evaluation, "--calibration-manifest", training,
               "--out", self.path/"results", "--dedupbench", ROOT.parent/"dedup-bench", "--runner", RUNNER,
               "--prefix-bytes", "0", "--reuse-inputs", "--target", "512", "--horizons", "8n",
               "--repmax-implementation", "reference", "--algorithms", "repmax,maxcdc-reference,native-rabin,fixed",
               "--skip-fixed-minimum", "--index-backend", "sqlite", "--max-index-entries", "0",
               "--max-index-bytes", "1048576", "--max-calibration-trials", "6", "--repeats", "1"]
        subprocess.run(list(map(str, cmd)), check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
        subprocess.run([sys.executable, HERE/"audit.py", self.path/"results/results.json", "--go-oracle-summary"],
                       check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
        d = json.loads((self.path/"results/results.json").read_text())
        self.assertEqual(d["calibration_policy"], "fixed-family")
        self.assertTrue(all("native_min_override" not in r["config"] for r in d["records"]))
        self.assertTrue(json.loads((self.path/"results/audit-go-summary.json").read_text())["pass"])


def main():
    global RUNNER, WORK_RUNNER
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--work-runner", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    RUNNER, WORK_RUNNER = args.runner.resolve(), args.work_runner.resolve()
    if args.out.exists():
        raise SystemExit("Preserve the existing validation evidence")
    started = time.monotonic()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PreparationTests))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"pass": result.wasSuccessful() and not result.skipped,
        "tests": result.testsRun, "skipped": len(result.skipped), "elapsed_seconds": time.monotonic()-started,
        "sources": source_identity(), "runner_sha256": sha(RUNNER), "work_runner_sha256": sha(WORK_RUNNER)}, indent=2)+"\n")
    raise SystemExit(0 if result.wasSuccessful() and not result.skipped else 1)


if __name__ == "__main__":
    main()
