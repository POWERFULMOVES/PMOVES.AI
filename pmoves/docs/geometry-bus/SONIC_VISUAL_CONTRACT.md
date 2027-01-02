# Sonic visual contract (v1)

This additive projection joins the existing beats-analysis, CGP v2 and
Hyperdimensions catalog paths. It changes neither the CHIT v2 schema version,
the existing fingerprint hash, nor the `geometry.cgp.v1` NATS subject.
Legacy v0.1 packets and catalog fields retain their previous meaning.

## Producer and consumer boundary

- `analyze_beats.py` measures tempo, beat events, key estimation, spectral
  features and cymatic features. Missing features must not be inferred from
  a title, filename or group average.
- `beats_to_cgp.py` places the bounded projection directly in audio
  `point.meta` before the existing CHIT signing step. The projection also
  appears as `track.sonic_features` in the Hyperdimensions beats catalog.
- `sonic_features_version: 1` and `sonic_features_hash` identify the normalized
  feature projection. The digest is SHA-256 of the Python canonical JSON
  (sorted keys, compact separators, UTF-8); it is not an audio content hash,
  an attestation, or a substitute for signature verification. Cross-language
  consumers should carry the digest as an opaque origin reference.
- Cymatic fields include measured harmonic ratio, rotational symmetry,
  tonality, symmetry, fold, onset density, spectral centroid, and up to six
  validated spectral peak tags. Beat timestamps are seconds relative to the
  track, sorted, deduplicated and capped at 64 entries. Missing fields are
  optional; the absence of a digest means no accepted measurement.
- Existing CGP signing policy controls trust; validate packets and verify
  signatures server-side as required before publishing trusted render jobs.
  Unsigned packets must not be treated as attested. No browser CHIT key or
  direct NATS credentials are needed.

## Hyperdimensions and CONCH / Creator integration

Consumer implementation is a follow-up, not implied by this producer patch.
Use the portal bridge from `services/hyperdimensions.md`; render the
per-track projection when present and fall back to existing catalog behavior
otherwise. Map cymatic parameters using
`cymatic.glyph_params_from_features(meta["cymatic"])` only when a valid fold
and either onset/centroid or an actual peak are present. Distinguish the
procedural glyph from raw observed geometry. Use measured beat times for
nozzle pulses; real-time WebAudio remains an independent live signal source.

CONCH text CGPs remain distinct from audio CGP v2 packets. Correlate a
Creator render request with the source point ID and sonic feature digest
after envelope and authorization checks. Preserve the original modality
and CHIT provenance. Do not invent new bus subjects, grant tokens, or
publish private audio paths. Use the existing Creator media-to-CGP
adapters for derivative artifacts; those are independent attestations.

Follow-on repos: locate the active Hyperdimensions portal consumer and
Creator workflow adapter at their pinned submodule revisions, add fixture
contracts against this producer, then update parent pins only after each
child PR passes its tests. The preserved Ferro-Splat prototype should use
live configuration refs and release object URLs / GPU buffers on teardown.

## Local validation

Run from the repository root:

```sh
python -m unittest pmoves.tools.tests.test_sonic_metadata -v
uv run pytest pmoves/tools/tests/test_beats_to_cgp_v2.py pmoves/tools/tests/test_beats_cgp_fence.py pmoves/tools/tests/test_cymatic.py
```

The first test uses synthetic data and no external dependencies; the
integration suite uses the existing beat tooling, schema, and signing code.
Full portal/Creator smoke tests require their respective pinned repos and
a non-production environment. No media asset is needed for these tests.
