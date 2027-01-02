"""No media assets or runtime credentials required."""
import unittest

from pmoves.tools.sonic_metadata import build_sonic_point_meta


def fixture():
    return {
        "tempo_bpm": 120, "duration_s": 4, "key": "C#", "scale": "minor",
        "key_strength": 0.7, "sample_rate": 44100, "beat_count": 4,
        "beat_times": [0.5, 1.0, 1.5, 2.0],
        "cymatic": {"n_fold": 4, "symmetry": 0.55, "harmonic_ratio": 0.6,
                    "onset_rate": 2.0, "spectral_centroid": 800,
                    "named_frequencies": [{"name": "solfeggio_528", "target_hz": 528,
                                           "peak_hz": 529, "magnitude": 0.8}]},
        "path": "private.wav", "clap_embedding": [1, 2], "timestamp": "volatile",
    }


class SonicMetadataTests(unittest.TestCase):
    def test_project_measurements_and_omit_private_fields(self):
        meta = build_sonic_point_meta(fixture())
        self.assertEqual(meta["cymatic"]["n_fold"], 4)
        self.assertEqual(meta["beat_times"], [0.5, 1.0, 1.5, 2.0])
        self.assertEqual(meta["key"], "C#")
        self.assertEqual(meta["sonic_features_version"], 1)
        self.assertEqual(len(meta["sonic_features_hash"]), 64)
        self.assertNotIn("path", meta)
        self.assertNotIn("clap_embedding", meta)

    def test_hash_is_stable_and_sensitive(self):
        record = fixture()
        original = build_sonic_point_meta(record)["sonic_features_hash"]
        record["timestamp"] = "another timestamp"
        self.assertEqual(build_sonic_point_meta(record)["sonic_features_hash"], original)
        record["cymatic"]["symmetry"] = 0.9
        self.assertNotEqual(build_sonic_point_meta(record)["sonic_features_hash"], original)

    def test_missing_and_invalid_are_not_invented(self):
        self.assertEqual(build_sonic_point_meta({}), {})
        self.assertEqual(build_sonic_point_meta({"tempo_bpm": float("nan"),
                                               "cymatic": {"n_fold": 9, "symmetry": True}}), {})
        self.assertNotIn("key", build_sonic_point_meta({"key": "C", "scale": "major",
                                                       "key_strength": 0}))

    def test_malformed_input_is_bounded(self):
        rec = fixture()
        rec["beat_times"] = [0.1, -1, 6, float("inf"), True, 0.1] + [0.2] * 100
        rec["cymatic"]["named_frequencies"] += [
            {"name": "<script>", "target_hz": 432, "peak_hz": 432, "magnitude": 1},
            {"name": "a432", "target_hz": 432, "peak_hz": 100, "magnitude": 1},
        ]
        meta = build_sonic_point_meta(rec)
        self.assertEqual(meta["beat_times"], [0.1, 0.2])
        self.assertEqual(len(meta["cymatic"]["named_frequencies"]), 1)


if __name__ == "__main__":
    unittest.main()
