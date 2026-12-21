"""Docker-free unit tests for the lab loader and safety checks (runner/runner.py). Run: python3 -m unittest discover tests"""
import os, shutil, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "runner"))
import runner  # noqa: E402

LAB = os.path.join(ROOT, "labs", "replicated-kv")


class LoaderTests(unittest.TestCase):
    def lab(self, edit_yaml=None, edit_compose=None):
        tmp = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, tmp, True)
        d = os.path.join(tmp, "lab"); shutil.copytree(LAB, d)
        for name, edit in (("lab.yaml", edit_yaml), ("compose.yaml", edit_compose)):
            if edit:
                p = os.path.join(d, name); text = open(p).read(); open(p, "w").write(edit(text))
        return os.path.join(d, "lab.yaml")

    def rejects(self, text, **kw):
        with self.assertRaises(runner.LabError) as cm:
            runner.load_lab(self.lab(**kw))
        self.assertIn(text, str(cm.exception))

    def test_valid_lab_loads_with_defaults(self):
        lab = runner.load_lab(os.path.join(LAB, "lab.yaml"))
        self.assertEqual(lab["workload"]["writes_per_second"], 5)
        self.assertEqual(lab["timeouts"]["ready_seconds"], 60)
        self.assertEqual(lab["_primary"], "primary")

    def test_missing_required_fields(self):
        self.rejects("failure.duration_seconds", edit_yaml=lambda y: y.replace("  duration_seconds: 10\n", ""))
        self.rejects("measure", edit_yaml=lambda y: "\n".join(l for l in y.splitlines() if not l.startswith("measure")))

    def test_target_rules(self):
        self.rejects("not a listed service", edit_yaml=lambda y: y.replace("target: replica1", "target: replica9"))
        self.rejects("must have role 'replica'", edit_yaml=lambda y: y.replace("target: replica1", "target: primary"))

    def test_ranges(self):
        self.rejects("outside 1 to 600", edit_yaml=lambda y: y.replace("duration_seconds: 10", "duration_seconds: 0"))
        self.rejects("outside 1 to 50", edit_yaml=lambda y: y.replace("writes_per_second: 5", "writes_per_second: 500"))
        self.rejects("start_after_seconds + duration_seconds + 5", edit_yaml=lambda y: y.replace("total_seconds: 30", "total_seconds: 24"))

    def test_unsupported_failure_type(self):
        self.rejects("only 'network_cut'", edit_yaml=lambda y: y.replace("network_cut", "delay"))

    def test_names(self):
        self.rejects("lab:", edit_yaml=lambda y: y.replace("lab: replicated-kv", "lab: Bad Name; rm"))

    def test_compose_path_must_stay_inside_lab(self):
        self.rejects("inside the lab folder", edit_yaml=lambda y: y.replace("compose: compose.yaml", "compose: ../compose.yaml"))

    def test_compose_denylist(self):
        for text, setting in (("privileged", "    privileged: true\n"), ("network_mode", "    network_mode: host\n"),
                              ("cap_add", "    cap_add: [NET_ADMIN]\n"), ("pid", "    pid: host\n")):
            self.rejects(text, edit_compose=lambda c, s=setting: c.replace("  primary:\n", "  primary:\n" + s))

    def test_bind_mounts_outside_lab(self):
        self.rejects("outside the lab folder", edit_compose=lambda c: c.replace('"./node.py:/node.py:ro", "primary-data', '"/etc:/x:ro", "primary-data'))
        self.rejects("outside the lab folder", edit_compose=lambda c: c.replace('"./node.py:/node.py:ro", "primary-data', '"../:/x:ro", "primary-data'))

    def test_service_missing_from_compose(self):
        self.rejects("not defined", edit_yaml=lambda y: y.replace("  replica2: {role: replica}", "  replica3: {role: replica}"))


class ResultCheckTests(unittest.TestCase):
    def test_ok_with_null_measure_becomes_error(self):
        lab = {"measure": ["catch_up_seconds"]}
        res = {"status": "ok", "catch_up_seconds": None, "cut_start_s": 10, "cut_end_s": 20, "notes": []}
        runner.check_result(res, lab)
        self.assertEqual(res["status"], "error")

    def test_ok_stays_ok(self):
        lab = {"measure": ["catch_up_seconds"]}
        res = {"status": "ok", "catch_up_seconds": 0.4, "cut_start_s": 10, "cut_end_s": 20, "notes": []}
        runner.check_result(res, lab)
        self.assertEqual(res["status"], "ok")

class DecreasingCountTests(unittest.TestCase):
    def test_monotonic_samples_pass(self):
        self.assertEqual(runner.decreasing([(1, "a", 1), (2, "a", 5), (3, "a", 5), (1, "b", 0)]), [])

    def test_decrease_is_reported_per_service(self):
        self.assertEqual(runner.decreasing([(1, "a", 5), (2, "a", 3), (1, "b", 2), (2, "b", 2)]), ["a"])

    def test_failed_reads_are_ignored_and_order_is_by_time(self):
        self.assertEqual(runner.decreasing([(3, "a", 9), (1, "a", 4), (2, "a", None)]), [])

    def test_decrease_makes_run_invalid(self):
        r = runner.validity_reasons(10.1, 20.2, 10, 10, {"a": 0}, False, ["a"])
        self.assertEqual(r, ["applied_decreased"])


if __name__ == "__main__":
    unittest.main()
