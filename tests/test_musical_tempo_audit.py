import copy
import unittest

from taikolab.arranger.musical_tempo_audit import audit


def fixture(source_bpm, pulse_factor, n=16, meter=(4,4)):
    duration=60/source_bpm*4*meter[0]/meter[1]
    data={"song_id":"synthetic","midi_measure_spans":[
        {"solver_bar_index":i,"start_sec":i*duration,"end_sec":(i+1)*duration,
         "numerator":meter[0],"denominator":meter[1]} for i in range(n)],
        "drum_hits":[]}
    # Alternating drum pulse independently generated at proposed musical tempo.
    for i in range(int(n*4*pulse_factor)):
        t=i*60/(source_bpm*pulse_factor)
        if t >= n*duration: break
        data["drum_hits"].append({"time_sec":t,"drum_class":"kick" if i%2==0 else "snare","source":"tab"})
    return data


class TempoAuditTests(unittest.TestCase):
    def check_factor(self,bpm,factor):
        d=fixture(bpm,factor)
        original=copy.deepcopy(d)
        r=audit(d)
        self.assertEqual([w["selected_factor"] for w in r["windows"]],[factor,factor])
        self.assertEqual(d,original)
        self.assertEqual(r["windows"][0]["musical_bpm"],round(bpm*factor,2))

    def test_half_from_double_notation(self):
        self.check_factor(282,.5)

    def test_fast_actual_backbeat_not_halved(self):
        self.check_factor(282,1)

    def test_double_from_slow_notation(self):
        self.check_factor(90,2)

    def test_synthetic_183_bpm_backbeat_not_forced_down(self):
        self.check_factor(183,1)

    def test_missing_snare_is_not_inferred(self):
        d=fixture(282,.5)
        d["drum_hits"]=[h for h in d["drum_hits"] if h["drum_class"]=="kick"]
        r=audit(d)
        self.assertEqual(r["status_counts"],{"insufficient_evidence":2})
        self.assertTrue(all(w["selected_factor"]==1 for w in r["windows"]))

    def test_conflicting_snare_patterns_are_ambiguous(self):
        d=fixture(282,.5)
        d["drum_hits"] += [h for h in fixture(282,1)["drum_hits"] if h["drum_class"]=="snare"]
        r=audit(d)
        self.assertEqual(r["status_counts"],{"ambiguous":2})
        self.assertTrue(all(w["selected_factor"]==1 for w in r["windows"]))

    def test_odd_meter_preserved(self):
        r=audit(fixture(183,1,meter=(5,4)))
        self.assertEqual(r["status_counts"],{"unsupported_meter":2})

    def test_gp_section_boundary_and_unresolved_marker(self):
        d=fixture(282,.5)
        d["gp_hints"]={"sections":[{"label":"Verse 1","bar_idx":0,"time_sec":0},
             {"label":"Verse 2","bar_idx":6,"time_sec":d["midi_measure_spans"][6]["start_sec"]},
             {"label":"Chorus","bar_idx":14}]}
        r=audit(d,gp_present=True)
        self.assertEqual(r["repeat_label_candidates"],{"verse":[1,7]})
        self.assertEqual(len(r["gp_unresolved_markers"]),1)
        self.assertEqual(r["windows"][1]["first_bar"],7)
        self.assertEqual(r["windows"][1]["gp_section"],"Verse 2")

    def test_does_not_mix_audio_and_tab(self):
        d=fixture(282,.5)
        d["drum_hits"] += [dict(h,source="adtof") for h in fixture(282,1)["drum_hits"]]
        r=audit(d)
        self.assertEqual(r["status_counts"],{"alternate_pulse_supported":2})

    def test_tempo_change_starts_new_window(self):
        a=fixture(282,.5,n=8)
        b=fixture(183,1,n=8)
        offset=a["midi_measure_spans"][-1]["end_sec"]
        a["midi_measure_spans"] += [dict(s,start_sec=s["start_sec"]+offset,end_sec=s["end_sec"]+offset,
                                         solver_bar_index=s["solver_bar_index"]+8) for s in b["midi_measure_spans"]]
        a["drum_hits"] += [dict(h,time_sec=h["time_sec"]+offset) for h in b["drum_hits"]]
        r=audit(a,window_size=16)
        self.assertEqual([w["selected_factor"] for w in r["windows"]],[.5,1])


if __name__=="__main__":
    unittest.main()
