"""Audio-only rolls require opt-in and independent evidence; trace is read-only."""
import unittest
import test_studio_b2b as fixtures
from test_studio_b2a import row,intent
from taikolab.schemas import DrumHit
from taikolab.arranger.roll_spacing import assess
from taikolab.source_intent_resolver import SourceIntentAdjustment

class AudioFillTests(unittest.TestCase):
    setUp=fixtures.B2BTests.setUp
    build=fixtures.B2BTests.build

    def setup_gap(self):
        d=self.dur
        self.data["tracks"]=[row("drums",0,[d,2*d,3*d])]
        self.ov.fill_roll_density_by_course={"oni":1}
        self.analysis.audio_drum_hits=[DrumHit(time_sec=d*j/16,drum_class="snare",velocity=.9,source="dsp") for j in range(7)]
        return intent(("drums",),fidelity="develop",audio_fill_rolls=True)
    def test_audio_roll_only_in_gap(self):
        value=self.setup_gap()
        c=self.build(value)
        self.assertIn(5,c.measures[0].notes)
        self.assertIn(8,c.measures[0].notes)
        self.assertEqual(c.source_bar_trace[0],["audio_fill"])
        self.assertIn("drums",c.source_bar_trace[1])
        self.assertEqual(assess(c.measures,"oni")["malformed"],0)
        self.assertEqual(c.build_report["midi_routing"]["audio_fill_rolls"]["created"],1)
        plain=self.build(SourceIntentAdjustment(audio_fill_rolls=False).resolve(value))
        self.assertFalse(any(plain.measures[0].notes))
        self.assertEqual(plain.measures[1].notes,c.measures[1].notes)
    def test_missing_or_tab_evidence_never_fabricates_rolls(self):
        value=self.setup_gap()
        self.analysis.audio_drum_hits=[h.model_copy(update={"source":"tab"}) for h in self.analysis.audio_drum_hits]
        c=self.build(value)
        self.assertFalse(any(c.measures[0].notes))
        self.assertEqual(c.build_report["midi_routing"]["audio_fill_rolls"]["status"],"no_saved_audio_evidence")
    def test_other_source_and_existing_midi_protected(self):
        value=self.setup_gap()
        self.data["tracks"].append(row("vocals",1,[0]))
        c=self.build(intent(("vocals","drums"),fidelity="develop",audio_fill_rolls=True))
        self.assertNotIn("audio_fill",c.source_bar_trace.get(0,[]))
        c=self.build(intent(("vocals","drums"),primary_roles=("vocals",),fidelity="develop",audio_fill_rolls=True))
        self.assertNotIn(5,c.measures[0].notes)
        self.data["tracks"].pop()
        self.ov.note_edits={"oni:0:0":4}
        c=self.build(value)
        self.assertEqual(c.measures[0].notes[0],4)
        self.assertNotIn(5,c.measures[0].notes)
