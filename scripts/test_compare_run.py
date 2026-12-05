import csv
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import compare_run


class ComparisonRunnerTest(unittest.TestCase):
    def test_finalized_artifacts_are_hashed_and_missing_files_fail(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            case = root / 'case'
            case.mkdir()
            for name in ('run.json', 'outcomes.csv', 'collector.prom'):
                (case / name).write_text(name)
            artifacts = compare_run.hash_artifacts(root, case)
            self.assertEqual(set(artifacts), {'run.json', 'outcomes.csv', 'collector.prom'})
            self.assertTrue(all(len(info['sha256']) == 64 for info in artifacts.values()))
            (case / 'collector.prom').unlink()
            with self.assertRaises((ValueError, OSError)):
                compare_run.hash_artifacts(root, case)

    def test_quick_and_full_job_matrices(self):
        quick = compare_run.plan("quick", 5000)
        full = compare_run.plan("full", 5000)
        self.assertEqual((quick["seeds"], quick["repeats"], len(quick["jobs"])), ([42], 1, 32))
        self.assertEqual((full["seeds"], full["repeats"], len(full["jobs"])), ([7, 42, 2026], 3, 288))
        self.assertEqual(len(full["tail_jobs"]), 16)
        self.assertTrue(all(job["predicted_critical"] >= 2000 and job["minimum_completed_critical"] == 1000 for job in full["tail_jobs"]))
        for jobs in (quick["jobs"], full["jobs"], full["tail_jobs"]):
            for i in range(0, len(jobs), 2):
                self.assertEqual((jobs[i]["impl"], jobs[i+1]["impl"]), ("cpp", "go"))
                for field in ("scenario", "admission", "policy", "seed", "repeat", "duration_ms"):
                    self.assertEqual(jobs[i][field], jobs[i+1][field])
        with self.assertRaises(ValueError):
            compare_run.plan("full", 4999)

    def test_tail_uses_unchanged_load_and_predicts_minimum(self):
        duration, critical = compare_run.tail_duration("slow", 42, rate=100, fraction=.05, minimum=1200)
        self.assertGreaterEqual(critical, 1200)
        self.assertGreater(duration, 5000)
        burst_duration, burst_critical = compare_run.tail_duration("burst", 42, rate=100, fraction=.05, minimum=1200)
        self.assertGreaterEqual(burst_critical, 1200)
        self.assertGreater(burst_duration, 5000)

    def test_records_order_and_preserves_prior_output(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root); cpp = root/"cpp"; go = root/"go"; usage = root/"usage"
            cpp.write_bytes(b"cpp"); go.write_bytes(b"go"); usage.write_bytes(b"usage")
            launcher = {"path":str(usage.resolve()), "sha256":hashlib.sha256(b"usage").hexdigest()}
            out = root/"comparison"
            calls = []
            def fake_run(args, scenario, admission, policy, seed, repeat, destination):
                calls.append((args.impl, scenario, admission, policy, seed, repeat))
                case = destination / f"{scenario}-seed-{seed}-{admission}-{policy}-{repeat}"
                case.mkdir()
                measurements={f"{role}_{key}":1 for role in ("producer","collector","sink") for key in ("cpu_seconds","peak_rss_kib")}
                measurements["go_gc_files"]={}
                measurements.update(resource_method="tiny_launcher_wait4_v1", resource_launcher=launcher)
                (case/"run.json").write_text(json.dumps({"producer_summary":{"generated":1,"completed":1,"failed_unknown":0,"producer_drop":0},"measurements":measurements}))
                (case/"outcomes.csv").write_text("fixture\n")
                (case/"collector.prom").write_text("fixture\n")
            with patch.dict("os.environ", {"PRENTO_RUNNER_IMAGE":"sha256:test-image"}), patch.object(compare_run.bench, "run", side_effect=fake_run), patch.object(compare_run, "validate_gc", return_value={}):
                compare_run.run_comparison(out, "quick", 20, cpp, go, warmup_ms=10, usage_binary=usage)
            self.assertEqual([x[0] for x in calls[:2]], ["cpp", "go"])
            self.assertEqual([x[0] for x in calls[2:]], ["cpp", "go"]*16)
            manifest = json.loads((out/"comparison.json").read_text())
            self.assertEqual(manifest["status"], "execution_completed")
            self.assertEqual(manifest["validation"], "pending")
            self.assertEqual(manifest["environment"]["runner_image"], "sha256:test-image")
            self.assertEqual(manifest["warmup"]["duration_ms"], 10)
            self.assertEqual(len(manifest["jobs"]), 32)
            self.assertTrue(all(job["status"] == "completed" for job in manifest["jobs"]))
            before = (out/"comparison.json").read_bytes()
            with self.assertRaises(FileExistsError):
                compare_run.run_comparison(out, "quick", 20, cpp, go, warmup_ms=10, usage_binary=usage)
            self.assertEqual((out/"comparison.json").read_bytes(), before)

    def test_failed_trial_retains_failure_manifest(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);cpp=root/"cpp";go=root/"go";usage=root/"usage"
            cpp.write_bytes(b"cpp");go.write_bytes(b"go");usage.write_bytes(b"usage")
            out=root/"comparison"
            with patch.object(compare_run.bench, "run", side_effect=RuntimeError("deliberate failure")):
                with self.assertRaisesRegex(RuntimeError, "deliberate failure"):
                    compare_run.run_comparison(out,"quick",20,cpp,go,warmup_ms=10,usage_binary=usage)
            data=json.loads((out/"comparison.json").read_text())
            self.assertEqual(data["status"],"failed")
            self.assertEqual(data["warmup"]["jobs"][0]["status"],"failed")
            self.assertIn("deliberate failure",data["warmup"]["jobs"][0]["error"])

    def test_tail_requires_actual_completed_critical_count(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"outcomes.csv"
            with path.open("w",newline="") as stream:
                writer=csv.DictWriter(stream,fieldnames=["id","class","status"])
                writer.writeheader()
                for i in range(999): writer.writerow({"id":i+1,"class":"critical","status":"completed"})
                writer.writerow({"id":1000,"class":"critical","status":"failed_unknown"})
            with self.assertRaisesRegex(ValueError,"1000"):
                compare_run.verify_tail(path,1000)
            with path.open("a",newline="") as stream:
                csv.DictWriter(stream,fieldnames=["id","class","status"]).writerow({"id":1001,"class":"critical","status":"completed"})
            self.assertEqual(compare_run.verify_tail(path,1000),1000)

    def test_full_run_cannot_complete_when_tail_count_is_insufficient(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root); cpp=root/"cpp"; go=root/"go"; usage=root/"usage"
            cpp.write_bytes(b"cpp"); go.write_bytes(b"go"); usage.write_bytes(b"usage")
            launcher={"path":str(usage.resolve()),"sha256":hashlib.sha256(b"usage").hexdigest()}
            tail_jobs=compare_run.plan("full",5000)["tail_jobs"]
            reduced={"seeds":[42],"repeats":1,"jobs":[],"tail_jobs":tail_jobs}
            def fake_run(args, scenario, admission, policy, seed, repeat, destination):
                case=destination/f"{scenario}-seed-{seed}-{admission}-{policy}-{repeat}"
                case.mkdir()
                measurements={f"{role}_{key}":1 for role in ("producer","collector","sink") for key in ("cpu_seconds","peak_rss_kib")}
                measurements["go_gc_files"]={}
                measurements.update(resource_method="tiny_launcher_wait4_v1", resource_launcher=launcher)
                (case/"run.json").write_text(json.dumps({"producer_summary":{"generated":999,"completed":999},"measurements":measurements}))
                (case/"outcomes.csv").write_text("fixture\n")
                (case/"collector.prom").write_text("fixture\n")
                if "tail" in destination.parts:
                    with (case/"outcomes.csv").open("w",newline="") as stream:
                        writer=csv.DictWriter(stream,fieldnames=["id","class","status"]);writer.writeheader()
                        for i in range(999): writer.writerow({"id":i+1,"class":"critical","status":"completed"})
            with patch.object(compare_run,"plan",return_value=reduced), patch.object(compare_run.bench,"run",side_effect=fake_run), patch.object(compare_run,"validate_gc",return_value={}):
                with self.assertRaisesRegex(ValueError,"1000"):
                    compare_run.run_comparison(root/"out","full",5000,cpp,go,warmup_ms=10,usage_binary=usage)
            data=json.loads((root/"out"/"comparison.json").read_text())
            self.assertEqual(data["status"],"failed")
            self.assertEqual(data["tail"]["status"],"failed")
            self.assertEqual(data["tail"]["jobs"][0]["status"],"failed")

    def test_full_run_rejects_missing_tail_plan_before_creating_output(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);cpp=root/"cpp";go=root/"go"
            cpp.write_bytes(b"cpp");go.write_bytes(b"go")
            missing={"seeds":[42],"repeats":1,"jobs":[],"tail_jobs":[]}
            with patch.object(compare_run,"plan",return_value=missing):
                with self.assertRaisesRegex(ValueError,"tail"):
                    compare_run.run_comparison(root/"out","full",5000,cpp,go,warmup_ms=10)
            self.assertFalse((root/"out").exists())

    def test_gc_sidecars_require_three_valid_roles(self):
        with tempfile.TemporaryDirectory() as root:
            directory=Path(root)
            with self.assertRaisesRegex(ValueError,"sidecar"):
                compare_run.validate_gc(directory)
            for pid,role in enumerate(("producer","collector","sink"),1):
                doc={"schema_version":1,"role":role,"pid":pid,"runtime_version":"go1.27",
                     "started_at_utc":"2026-12-04T00:00:00Z","ended_at_utc":"2026-12-04T00:00:01Z",
                     "gc_pause_histogram":{"metric":"/sched/pauses/total/gc:seconds","buckets_seconds":[0,.1,"+Inf"],
                                           "counts_start":[0,1],"counts_end":[1,1],"counts_delta":[1,0]},
                     "memstats_pause_total_ns":{"start":2,"end":5,"delta":3}}
                (directory/f"{role}-{pid}-gc.json").write_text(json.dumps(doc))
            self.assertEqual(set(compare_run.validate_gc(directory)),{"producer","collector","sink"})
            path=directory/"sink-3-gc.json";doc=json.loads(path.read_text());doc["memstats_pause_total_ns"]["delta"]=4
            path.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError,"sidecar"):
                compare_run.validate_gc(directory)

    def test_exact_resources_reject_missing_or_invalid_values(self):
        measurements={f"{role}_{key}":1 for role in ("producer","collector","sink") for key in ("cpu_seconds","peak_rss_kib")}
        self.assertEqual(len(compare_run.validate_resources(measurements)),6)
        for bad in (None,-1,float("nan")):
            changed=dict(measurements);changed["producer_cpu_seconds"]=bad
            with self.assertRaisesRegex(ValueError,"resource"):
                compare_run.validate_resources(changed)
        del measurements["sink_peak_rss_kib"]
        with self.assertRaisesRegex(ValueError,"resource"):
            compare_run.validate_resources(measurements)


if __name__ == "__main__":
    unittest.main()
