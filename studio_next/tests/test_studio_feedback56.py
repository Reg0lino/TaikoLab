import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from fractions import Fraction
from taikolab.arranger.color_quota import ColorQuota
from taikolab.ui.studio_routes import open_working_tja
from taikolab.ui.chart_profiles import BUILTIN_PROFILES, PROFILE_INFO
import test_studio_feedback4 as previous
hits=previous.hits
import test_studio_b2a as f

class Feedback56Tests(unittest.TestCase):
    def test_stream_rate_is_opt_in_and_preserves_source(self):
        c=previous.Feedback4Tests().fixture(True)
        c.ov.pattern_pockets_per_bar=3
        plain=c.build(f.intent(("drums",),fidelity="preserve"))
        intent=f.intent(("drums",),fidelity="develop")
        unrestricted=c.build(intent,strength=100)
        c.ov.stream_rate_limit=7
        limited=c.build(intent,strength=100)
        report=lambda x:x.build_report["midi_routing"]["instrument_development"]["retained"]
        self.assertGreater(report(unrestricted),report(limited))
        self.assertEqual(hits(plain),{k:v for k,v in hits(limited).items() if k in hits(plain)})
    def test_color_quota_exact_and_varied(self):
        for ratio in (0.,.25,.5,.75,1.):
            gen=ColorQuota(ratio,.85)
            a=[gen.next_ka() for _ in range(32)]
            self.assertEqual(sum(a),round(32*ratio))
            if ratio in (.25,.75):self.assertGreater(len({tuple(a[j:j+8]) for j in range(0,32,8)}),1)
    def test_regular_profile_is_matched_and_archives_remain(self):
        n=BUILTIN_PROFILES["Studio Test - N - Drums Intensive"]
        p=BUILTIN_PROFILES["Studio Test - P - Drums Intensive Regular"]
        self.assertEqual({**n,"rhythm_speed_mode":"regular"},p)
        self.assertTrue(PROFILE_INFO["Studio Test - L - Drum Colors Don"]["archived"])
        self.assertFalse(PROFILE_INFO["Studio Test - O - Drums Streams"].get("archived",False))
    def test_snapshot_is_not_the_working_file(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);d=root/"test";d.mkdir()
            tja=d/"test.tja";tja.write_text("TITLE:Synthetic\n")
            cfg=SimpleNamespace(settings=SimpleNamespace(workspace_dir=str(root)),root_dir=root)
            opened=[]
            self.assertTrue(open_working_tja(cfg,"test",opened.append)["opened"])
            snap=Path(opened[0])
            try:
                self.assertEqual(snap.suffix,".txt");self.assertEqual(snap.read_bytes(),tja.read_bytes())
                snap.write_text("changed");self.assertEqual(tja.read_text(),"TITLE:Synthetic\n")
                with self.assertRaises(ValueError):open_working_tja(cfg,"../test",opened.append)
            finally:snap.unlink(missing_ok=True)
