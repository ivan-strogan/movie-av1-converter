import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import verify


def stream(kind, duration_tag=None, duration=None):
    s = {"codec_type": kind, "tags": {}}
    if duration_tag:
        s["tags"]["DURATION"] = duration_tag
    if duration is not None:
        s["duration"] = str(duration)
    return s


class TestContentDuration(unittest.TestCase):
    def test_subtitle_running_past_the_end_is_ignored(self):
        probe = {
            "streams": [
                stream("video", "02:15:11.000000000"),
                stream("audio", "02:15:11.200000000"),
                stream("subtitle", "02:16:23.883000000", duration=8183.88),
            ],
            "format": {"duration": "8183.88"},
        }
        self.assertAlmostEqual(verify.content_duration(probe), 8111.2, places=3)

    def test_uses_longest_of_video_and_audio(self):
        probe = {"streams": [stream("video", "00:01:00.000000000"),
                             stream("audio", "00:01:00.500000000")],
                 "format": {"duration": "999"}}
        self.assertAlmostEqual(verify.content_duration(probe), 60.5, places=3)

    def test_falls_back_to_stream_duration(self):
        probe = {"streams": [stream("video", duration=42.0)], "format": {"duration": "999"}}
        self.assertEqual(verify.content_duration(probe), 42.0)

    def test_falls_back_to_container_when_no_tags(self):
        probe = {"streams": [stream("video"), stream("audio")],
                 "format": {"duration": "3789.658"}}
        self.assertEqual(verify.content_duration(probe), 3789.658)

    def test_bad_tag_falls_back(self):
        probe = {"streams": [stream("video", "garbage")], "format": {"duration": "12.5"}}
        self.assertEqual(verify.content_duration(probe), 12.5)

    def test_no_streams(self):
        self.assertEqual(verify.content_duration({}), 0.0)

    def test_tag_parsing(self):
        self.assertAlmostEqual(verify._tag_seconds("01:03:09.440000000"), 3789.44, places=3)
        self.assertEqual(verify._tag_seconds(""), 0.0)
        self.assertEqual(verify._tag_seconds(None), 0.0)


class TestDurationDelta(unittest.TestCase):
    def test_subtitle_stretched_container_still_matches_by_tracks(self):
        # container 10952.74 (subtitle), tracks 10951.503, output 10951.50
        self.assertAlmostEqual(verify.duration_delta(10951.50, 10952.74, 10951.503), 0.003, places=3)

    def test_matches_container_when_tracks_differ(self):
        self.assertAlmostEqual(verify.duration_delta(100.0, 100.2, 90.0), 0.2, places=3)

    def test_real_mismatch_still_reported(self):
        self.assertAlmostEqual(verify.duration_delta(50.0, 100.0, 99.0), 49.0, places=3)

    def test_no_usable_source_duration(self):
        self.assertIsNone(verify.duration_delta(50.0, 0.0, 0.0))
        self.assertIsNone(verify.duration_delta(50.0))


class TestPacketsEnd(unittest.TestCase):
    def test_last_packet_end(self):
        csv = "8177.830000,0.041000\n8177.872000,0.041000\n8177.913000,0.041000\n"
        self.assertAlmostEqual(verify.packets_end(csv), 8177.954, places=3)

    def test_uses_latest_even_if_out_of_order(self):
        self.assertAlmostEqual(verify.packets_end("10.0,0.04\n10.08,0.04\n10.04,0.04\n"), 10.12, places=3)

    def test_missing_duration_and_junk_lines(self):
        self.assertAlmostEqual(verify.packets_end("5.0,N/A\n\nnot,a,packet\n6.5\n"), 6.5, places=3)

    def test_empty(self):
        self.assertEqual(verify.packets_end(""), 0.0)

    def test_dropped_audio_track_case(self):
        # container 8179.008 (dropped track), tracks fall back to container,
        # video really ends 8177.954, output 8177.95
        d = verify.duration_delta(8177.95, 8179.008, 8179.008, 8177.954)
        self.assertAlmostEqual(d, 0.004, places=3)

    def test_truncated_video_still_fails(self):
        self.assertGreater(verify.duration_delta(8100.0, 8179.008, 8179.008, 8177.954), 0.5)


if __name__ == "__main__":
    unittest.main()
