"""Roll controls: distinguish MIDI sustains, drum fills and balloon conversion."""
from pathlib import Path
import unittest
from taikolab.ui.chart_profiles import BUILTIN_PROFILES, PROFILE_INFO

STATIC=Path(__file__).resolve().parents[1]/"src/taikolab/ui/static"
class RollControlTests(unittest.TestCase):
    def test_s_profile_has_independent_roll_controls(self):
        name="Studio Test - S - Vocal Holds Over Blend"
        profile=BUILTIN_PROFILES[name]
        self.assertEqual(PROFILE_INFO[name]["midi_routing_recipe"]["sustain_rolls"],100)
        self.assertEqual(profile["source_balloon_share"],.25)
        self.assertEqual(set(profile["fill_roll_density_by_course"].values()),{0.0})
    def test_roll_controls_grouped_and_unique(self):
        for filename,ids in (("wizard.html",("rollsEasyInput","midiRoutingSustain","SourceBalloonShareInput")),
                             ("index.html",("ctrlCourseRolls","cbMidiSustain","ctrlSourceBalloonShare"))):
            raw=(STATIC/filename).read_text(encoding="utf-8")
            tokens=[f'id="{x}"' for x in ids]
            for token in tokens:self.assertEqual(raw.count(token),1)
            offsets=[raw.index(t) for t in tokens]
            self.assertEqual(offsets,sorted(offsets))
            if filename=="index.html":
                self.assertLess(offsets[-1]-offsets[0],4000)
            else:
                self.assertLess(raw.index('id="midiRoutingSustain"'),raw.index('id="advancedPlayability"'))
