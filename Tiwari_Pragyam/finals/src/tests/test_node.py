"""Docker-free unit tests for the lab node's rules (labs/replicated-kv/node.py) and the runner's validity rule."""
import json, os, shutil, socket, subprocess, sys, tempfile, time, unittest, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "labs", "replicated-kv"))
sys.path.insert(0, os.path.join(ROOT, "runner"))
import node    # noqa: E402
import runner  # noqa: E402


class ReplicaRuleTests(unittest.TestCase):
    def test_next_entry_is_applied(self):
        self.assertEqual(node.next_applied(0, 1), 1)
        self.assertEqual(node.next_applied(41, 42), 42)

    def test_duplicate_is_ignored(self):
        self.assertEqual(node.next_applied(5, 5), 5)
        self.assertEqual(node.next_applied(5, 1), 5)

    def test_gap_is_refused(self):
        self.assertEqual(node.next_applied(5, 7), 5)

    def test_in_order_stream_with_repeats_applies_each_entry_once(self):
        applied = 0
        for seq in [1, 1, 2, 4, 3, 2, 4, 5, 5]:       # repeats and a gap, as a retrying primary and a cut could produce
            applied = node.next_applied(applied, seq)
        self.assertEqual(applied, 5)


class LogFileTests(unittest.TestCase):
    def test_missing_file_is_empty(self):
        self.assertEqual(node.load_log("/nonexistent/log.jsonl"), [])

    def test_blank_lines_are_skipped(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "log.jsonl"); open(p, "w").write('1\n\n"two"\n')
        self.assertEqual(node.load_log(p), [1, "two"])


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


class PrimaryProcessTests(unittest.TestCase):
    def start(self, d, port):
        env = dict(os.environ, ROLE="primary", PORT=str(port), DATA_DIR=d)
        p = subprocess.Popen([sys.executable, os.path.join(ROOT, "labs", "replicated-kv", "node.py")], env=env)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        for _ in range(50):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=0.5); return p
            except Exception:
                time.sleep(0.1)
        self.fail("node did not start")

    def get(self, port):
        return json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1))["applied"]

    def put(self, port, v):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/put", data=json.dumps({"v": v}).encode(), method="POST")
        return json.load(urllib.request.urlopen(req, timeout=1))["seq"]

    def test_sequence_numbers_are_consecutive_and_survive_restart(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True); port = free_port()
        p = self.start(d, port)
        self.assertEqual([self.put(port, i) for i in range(3)], [1, 2, 3])
        self.assertEqual(self.get(port), 3)
        p.kill(); p.wait()
        self.start(d, port)
        self.assertEqual(self.get(port), 3)            # old data on the volume survives a restart
        self.assertEqual(self.put(port, "x"), 4)

    def test_empty_volume_starts_at_zero(self):
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True); port = free_port()
        self.start(d, port)
        self.assertEqual(self.get(port), 0)


class ValidityRuleTests(unittest.TestCase):
    zeros = {"primary": 0, "replica1": 0, "replica2": 0}

    def reasons(self, start=10.1, end=20.3, initial=None, skipped=False):
        return runner.validity_reasons(start, end, 10, 10, initial or self.zeros, skipped)

    def test_normal_run_is_valid(self):
        self.assertEqual(self.reasons(), [])

    def test_late_cut(self):
        self.assertEqual(self.reasons(start=13.1, end=23.3), ["timing_out_of_tolerance"])

    def test_cut_too_long_or_too_short(self):
        self.assertEqual(self.reasons(end=21.0), ["timing_out_of_tolerance"])
        self.assertEqual(self.reasons(end=19.4), ["timing_out_of_tolerance"])

    def test_tolerance_edges_are_inclusive(self):
        self.assertEqual(self.reasons(start=11.0, end=21.0), [])
        self.assertEqual(self.reasons(start=10.0, end=20.5), [])

    def test_not_restored(self):
        self.assertEqual(self.reasons(end=None, skipped=True), ["cut_not_restored"])

    def test_old_data_at_start(self):
        self.assertEqual(self.reasons(initial={"primary": 1, "replica1": 0, "replica2": 0}), ["not_clean_start"])

    def test_several_reasons_are_all_listed(self):
        self.assertEqual(self.reasons(start=13.1, end=23.3, initial={"primary": 2, "replica1": 0, "replica2": 0}),
                         ["not_clean_start", "timing_out_of_tolerance"])


if __name__ == "__main__":
    unittest.main()
