"""Bounded audio-analysis metadata shared by CHIT and visual consumers.

Only measured, JSON-safe features are projected. Missing fields stay missing.
The digest identifies this projection, not the audio bytes or its authenticity.
"""
from __future__ import annotations

import hashlib
import json
import math

_UNIT_FIELDS = ("harmonic_ratio", "tonality", "rotational_symmetry", "symmetry")
_FOLDS = {1, 2, 3, 4, 6, 12}
_KEYS = {"C", "C#", "Db", "D", "D#", "Eb", "E", "F", "F#", "Gb", "G",
         "G#", "Ab", "A", "A#", "Bb", "B"}
# Same cultural labels as cymatic.NAMED_FREQUENCIES; tags are signal facts.
_NAMED = {7.83: "schumann", 40.0: "gamma", 136.1: "om", 432.0: "a432",
          **{float(f): f"solfeggio_{f}" for f in
             (174, 285, 396, 417, 528, 639, 741, 852, 963)}}


def _number(value, low=0.0, high=1.0):
    if type(value) not in (int, float) or not low <= value <= high:
        return None
    return float(value) if math.isfinite(value) else None


def _fields(source, limits):
    result = {}
    for key, high in limits.items():
        value = _number(source.get(key), high=high)
        if value is not None:
            result[key] = value
    return result


def _frequency_tags(value):
    if not isinstance(value, list):
        return []
    tags = {}
    for tag in value[:64]:
        if not isinstance(tag, dict):
            continue
        target = _number(tag.get("target_hz"), high=20000)
        name = _NAMED.get(target)
        peak = _number(tag.get("peak_hz"), high=20000)
        magnitude = _number(tag.get("magnitude"))
        if name is None or tag.get("name") != name or peak is None or magnitude is None:
            continue
        if not target * 2 ** (-60 / 1200) <= peak <= target * 2 ** (60 / 1200):
            continue
        entry = {"name": name, "target_hz": target, "peak_hz": peak,
                 "magnitude": magnitude}
        old = tags.get(target)
        if old is None or (-magnitude, peak) < (-old["magnitude"], old["peak_hz"]):
            tags[target] = entry
    return sorted(tags.values(), key=lambda t: (-t["magnitude"], t["target_hz"]))[:6]


def project_sonic_features(record: dict) -> dict:
    """Return a stable, bounded v1 projection; do not carry arbitrary metadata."""
    result = _fields(record, {"tempo_bpm": 1000, "spectral_centroid": 384000,
                              "spectral_flatness": 1, "onset_rate": 10000,
                              "key_strength": 1})
    for key, high in (("sample_rate", 768000), ("beat_count", 10000000)):
        value = record.get(key)
        if type(value) is int and 0 <= value <= high and (key != "sample_rate" or value):
            result[key] = value
    if (isinstance(record.get("key"), str) and record["key"] in _KEYS
            and record.get("scale") in ("major", "minor")
            and result.get("key_strength", 0) > 0):
        result.update(key=record["key"], scale=record["scale"])
    beats = record.get("beat_times")
    if isinstance(beats, list):
        duration = _number(record.get("duration_s"), high=864000)
        valid = [_number(t, high=duration if duration is not None else 864000)
                 for t in beats[:64]]
        result["beat_times"] = sorted({t for t in valid if t is not None})
    cym = record.get("cymatic")
    if isinstance(cym, dict) and cym:
        measured = _fields(cym, {**dict.fromkeys(_UNIT_FIELDS, 1),
                                 "onset_rate": 10000, "spectral_centroid": 384000})
        fold = cym.get("n_fold")
        if type(fold) is int and fold in _FOLDS:
            measured["n_fold"] = fold
        if "named_frequencies" in cym and isinstance(cym["named_frequencies"], list):
            measured["named_frequencies"] = _frequency_tags(cym["named_frequencies"])
        if measured:
            result["cymatic"] = measured
    return result


def build_sonic_point_meta(record: dict) -> dict:
    """Metadata additions for existing audio CGP v2 and visual catalog rows."""
    features = project_sonic_features(record)
    if not features:
        return {}
    payload = json.dumps(features, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {**features, "sonic_features_version": 1,
            "sonic_features_hash": hashlib.sha256(payload.encode("utf-8")).hexdigest()}
