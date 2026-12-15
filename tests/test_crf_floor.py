import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import config
import converter
import db


class TestNextFloor(unittest.TestCase):
    def test_step_scales_with_how_far_over_target(self):
        # 0.95 vs 0.82 target: 6 * log2(1.159) = 1.27 -> +1
        self.assertEqual(db.next_crf_floor(30, 0.95), 31)
        # 1.64 is double the target: +6
        self.assertEqual(db.next_crf_floor(30, 1.64), 36)

    def test_at_least_one(self):
        self.assertEqual(db.next_crf_floor(30, 0.83), 31)

    def test_capped_at_crf_max(self):
        self.assertEqual(db.next_crf_floor(config.CRF_MAX - 1, 3.0), config.CRF_MAX)

    def test_unknown_or_maxed_crf_has_no_floor(self):
        self.assertIsNone(db.next_crf_floor(None, 0.95))
        self.assertIsNone(db.next_crf_floor(0, 0.95))
        self.assertIsNone(db.next_crf_floor(config.CRF_MAX, 0.95))


class TestStartCrf(unittest.TestCase):
    def test_first_conversion_uses_bitrate_crf(self):
        self.assertEqual(converter.start_crf(30, None, None, 1000), 30)

    def test_requeued_file_starts_above_last_crf(self):
        self.assertEqual(converter.start_crf(30, 30, 950, 1000), 31)
        self.assertEqual(converter.start_crf(30, 34, 1640, 1000), 40)

    def test_never_below_bitrate_crf(self):
        self.assertEqual(converter.start_crf(36, 30, 950, 1000), 36)

    def test_unknown_size_or_crf_uses_bitrate_crf(self):
        self.assertEqual(converter.start_crf(30, 33, None, 1000), 30)
        self.assertEqual(converter.start_crf(30, None, 950, 1000), 30)
        self.assertEqual(converter.start_crf(30, 33, 950, 0), 30)

    def test_crf_max_uses_bitrate_crf(self):
        self.assertEqual(converter.start_crf(30, config.CRF_MAX, 950, 1000), 30)


class TestRequeue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(config, "DB_PATH", Path(self.tmp.name) / "t.db")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        db.init_db()

    def add_done(self, name, crf, out_size, in_size=1_000_000, dur=1):
        p = Path("/m") / name
        db.upsert_pending(p, Path("/o") / name, "h264", in_size, dur)
        db.mark_done(p, out_size, crf_used=crf)
        return p

    def row(self, p):
        return db.get_any_matching(p.name)[0]

    def test_poor_ratio_requeues_and_keeps_crf_and_size(self):
        p = self.add_done("a.mkv", 30, 950_000)
        self.assertEqual(db.reset_poor_ratio(0.90), [str(p)])
        r = self.row(p)
        self.assertEqual((r["status"], r["crf_used"], r["output_size"]),
                         ("pending", 30, 950_000))

    def test_crf_max_is_not_requeued(self):
        p = self.add_done("c.mkv", config.CRF_MAX, 950_000)
        self.assertEqual(db.reset_poor_ratio(0.90), [])
        self.assertEqual(self.row(p)["status"], "done")

    def test_good_ratio_untouched(self):
        p = self.add_done("d.mkv", 30, 500_000)
        self.assertEqual(db.reset_poor_ratio(0.90), [])
        self.assertEqual(self.row(p)["status"], "done")

    def test_new_encode_replaces_crf(self):
        p = self.add_done("e.mkv", 30, 950_000)
        db.reset_poor_ratio(0.90)
        db.mark_done(p, 920_000, crf_used=31)
        self.assertEqual(self.row(p)["crf_used"], 31)
        db.reset_poor_ratio(0.90)   # still too big: next start is above 31
        r = self.row(p)
        self.assertEqual(converter.start_crf(30, r["crf_used"], r["output_size"], 1_000_000), 32)

    def test_forced_reconvert_clears_history(self):
        p = self.add_done("f.mkv", 30, 950_000)
        db.reset_to_pending(p)
        r = self.row(p)
        self.assertEqual((r["crf_used"], r["output_size"]), (None, None))


if __name__ == "__main__":
    unittest.main()
