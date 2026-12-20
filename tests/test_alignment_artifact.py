import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest

from taikolab.ingest.alignment.artifact import (
    AlignmentArtifact, atomic_write_bytes, capture_artifact,
    fingerprint_file, load_alignment_artifact,
)
from taikolab.ingest.alignment.score_map import build_score_map
from taikolab.schemas import SongAnalysis


def _fixture():
    # Meter 4/4, 120 BPM, two complete bars and a short terminal bar.
    score = build_score_map(NS(ticks_per_beat=480, type=1, tracks=[[
        NS(type="note_on", time=240, channel=9, note=36, velocity=90),
        NS(type="note_on", time=1800, channel=9, note=38, velocity=90),
        NS(type="note_on", time=1920, channel=9, note=36, velocity=90),
        NS(type="end_of_track", time=360),
    ]]), source_sha256="a" * 64)
    payload = dict(
        score=score, track_names=("Drums",),
        # First original bar split into two; last bar padded by legacy parser.
        solver_bars=[(0, 1, 240, 4, 4), (1, 2, 240, 4, 4),
                     (2, 4, 120, 4, 4), (4, 6, 120, 4, 4)],
        # First solver span clipped out; retained last span clipped at audio duration.
        kept_indices=[1, 2, 3],
        warped_bars=[(0, 1, 240, 4, 4, 0, 1),
                     (1, 3, 120, 4, 4, 1, 2),
                     (3, 3.5, 120, 4, 4, 3, 2)],
        score_knots=[0, 6], audio_knots=[-1, 5],
        reference_duration=3.5, solver="manual-offset", ingest_mode="cpu_hpss",
        alignment_id="fixture", analysis_bytes=b'{"alignment_id":"fixture","audio_path":"mix.wav"}',
        audio_sha256=hashlib.sha256(b"audio").hexdigest(),
        input_audio_sha256="b" * 64, gp_sha256="c" * 64,
        gp_bar_meters={0: (4, 4), 1: (6, 8)},
    )
    return payload


class AlignmentArtifactTests(unittest.TestCase):
    def test_preserve_exact_raw_and_kept_lineage(self):
        a = capture_artifact(**_fixture())
        self.assertEqual([b.source_bar_ids for b in a.output_bars], [(0,), (1,), (2,)])
        self.assertEqual([b.solver_bar_index for b in a.output_bars], [1, 2, 3])
        self.assertEqual(a.output_bars[-1].lineage, "padded")
        self.assertEqual(a.output_bars[-1].full_audio_end_sec, 5)
        self.assertEqual(a.output_bars[-1].audio_end_sec, 3.5)
        self.assertEqual(a.source_events[0].bar_fraction, "1/8")
        self.assertEqual(a.source_events[-1].bar_id, 2)
        self.assertEqual(a.source_bars[-1].end_tick, "4320")
        self.assertIn("gp_raw_bar_count_or_indices_differ", a.diagnostics)
        self.assertIn("gp_raw_meter_disagreement", a.diagnostics)
        self.assertNotIn("legacy_gp_output_indices_not_raw_ids", a.diagnostics)
        self.assertEqual(AlignmentArtifact.model_validate_json(a.model_dump_json()), a)

    def test_split_lineage_repeats_original_id_and_flags_gp_index_shift(self):
        p = _fixture()
        p.update(kept_indices=[0, 1, 2, 3],
                 score_knots=[0, 6], audio_knots=[0, 6],
                 reference_duration=6,
                 warped_bars=[(0, 1, 240, 4, 4, 0, 1),
                              (1, 2, 240, 4, 4, 1, 1),
                              (2, 4, 120, 4, 4, 2, 2),
                              (4, 6, 120, 4, 4, 4, 2)])
        a = capture_artifact(**p)
        self.assertEqual([b.source_bar_ids for b in a.output_bars], [(0,), (0,), (1,), (2,)])
        self.assertIn("legacy_gp_output_indices_not_raw_ids", a.diagnostics)

    def test_crossing_legacy_bar_explicitly_marked(self):
        p = _fixture()
        p.update(solver_bars=[(0, 3, 80, 4, 4)],
                 kept_indices=[0], warped_bars=[(0, 2, 80, 4, 4, -1, 3)])
        a = capture_artifact(**p)
        self.assertEqual(a.output_bars[0].source_bar_ids, (0, 1))
        self.assertEqual(a.output_bars[0].lineage, "crosses")

    def test_nonmonotonic_warp_rejected(self):
        for k in [[0, 0], [1, 0], [0, float("nan")]]:
            p = _fixture()
            p["audio_knots"] = k
            with self.assertRaises(ValueError):
                capture_artifact(**p)

    def test_binding_rejects_stale_analysis_or_audio(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            p = _fixture()
            a = capture_artifact(**p)
            atomic_write_bytes(root / "analysis.json", p["analysis_bytes"])
            atomic_write_bytes(root / "alignment.json", a.model_dump_json().encode())
            atomic_write_bytes(root / "mix.wav", b"audio")
            self.assertEqual(load_alignment_artifact(root), a)
            self.assertEqual(fingerprint_file(root / "mix.wav").digest, a.audio_sha256)
            (root / "mix.wav").write_bytes(b"other")  # same size replacement
            self.assertIsNone(load_alignment_artifact(root))
            (root / "mix.wav").write_bytes(b"audio")
            (root / "analysis.json").write_bytes(p["analysis_bytes"] + b" ")
            self.assertIsNone(load_alignment_artifact(root))
            (root / "analysis.json").write_bytes(p["analysis_bytes"])
            (root / "alignment.json").write_text('{"schema_version":2}')
            self.assertIsNone(load_alignment_artifact(root))

    def test_legacy_analysis_does_not_require_sidecar(self):
        analysis = SongAnalysis(song_id="old", title="Old", audio_path="mix.wav", duration_sec=2)
        self.assertIsNone(analysis.alignment_id)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "analysis.json").write_text(analysis.model_dump_json())
            self.assertIsNone(load_alignment_artifact(root))
