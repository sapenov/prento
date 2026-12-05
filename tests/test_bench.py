"""Schedule construction must cover every seed/mode independently of ordering."""
import importlib.util
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("prento_bench",ROOT/"scripts/bench.py")
bench=importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)

class BenchTest(unittest.TestCase):
    def test_role_binaries_for_each_implementation(self):
        with tempfile.TemporaryDirectory() as root:
            cpp=Path(root)/"cpp"; cpp.write_bytes(b"cpp executable")
            go=Path(root)/"go"; go.write_bytes(b"go executable")
            expected={"cpp":("cpp","cpp","cpp"),"go":("go","go","go"),
                      "cpp-go":("cpp","go","cpp"),"go-cpp":("go","cpp","cpp")}
            paths={"cpp":str(cpp.resolve()),"go":str(go.resolve())}
            hashes={"cpp":hashlib.sha256(cpp.read_bytes()).hexdigest(),"go":hashlib.sha256(go.read_bytes()).hexdigest()}
            for impl, mapping in expected.items():
                with self.subTest(impl=impl):
                    roles=bench.role_binaries(impl,cpp,go)
                    for role,language in zip(("producer","collector","sink"),mapping):
                        self.assertEqual(roles[role],{"implementation":language,"path":paths[language],"sha256":hashes[language]})

    def test_cli_mixed_raw_metadata_and_nonempty_protection(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root); cpp=root/"cpp"; go=root/"go"
            cpp.write_bytes(b"cpp");go.write_bytes(b"go")
            dest=root/"raw"
            args=["bench.py","--impl","cpp-go","--cpp-binary",str(cpp),"--go-binary",str(go),
                  "--output",str(dest),"--scenarios","steady","--repeats","1","--skip-report"]
            with patch.object(bench.sys,"argv",args), patch.object(bench,"run") as run, patch.object(bench,"render") as render:
                bench.main()
            self.assertEqual(run.call_count,4)
            render.assert_not_called()
            env=json.loads((dest/"environment.json").read_text())
            self.assertEqual(env["impl"],"cpp-go")
            self.assertEqual(env["role_binaries"]["producer"]["implementation"],"cpp")
            self.assertEqual(env["role_binaries"]["collector"]["implementation"],"go")
            self.assertEqual(env["role_binaries"]["sink"]["implementation"],"cpp")
            self.assertNotIn("binary_sha256",env)
            before=(dest/"environment.json").read_bytes()
            with patch.object(bench.sys,"argv",args), self.assertRaises(SystemExit):
                bench.main()
            self.assertEqual((dest/"environment.json").read_bytes(),before)

    def test_legacy_binary_keeps_existing_report_identity(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root); binary=root/"binary"; binary.write_bytes(b"legacy")
            dest=root/"raw"
            args=["bench.py","--binary",str(binary),"--output",str(dest),"--scenarios","steady","--repeats","1"]
            with patch.object(bench.sys,"argv",args), patch.object(bench,"run"), patch.object(bench,"render") as render:
                bench.main()
            render.assert_called_once_with(dest.resolve())
            env=json.loads((dest/"environment.json").read_text())
            self.assertEqual(env["impl"],"cpp")
            self.assertEqual(env["binary_sha256"],hashlib.sha256(binary.read_bytes()).hexdigest())
            self.assertTrue(all(item["path"]==str(binary.resolve()) for item in env["role_binaries"].values()))

    def test_mixed_requires_raw_output_mode(self):
        with tempfile.TemporaryDirectory() as root:
            dest=Path(root)/"out"
            args=["bench.py","--impl","go-cpp","--output",str(dest)]
            with patch.object(bench.sys,"argv",args), patch("sys.stderr"), self.assertRaises(SystemExit):
                bench.main()
            self.assertFalse(dest.exists())

    def test_changed_binary_is_not_launched(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root); cpp=root/"cpp"; cpp.write_bytes(b"original")
            roles=bench.role_binaries("cpp",cpp,root/"unused")
            cpp.write_bytes(b"changed")
            with patch.object(bench.subprocess,"Popen") as launch:
                with self.assertRaisesRegex(RuntimeError,"binary changed"):
                    bench.run(SimpleNamespace(role_binaries=roles),"steady","push","fifo",7,1,root)
            launch.assert_not_called()

    def test_future_comparison_jobs_alternate_matched_implementations(self):
        jobs=bench.implementation_work_items(["steady","burst"],[7,42],2,99,("cpp","go"))
        self.assertEqual(len(jobs),64)
        self.assertEqual(jobs,bench.implementation_work_items(["steady","burst"],[7,42],2,99,("cpp","go")))
        for i in range(0,len(jobs),2):
            self.assertEqual(jobs[i][:-1],jobs[i+1][:-1])
            self.assertEqual((jobs[i][-1],jobs[i+1][-1]),("cpp","go"))

    def test_seed_parser_rejects_ambiguous_and_invalid_inputs(self):
        self.assertEqual(bench.parse_seeds("7,42,2026",42),[7,42,2026])
        self.assertEqual(bench.parse_seeds(None,42),[42])
        for value in ("7,7","-1","","7,",str(2**64)):
            with self.assertRaises(ValueError):bench.parse_seeds(value,42)

    def test_schedule_covers_each_combination_and_repeats_order(self):
        a=bench.work_items(["steady","burst"],[7,42],2,99)
        b=bench.work_items(["steady","burst"],[7,42],2,99)
        self.assertEqual(a,b)
        self.assertEqual(len(a),32)
        self.assertEqual(len(set(a)),32)
        expected={(s,a,p,seed,r) for s in ("steady","burst") for a in ("push","credit")
                  for p in ("fifo","priority") for seed in (7,42) for r in (1,2)}
        self.assertEqual(set(a),expected)
