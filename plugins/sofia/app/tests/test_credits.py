"""Credits: run reports -> dollars per session -> credits for the panel."""
import json, os, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))


class CreditsTest(unittest.TestCase):
    def setUp(self):
        os.environ["SOFIA_HOME"] = tempfile.mkdtemp()

    def run_file(self, ticket, n, session, usd):
        from sofia import config
        path = config.path("runs", ticket, "run-%d.json" % n)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump({"type": "result", "session_id": session, "total_cost_usd": usd}, f)

    def test_a_session_counts_once_at_its_highest_report(self):
        from sofia import credits
        self.run_file("a", 1, "s1", 3.0)
        self.run_file("a", 2, "s1", 4.5)    # the same session resumed: its report already holds the first 3.0
        self.run_file("a", 3, "s2", 1.5)    # rebuilt from scratch
        t = {"id": "a"}
        credits.collect(t)
        self.assertEqual(t["spent"], {"s1": 4.5, "s2": 1.5})

    def test_missing_or_broken_reports_never_lower_the_sum(self):
        from sofia import config, credits
        self.run_file("a", 1, "s1", 3.0)
        with open(config.path("runs", "a", "run-2.json"), "w") as f:
            f.write("")
        t = {"id": "a", "spent": {"s0": 9.0, "s1": 5.0}}
        credits.collect(t)
        self.assertEqual(t["spent"], {"s0": 9.0, "s1": 5.0})

    def test_a_production_ticket_id_with_its_space(self):
        from sofia import credits
        self.run_file("a@Design Production", 1, "s1", 3.0)
        t = {"id": "a@Design Production"}
        credits.collect(t)
        self.assertEqual(t["spent"], {"s1": 3.0})

    def test_snapshot_in_credits(self):
        from sofia import config, credits
        cfg = dict(config.DEFAULTS, credit_limits={"Bob@x.com": 100})
        state = {"tickets": {"a": {"spent": {"s1": 4.5, "s2": 1.5}, "owner_email": "Ann@x.com"},
                             "b": {"spent": {"s3": 3.0}}, "c": {}}}
        self.assertEqual(credits.snapshot(cfg, state),
                         {"used": 60, "month": 0, "monthly": 10000, "limits": {"bob@x.com": 100}})

    def test_the_balance_is_counted_by_month(self):
        import time
        from sofia import config, credits
        now, last = credits.month_of(), credits.month_of(time.time() - 40 * 86400)
        self.run_file("a", 1, "s1", 3.0)
        os.utime(config.path("runs", "a", "run-1.json"), (time.time() - 40 * 86400,) * 2)
        self.run_file("a", 2, "s1", 4.5)    # resumed this month: only the new 1.5 is this month's
        t = {"id": "a", "spent": {"s1": 4.5}}        # counted before months were kept
        credits.collect(t)
        self.assertEqual(t["spent_month"], {last: 3.0, now: 1.5})
        self.run_file("a", 3, "s1", 6.0)
        credits.collect(t)
        credits.collect(t)                  # read twice: counted once
        self.assertEqual(t["spent_month"], {last: 3.0, now: 3.0})
        snap = credits.snapshot(dict(config.DEFAULTS), {"tickets": {"a": t}})
        self.assertEqual((snap["used"], snap["month"]), (40, 20))


if __name__ == "__main__":
    unittest.main()
