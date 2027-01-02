"""Named starter arrangements using existing chart controls only.

The catalog is not a difficulty classifier. Profiles are starting points, not
guaranteed motif counts. Saved user profiles remain in wizard preferences.
"""
from __future__ import annotations

from taikolab.schemas import ChartControlSettings

COURSES = ("easy", "normal", "hard", "oni")
BUILTIN_PROFILES: dict[str, dict] = {}
PROFILE_INFO: dict[str, dict] = {}


def _add(name, description, *, modes=("hybrid", "hybrid", "drums", "drums"),
         density=(.85, .95, 1.0, 1.15), doubles=(0, 0, .10, .20),
         triples=(0, .10, .45, .65), quads=(0, 0, 0, .25),
         complexity=(0, .05, .10, .45), rolls=(.35, .25, .05, 0),
         variation=(0, 0, 0, .05), policy="strict", style="hybrid",
         cadence="classic_4bar", blend="simultaneous", lead="drums",
         hats="adaptive", ride="accents_and_solo", cymbals=.80,
         sync=.20, snare=.15, balance=.35, variety=0., selective=False,
         max_hits=8, max_bpm=250, ramp=.55, kusu=.10, big=.90,
         quiet="empty", vocal=.36, guitar=.53, motifs=()):
    def by_course(values):
        return dict(zip(COURSES, values, strict=True))

    raw = dict(
        big_note_threshold=big, quiet_guitar_rms_threshold=.25,
        quiet_guitar_behavior=quiet, fill_roll_density_by_course=by_course(rolls),
        groove_double_density_by_course=by_course(doubles),
        groove_triple_density_by_course=by_course(triples),
        groove_quad_density_by_course=by_course(quads),
        groove_triple_complexity_by_course=by_course(complexity),
        groove_stream_density_by_course=by_course((0, 0, 0, 0)),
        groove_triple_style=style, groove_phrase_cadence=cadence,
        groove_triple_max_hits=max_hits, groove_triple_max_bpm=max_bpm,
        groove_triple_ramp=ramp, section_phrase_variety=variety,
        snare_upbeat_triple_chance=snare, groove_syncopation_variety=sync,
        groove_don_kat_balance=balance, kusudama_density=kusu,
        enable_big_notes=False, fold_blasts_to_rolls=False,
        hihat_mode=hats, ride_cymbal_mode=ride, cymbal_sensitivity=cymbals,
        vocal_min_strength=vocal, guitar_min_strength=guitar,
        default_blend_style=blend, default_phrasing_lead=lead,
        selective_phrase_parts=selective,
        difficulty_overrides={
            c: dict(follow_mode=m, source_policy=policy, density_scale=d,
                    phrase_variation=v)
            for c, m, d, v in zip(COURSES, modes, density, variation, strict=True)
        },
    )
    # Ura gets a deliberately distinct starting point for creative presets.
    # Fidelity profiles and explicitly disabled pattern families stay faithful.
    for key in tuple(raw):
        if key.endswith("_by_course"):
            raw[key]["ura"] = raw[key]["oni"]
    ura = dict(raw["difficulty_overrides"]["oni"])
    if any(v[-1] > 0 for v in (doubles, triples, quads)):
        for key, boost in (
            ("groove_double_density_by_course", .05),
            ("groove_triple_density_by_course", .10),
            ("groove_quad_density_by_course", .10),
            ("groove_triple_complexity_by_course", .10),
        ):
            value = raw[key]["oni"]
            if value > 0:
                raw[key]["ura"] = round(min(1., value + boost), 3)
        ura["phrase_variation"] = round(min(1., variation[-1] + .10), 3)
    raw["difficulty_overrides"]["ura"] = ura
    # Validate at source. Avoid injecting unrelated schema defaults into a profile.
    raw.update(tom_mode="faithful" if name in ("Drum Fidelity", "Odd-Meter Fidelity") else "legacy",
               tom_ka_bias=.5, tom_alternate=False)
    ChartControlSettings.model_validate(raw)
    BUILTIN_PROFILES[name] = raw
    PROFILE_INFO[name] = {"description": description, "motifs": list(motifs)}


_add("Drum Fidelity", "Strict drum sources with no generated fills or color variation. Hi-hat, ride and big notes off; course density limits still apply.",
     modes=("drums",)*4, density=(.85, 1., 1.15, 1.5), doubles=(0,)*4, triples=(0,)*4,
     quads=(0,)*4, complexity=(0,)*4, rolls=(0,)*4, variation=(0,)*4,
     style="pockets", hats="ignore", ride="ignore", cymbals=1., sync=0, snare=0, kusu=0)
_add("Accented Drum Groove", "Kick/snare-led drums, adaptive hi-hats and restrained mostly simple clusters. Leaves space around the groove.",
     modes=("drums",)*4, doubles=(0, 0, .15, .25), triples=(0, .05, .35, .50),
     quads=(0, 0, 0, .10), complexity=(0, 0, .10, .25), style="pockets",
     motifs=("DD", "DDD", "KKK"))
_add("Classic Arcade Patterns", "Four-bar phrasing with simple Hard clusters and mixed Oni turnarounds. Drums lead the higher courses; guitar can support lower courses.",
     motifs=("DDD", "DDK", "DDKK"))
_add("Four-Bar Escalation", "Hybrid phrases favor a pickup in bar 2 and a stronger ending in bar 4 of eligible four-bar runs.",
     cadence="escalate_4bar", triples=(0, .10, .50, .75), quads=(0, 0, 0, .40),
     doubles=(0, 0, .15, .30), complexity=(0, .05, .15, .55), ramp=.70,
     motifs=("DDD", "DDK", "DDKK"))
_add("Eight-Bar Call & Response", "Drums lead an alternating four-bar source blend; eight-bar pattern cadence favors phrase endings around bars 3–4 and 7–8 in eligible runs.",
     modes=("hybrid", "hybrid", "hybrid", "all_balanced"), cadence="call_resp_8bar",
     blend="alt_4bar", triples=(0, .10, .45, .70), quads=(0, 0, 0, .35),
     complexity=(0, .05, .15, .50), motifs=("DDD", "KKK", "DDKK"))
_add("Melodic & Vocal Phrasing", "Vocals and instruments lead Easy/Normal; Hard and Oni add drums with alternating two-bar phrasing.",
     modes=("vocals_guitar", "vocals_guitar", "drums_vocals", "all_balanced"),
     blend="alt_2bar", lead="vocals", policy="preferred", density=(.8, .9, 1., 1.05),
     triples=(0, .05, .25, .45), quads=(0, 0, 0, .15), complexity=(0, 0, .10, .30),
     quiet="downbeat", motifs=("DD", "DK", "DDD"))
_add("Riff & Double-Bass Drive", "Kick/snare and guitar attack focus, reduced cymbal clutter, higher Oni density with turnarounds.",
     modes=("hybrid", "hybrid", "drums", "hybrid"), density=(.85, .95, 1.15, 1.45),
     cadence="turnaround", doubles=(0, .05, .25, .45), triples=(0, .10, .40, .65),
     quads=(0, 0, 0, .40), complexity=(0, .05, .10, .40), cymbals=.60,
     hats="accents", ride="ignore", balance=.20, max_bpm=280, motifs=("DD", "DDD", "DDDD"))
_add("Syncopation & Gallops", "Pocket phrasing with a stronger offbeat/gallop preference, snare-upbeat figures and moderate mixed colors.",
     style="pockets", cadence="asymmetric", sync=.80, snare=.55, balance=.35,
     doubles=(0, .05, .20, .35), triples=(0, .10, .40, .60),
     quads=(0, 0, 0, .25), complexity=(0, .05, .15, .50), motifs=("D.DD", "K.KK", "DDK"))
_add("Technical Pattern Mix", "More varied Oni phrases with mixed triples, quads and mini-streams; Hard remains centered on doubles and triples.",
     modes=("hybrid", "hybrid", "drums", "all_balanced"), density=(.85, .95, 1.1, 1.40),
     doubles=(0, .05, .20, .40), triples=(0, .15, .55, .85), quads=(0, 0, 0, .65),
     complexity=(0, .10, .15, .80), cadence="asymmetric", max_hits=10, max_bpm=280,
     variation=(0, 0, 0, .15), motifs=("DDK", "DDKK", "DDKKDD"))
_add("Odd-Meter Fidelity", "Drum sources and no synthetic clusters. Keeps existing aligned meter and subdivisions; hi-hat and ride off.",
     modes=("drums",)*4, density=(.85, 1., 1.15, 1.45), doubles=(0,)*4,
     triples=(0,)*4, quads=(0,)*4, complexity=(0,)*4, rolls=(0,)*4,
     variation=(0,)*4, style="pockets", hats="ignore", ride="ignore", sync=0, snare=0, kusu=0)
_add("Dense Streams & Endurance", "Higher Oni/Ura density, frequent eligible quads and mini-streams using the legacy Hybrid phrase engine. Hard still avoids generated quads.",
     modes=("hybrid", "hybrid", "drums", "hybrid"), density=(.90, 1., 1.15, 1.65),
     doubles=(0, .05, .25, .45), triples=(0, .15, .55, .90), quads=(0, 0, 0, .90),
     complexity=(0, .10, .15, .85), cadence="escalate_4bar", max_hits=10,
     max_bpm=290, ramp=.75, cymbals=.65, motifs=("DDDD", "DDKK", "DDKKDDKK"))

# Rhythm test starters: matched baseline, explicit five-course values.
# Existing presets and saved user profiles are deliberately unchanged.
def _rhythm_test(name, description, *, style, cadence="classic_4bar",
                 triples=(0,0,0,0,0), doubles=(0,0,0,0,0),
                 quads=(0,0,0,0,0), streams=(0,0,0,0,0),
                 complexity=(0,0,0,0,0), variation=(0,0,0,0,0),
                 policy="preferred", density=(.85,1.,1.,1.15,1.25),
                 sync=.20, snare=.15, balance=.35, ramp=.55, max_bpm=250,
                 max_hits=8, motifs=()):
    courses=("easy","normal","hard","oni","ura")
    # All sliders are explicit, including zero. Avoid old caps and automatic
    # Ura boosts affecting this repeatable comparison.
    raw={
        "target_highway_speed":210,
        "big_note_threshold":.90,
        "quiet_guitar_rms_threshold":.25,
        "quiet_guitar_behavior":"empty",
        "enable_big_notes":False,
        "fold_blasts_to_rolls":False,
        "hihat_mode":"ignore",
        "ride_cymbal_mode":"ignore",
        "tom_mode":"faithful",
        "tom_ka_bias":.5,
        "tom_alternate":False,
        "cymbal_sensitivity":.65,
        "vocal_min_strength":.36,
        "guitar_min_strength":.53,
        "default_blend_style":"adaptive",
        "default_phrasing_lead":"drums",
        "selective_phrase_parts":True,
        "section_phrase_variety":0.,
        "auto_section_on_build":True,
        "groove_triple_style":style,
        "groove_phrase_cadence":cadence,
        "groove_triple_max_bpm":max_bpm,
        "groove_triple_max_hits":max_hits,
        "groove_triple_ramp":ramp,
        "groove_syncopation_variety":sync,
        "snare_upbeat_triple_chance":snare,
        "groove_don_kat_balance":balance,
        "kusudama_density":0.,
        "fill_roll_density_by_course":dict.fromkeys(courses,0.),
        "groove_double_density_by_course":dict(zip(courses,doubles,strict=True)),
        "groove_triple_density_by_course":dict(zip(courses,triples,strict=True)),
        "groove_quad_density_by_course":dict(zip(courses,quads,strict=True)),
        "groove_stream_density_by_course":dict(zip(courses,streams,strict=True)),
        "groove_triple_complexity_by_course":dict(zip(courses,complexity,strict=True)),
        "difficulty_overrides":{
            course:{"follow_mode":"drums","source_policy":policy,
                    "density_scale":d,"phrase_variation":v}
            for course,d,v in zip(courses,density,variation,strict=True)
        },
        "hori_overrides":{
            "max_nps_easy":2.2,"min_gap_ms_easy":240,
            "max_nps_normal":3.8,"min_gap_ms_normal":135,
            "max_nps_hard":9.0,"min_gap_ms_hard":65,
            "max_nps_oni":11.5,"min_gap_ms_oni":55,
            "max_nps_ura":13.5,"min_gap_ms_ura":45,
            "blast_bpm_threshold":215,"min_roll_duration_sec":.35,
        },
    }
    ChartControlSettings.model_validate(raw)
    BUILTIN_PROFILES[name]=raw
    PROFILE_INFO[name]={"description":description,"motifs":list(motifs)}


_rhythm_test("Rhythm Test - Drum Reference",
    "Control chart: strict kick/snare-led drums, no synthetic bursts, hi-hat/ride off. Test the grid and source alignment before comparing creative charts.",
    style="pockets",policy="strict",sync=0,snare=0)

_rhythm_test("Rhythm Test - Classic Motifs",
    "Phrases + Pockets: compare matching verse/chorus phases, connected middle triples and ordinary 4/4 doubles. In mixed meter, verify doubles are suppressed outside 4/4. Check Section Motifs and Meter Pockets logs.",
    style="hybrid",triples=(0,.08,.50,.70,.85),doubles=(0,0,.10,.18,.23),
    quads=(0,0,0,.22,.38),streams=(0,0,0,.12,.20),
    complexity=(0,.05,.20,.50,.70),variation=(0,0,0,.03,.08),
    motifs=("DDD","DDK","KKK","DDKK"))

_rhythm_test("Rhythm Test - Connected Bursts",
    "Groove-Aware Add Bursts: anchored midtempo triples, connected pockets, fewer orphan doubles, breathing room. Compare native changes and fallback activity against Classic Motifs.",
    style="groove_expanded",triples=(0,0,.55,.72,.86),doubles=(0,0,.08,.15,.22),
    quads=(0,0,0,.27,.42),streams=(0,0,0,.10,.22),
    complexity=(0,0,.20,.50,.70),variation=(0,0,0,.03,.08),
    motifs=("DDD","KKK","DDK","DDKK"))

_rhythm_test("Rhythm Test - Fast Punk Short Calls",
    "Multi-Measure Calls: moderate triple density requests two-bar calls with two-bar responses. Hard mostly single-color; Oni/Ura add controlled color contrast. Best for comparing breathing room and playable fast gallops.",
    style="groove_blocks",cadence="call_resp_8bar",triples=(0,0,.45,.55,.65),
    complexity=(0,0,.20,.55,.70),max_bpm=245,
    motifs=("DDD","KKK","DDK"))

_rhythm_test("Rhythm Test - Fast Punk Long Calls",
    "Multi-Measure Calls: high triple density requests four-bar calls and four-bar unchanged responses, including recognized logical double-pace grooves. Check committed calls, motif reuse and rejected bars. Doubles/quads/streams are intentionally off.",
    style="groove_blocks",cadence="call_resp_8bar",triples=(0,0,.75,.85,.95),
    complexity=(0,0,.20,.55,.75),max_bpm=245,
    motifs=("DDD","KKK","DDK"))

_rhythm_test("Rhythm Test - Compound Pulse 4-Bar",
    "Compound pocket test: generated triple pockets on selected second/fourth bars in eligible 3/4, 6/8, 9/8 and 12/8. Other bars retain source rhythm. Check Meter Pockets motif reuse and recovery bars; unsupported meters stay conservative.",
    style="pockets",triples=(0,0,.65,.78,.92),
    complexity=(0,0,.20,.50,.75),max_bpm=280,sync=.10,snare=.10,
    motifs=("DDD","KKK","DDK"))

_rhythm_test("Rhythm Test - Compound Pulse 8-Bar",
    "Multi-Measure Calls: compound triple pocket calls plus source recovery, and fast 4/4 triple chains where recognized. Useful for mixed-meter songs and repeated GP sections. Compare Meter Pockets and Groove logs.",
    style="groove_blocks",cadence="call_resp_8bar",triples=(0,0,.75,.85,.95),
    complexity=(0,0,.20,.55,.75),max_bpm=280,sync=.10,snare=.10,
    motifs=("DDD","KKK","DDK"))


# Profile normalization: new presets start with small notes and no hats/ride in reference presets.
for _name,_profile in BUILTIN_PROFILES.items():
    _profile["enable_big_notes"]=False
    if _name.startswith("Rhythm Test -") or _name in ("Drum Fidelity","Odd-Meter Fidelity"):
        _profile["hihat_mode"]="ignore"
        _profile["ride_cymbal_mode"]="ignore"
    ChartControlSettings.model_validate(_profile)

# Temporary, matched A/B profiles. All controls except recovery are identical
# between Vocal Control and Vocal Maximum.
def _recovery_test(name, desc, levels, *, mode="drums_vocals", lead="vocals",
                   quiet="downbeat", groove=False):
    from copy import deepcopy
    test="Rhythm Test - "+name
    _add(test,desc, modes=(mode,)*4, density=(.85,.9,1.,1.15),
         doubles=(0,0,.10,.20) if groove else (0,)*4,
         triples=(0,.05,.25,.50) if groove else (0,)*4,
         quads=(0,0,0,.15) if groove else (0,)*4,
         complexity=(0,0,.10,.20) if groove else (0,)*4,
         rolls=(0,)*4, variation=(0,)*4, policy="preferred",
         style="hybrid" if groove else "pockets", cadence="classic_4bar",
         blend="adaptive", lead=lead, hats="ignore", ride="ignore",
         sync=0,snare=0,kusu=0,quiet=quiet,vocal=.2)
    raw=BUILTIN_PROFILES[test]
    raw["breathing_room_by_course"]=dict(zip(("easy","normal","hard","oni","ura"),levels,strict=True))
    raw["target_highway_speed_by_course"]={"easy":115,"normal":140,"hard":175,"oni":210,"ura":210}
    raw["enable_big_notes"]=False
    ChartControlSettings.model_validate(raw)

_recovery_test("Vocal Recovery A - Off", "Control: vocals lead, no added bursts, no existing fill rolls, breathing room off.", (0,0,0,0,0))
_recovery_test("Vocal Recovery B - Maximum", "Identical A/B control with maximum recovery on every course.", (1,1,1,1,1))
_recovery_test("Vocal Recovery C - Playable", "Vocal-led recovery tuned for lower difficulties, restrained Oni/Ura.", (.9,.8,.55,.15,.05))
_recovery_test("Drum Phrase Recovery", "Drum-led comparison: phrase-end rests with simple burst generation.", (.8,.65,.5,.15,0),mode="drums",lead="drums",groove=True)
_recovery_test("Quiet Passage Rolls", "Guitar-led quiet sections; downbeat becomes a roll only when eligible.", (1,1,.8,.25,.1),mode="guitar",lead="instruments")

# 14D: matched breathing-room experiments and focused roll clearance stress.
def _pacing_profile(name, description, levels, *, mode="drums", roll=(0,0,0,0),
                    blend="simultaneous", lead="drums", quiet="empty", stress=False):
    test="Rhythm Test - "+name
    _add(test, description, modes=(mode,)*4, density=(.85,.95,1.05,1.15),
         doubles=(0,0,.10,.15), triples=(0,.05,.30,.50),
         quads=(0,0,0,.15), complexity=(0,0,.10,.25),
         rolls=roll, variation=(0,0,0,.05), policy="preferred",
         style="hybrid", cadence="classic_4bar", blend=blend, lead=lead,
         hats="ignore", ride="ignore", cymbals=.60, sync=.15, snare=.10,
         kusu=0., quiet=quiet, vocal=.40, guitar=.53)
    raw=BUILTIN_PROFILES[test]
    raw["breathing_room_by_course"]=dict(zip(("easy","normal","hard","oni","ura"),levels,strict=True))
    raw["target_highway_speed_by_course"]={"easy":115,"normal":140,"hard":175,"oni":210,"ura":210}
    raw["enable_big_notes"]=False
    if stress:raw["fold_blasts_to_rolls"]=True
    ChartControlSettings.model_validate(raw)

_pacing_profile("Drum Recovery A - Off","Control: drum-led with no recovery tails or generated fill rolls.", (0,0,0,0,0))
_pacing_profile("Drum Recovery B - Strong","Same as Drum Recovery A, with phrase-tail recovery enabled; roll density remains zero.", (.9,.85,.75,.3,.15))
_pacing_profile("Balanced Recovery A - Off","Control: simultaneous hybrid sources, drums lead, no new recovery.", (0,0,0,0,0),mode="hybrid")
_pacing_profile("Balanced Recovery B - Strong","Same as Balanced Recovery A with recovery at phrase endings. No generated fill rolls.", (.9,.85,.75,.3,.15),mode="hybrid")
_pacing_profile("Vocal Accents & Recovery","Drum-led vocal blend. Moderate roll eligibility, preferential vocal sustain accents, lower-course recovery.", (.9,.85,.75,.2,.1),mode="drums_vocals",roll=(.5,.5,.35,.10))
_pacing_profile("Roll Clearance Stress","High roll density and fold blasts, recovery off. Test clearance independently of breathing room.", (0,0,0,0,0),roll=(1.,1.,1.,1.),stress=True)
_pacing_profile("Quiet Roll Recovery","Guitar-led preferred source; quiet downbeats can become rolls with a rest afterward.", (.9,.85,.75,.25,.1),mode="guitar",lead="instruments",quiet="downbeat",roll=(.8,.7,.6,.15))

# 14E.2: extended-roll benchmarks. A/B uses matched source/density settings;
# roll eligibility remains tied to existing density and fold-blasts/recovery controls.
def _extended_test(name, description, levels, rolls, fold):
    test="Rhythm Test - "+name
    _add(test, description, modes=("drums",)*4, density=(.85,.95,1.05,1.15),
         doubles=(0,0,.10,.15), triples=(0,.05,.30,.50), quads=(0,0,0,.15),
         complexity=(0,0,.10,.25), rolls=rolls, variation=(0,0,0,.05),
         policy="preferred", style="hybrid", cadence="classic_4bar", blend="simultaneous",
         lead="drums", hats="ignore", ride="ignore", cymbals=.6, kusu=0, quiet="empty")
    raw=BUILTIN_PROFILES[test]
    raw["breathing_room_by_course"]=dict(zip(("easy","normal","hard","oni","ura"),levels,strict=True))
    raw["target_highway_speed_by_course"]={"easy":115,"normal":140,"hard":175,"oni":210,"ura":210}
    raw["fold_blasts_to_rolls"]=False
    raw["enable_big_notes"]=False
    ChartControlSettings.model_validate(raw)

_extended_test("Extended Rolls - Control","Control: all generated fill-roll density disabled.",(0,0,0,0,0),(0,0,0,0),False)
_extended_test("Extended Rolls - Lower Difficulties","Dense percussion and isolated intro sustains; maximum lower-course roll density.",(0,0,0,0,0),(1,1,.75,0),True)
_extended_test("Technical Fill Simplification","Extended source-backed rolls on lower courses plus phrase-tail rests.",(.9,.85,.75,.15,0),(1,1,.8,0),True)
_extended_test("Fast Punk Recovery","Lower-course dense-fill roll conversion with phrase-end breathing room.",(.9,.85,.75,.25,0),(.85,.8,.65,0),True)

# 14E3 matched test profiles: fold blasts is retired; only roll density differs.
_extended_test("Protected Groove A - Off","Drum-led recovery control; no automatic fill rolls.",(.9,.85,.75,0,0),(0,0,0,0),False)
_extended_test("Protected Groove B - Fills","Same arrangement, source-qualified fill and sustained-percussion rolls only.",(.9,.85,.75,0,0),(1,1,.8,0),False)

# 14E4: matched cadence tests. All settings identical except cadence or rolls.
def _cadence_test(label,mode,rolls):
    _extended_test(label,"Lower-course phrase recovery; "+mode+" cadence. Roll density is independent.",(.9,.85,.75,0,0),rolls,False)
    raw=BUILTIN_PROFILES["Rhythm Test - "+label]
    raw["recovery_cadence_by_course"]=dict(zip(("easy","normal","hard","oni","ura"),(mode,mode,mode,"adaptive","adaptive"),strict=True))
    ChartControlSettings.model_validate(raw)
_cadence_test("Recovery Cadence A - 4 Bars","4",(0,0,0,0))
_cadence_test("Recovery Cadence B - 8 Bars","8",(0,0,0,0))
_cadence_test("Recovery Cadence C - 16 Bars","16",(0,0,0,0))
_cadence_test("Recovery Cadence D - 16 Bars + Fills","16",(1,1,.8,0))

def _quiet_test(label,rolls):
    name="Rhythm Test - "+label
    _add(name,"Hybrid guitar/vocal-led quiet sections with source-backed recovery; normal groove retained.",modes=("hybrid",)*4,density=(.80,.95,1.05,1.15),
         doubles=(0,0,.10,.15),triples=(0,.05,.25,.45),quads=(0,0,0,.1),complexity=(0,0,.10,.25),
         rolls=rolls,variation=(0,0,0,.05),policy="preferred",style="hybrid",cadence="classic_4bar",
         blend="adaptive",lead="instruments",hats="ignore",ride="accents_and_solo",cymbals=.65,kusu=0,quiet="downbeat")
    raw=BUILTIN_PROFILES[name]
    raw["breathing_room_by_course"]={"easy":.9,"normal":.85,"hard":.7,"oni":0,"ura":0}
    raw["recovery_cadence_by_course"]={c:"adaptive" for c in ("easy","normal","hard","oni","ura")}
    raw["target_highway_speed_by_course"]={"easy":115,"normal":140,"hard":175,"oni":210,"ura":210}
    ChartControlSettings.model_validate(raw)
_quiet_test("Quiet Sustain A - Off",(0,0,0,0))
_quiet_test("Quiet Sustain B - Rolls",(1,.85,.70,0))

# 14G: production starters consolidate the focused experiments while
# preserving their A/B controls. These are editable presets, not hard rules.
def _production(name,description,breath,speed=(115,140,175,210,220),recovery=("adaptive",)*5,ura_stream=0,ura_scale=None,**kwargs):
    _add(name,description,**kwargs)
    raw=BUILTIN_PROFILES[name]
    courses=("easy","normal","hard","oni","ura")
    raw["breathing_room_by_course"]=dict(zip(courses,breath,strict=True))
    raw["recovery_cadence_by_course"]=dict(zip(courses,recovery,strict=True))
    raw["target_highway_speed_by_course"]=dict(zip(courses,speed,strict=True))
    raw["groove_stream_density_by_course"]["ura"]=ura_stream
    if ura_scale is not None:raw["difficulty_overrides"]["ura"]["density_scale"]=ura_scale
    raw["enable_big_notes"]=False
    raw["fold_blasts_to_rolls"]=False
    ChartControlSettings.model_validate(raw)
_production("Arcade Rock - Balanced Recovery","Everyday rock: drum-led hybrid accents, measured lower-course pauses, source-qualified rolls, modest Oni recovery.",
    (.75,.65,.45,.10,0),modes=("hybrid",)*4,density=(.8,.95,1.05,1.25),policy="preferred",
    style="hybrid",cadence="classic_4bar",blend="adaptive",lead="drums",hats="ignore",ride="accents_and_solo",
    rolls=(.65,.50,.25,.05),doubles=(0,.05,.12,.20),triples=(0,.10,.40,.65),quads=(0,0,0,.25),
    complexity=(0,.05,.10,.35),variation=(0,0,0,.05),quiet="downbeat",kusu=0,ura_stream=.30,ura_scale=1.5)
_production("Fast Punk - Groove Calls","Fast repeated gallops alternate with eligible multi-measure burst calls. Source groove remains the anchor; low color variation and sparse doubles.",
    (.80,.70,.55,.10,0),modes=("drums",)*4,density=(.8,.95,1.05,1.30),policy="preferred",
    style="groove_blocks",cadence="call_resp_8bar",blend="adaptive",lead="drums",hats="ignore",ride="ignore",
    rolls=(.65,.5,.30,0),doubles=(0,0,.05,.10),triples=(0,.10,.55,.75),quads=(0,0,0,.15),
    complexity=(0,0,.05,.20),variation=(0,0,0,.05),max_bpm=300,max_hits=10,sync=.25,snare=.20,
    quiet="empty",kusu=0,ura_stream=.35,ura_scale=1.5)
_production("Technical Drums - Fill Recovery","Dense percussion simplified on lower courses; genuine hand fills become rolls. Oni and Ura favor increasingly challenging source-led hits and streams.",
    (.85,.80,.55,.10,0),modes=("drums",)*4,density=(.8,.95,1.05,1.45),policy="preferred",
    style="hybrid",cadence="classic_4bar",blend="simultaneous",lead="drums",hats="ignore",ride="accents_and_solo",
    rolls=(.90,.80,.65,0),doubles=(0,.05,.15,.25),triples=(0,.10,.40,.65),quads=(0,0,0,.35),
    complexity=(0,.05,.10,.40),variation=(0,0,0,.10),max_bpm=300,max_hits=10,
    quiet="empty",kusu=0,ura_stream=.60,ura_scale=1.7)
_production("Melodic Rock - Quiet Sustains","Hybrid instrumental and vocal accents with genuine sustained-note rolls and pauses in quiet passages. Avoids a vocals-only arrangement.",
    (.85,.80,.60,.10,0),modes=("hybrid",)*4,density=(.80,.90,1.05,1.25),policy="preferred",
    style="hybrid",cadence="classic_4bar",blend="adaptive",lead="instruments",hats="ignore",ride="accents_and_solo",
    rolls=(.80,.65,.40,0),doubles=(0,.05,.10,.15),triples=(0,.05,.30,.55),quads=(0,0,0,.20),
    complexity=(0,0,.10,.30),variation=(0,0,0,.05),quiet="downbeat",kusu=0,ura_stream=.20,ura_scale=1.45)
_production("Endurance - Source Led","Faster technical courses with stronger Oni/Ura stream targets. Lower difficulties retain distinct pacing and small recovery rests.",
    (.80,.65,.45,.05,0),modes=("drums",)*4,density=(.85,1.,1.15,1.55),policy="preferred",
    style="groove_expanded",cadence="escalate_4bar",blend="simultaneous",lead="drums",hats="ignore",ride="accents_and_solo",
    rolls=(.70,.55,.25,0),doubles=(0,.05,.15,.30),triples=(0,.10,.45,.85),quads=(0,0,.05,.55),
    complexity=(0,.05,.10,.45),variation=(0,0,.05,.10),max_bpm=300,max_hits=10,
    quiet="empty",kusu=0,ura_stream=.75,ura_scale=1.85)

# No automatic blast folding or big notes in any built-in profile. Legacy
# saved user data remains readable; saved user profiles are not rewritten.
for _name,_raw in BUILTIN_PROFILES.items():
    _raw["fold_blasts_to_rolls"]=False
    _raw["enable_big_notes"]=False
    ChartControlSettings.model_validate(_raw)
if "Rhythm Test - Roll Clearance Stress" in PROFILE_INFO:
    PROFILE_INFO["Rhythm Test - Roll Clearance Stress"]["description"]="High qualified-roll density, recovery off. Tests clearance without automatic blast folding."


# Sprint 14H: controlled density comparisons. Existing production/test values
# are not edited. Profiles intentionally use preferred, not strict, sources.
def _density_trial(label, desc, *, style="dense_meter", triples=0., quads=0., streams=0., recovery=0.):
    name="Rhythm Test - "+label
    _add(name,desc,modes=("drums",)*4,density=(.85,1.,1.8,2.1),
         policy="preferred",style=style,cadence="classic_4bar",blend="simultaneous",
         lead="drums",hats="ignore",ride="ignore",doubles=(0,0,0,0),
         triples=(0,0,triples,triples),quads=(0,0,quads,quads),
         complexity=(0,0,.85,1.),rolls=(0,0,0,0),variation=(0,0,0,0),
         max_hits=10,max_bpm=300,quiet="empty",kusu=0)
    raw=BUILTIN_PROFILES[name]
    raw["groove_stream_density_by_course"].update(hard=streams,oni=streams,ura=streams)
    raw["difficulty_overrides"]["ura"]["density_scale"]=2.5
    # Same course limits in A/B tests, comfortably distinct between courses.
    raw["hori_overrides"]={"min_gap_ms_hard":65,"min_gap_ms_oni":45,"min_gap_ms_ura":35}
    raw["breathing_room_by_course"]={"easy":0,"normal":0,"hard":recovery,"oni":recovery*.5,"ura":recovery*.25}
    raw["include_ura"]=True
    raw["recovery_cadence_by_course"]={c:"4" for c in ("easy","normal","hard","oni","ura")}
    ChartControlSettings.model_validate(raw)
_density_trial("Density A - Control","High density allowance, no added pattern families. Compare to B on the same grid.")
_density_trial("Density B - Native Streams","Phrase-aware native streams: develop anchored bursts, keep plain response bars, reserve long chains for real fills. A/B comparison across meters.",streams=1.)
_density_trial("Density C - Native Triples","Native additive triples in recurring phrase pockets. No continuous-stream preference; plain response bars retained.",triples=1.)
_density_trial("Density D - Compound Overlay","Compound development inside actual fills, native compound/triple meters or explicit section overrides. Keeps original meter, tempo and source hits.",streams=1.,style="compound_overlay")
_density_trial("Density E - Streams With Recovery","Phrase-aware native streams plus deliberate phrase-end recovery; same density and gap settings as B.",streams=1.,recovery=.85)

# Sprint 14H2 compatible catalog reconciliation
_h2_retired=['Accented Drum Groove', 'Classic Arcade Patterns', 'Dense Streams & Endurance', 'Eight-Bar Call & Response', 'Four-Bar Escalation', 'Melodic & Vocal Phrasing', 'Rhythm Test - Drum Phrase Recovery', 'Rhythm Test - Drum Recovery A - Off', 'Rhythm Test - Drum Recovery B - Strong', 'Rhythm Test - Extended Rolls - Control', 'Rhythm Test - Fast Punk Recovery', 'Rhythm Test - Quiet Passage Rolls', 'Rhythm Test - Quiet Roll Recovery', 'Rhythm Test - Technical Fill Simplification', 'Rhythm Test - Vocal Recovery A - Off', 'Rhythm Test - Vocal Recovery B - Maximum', 'Rhythm Test - Vocal Recovery C - Playable', 'Riff & Double-Bass Drive', 'Syncopation & Gallops', 'Technical Pattern Mix']
_h2_missing={'Odd Meter - Metric Development': {'big_note_threshold': 0.9, 'quiet_guitar_rms_threshold': 0.25, 'quiet_guitar_behavior': 'empty', 'fill_roll_density_by_course': {'easy': 0.6, 'normal': 0.5, 'hard': 0.3, 'oni': 0, 'ura': 0}, 'groove_double_density_by_course': {'easy': 0, 'normal': 0, 'hard': 0, 'oni': 0, 'ura': 0}, 'groove_triple_density_by_course': {'easy': 0, 'normal': 0, 'hard': 0.4, 'oni': 0.65, 'ura': 0.75}, 'groove_quad_density_by_course': {'easy': 0, 'normal': 0, 'hard': 0.1, 'oni': 0.25, 'ura': 0.35}, 'groove_triple_complexity_by_course': {'easy': 0, 'normal': 0, 'hard': 0.35, 'oni': 0.6, 'ura': 0.7}, 'groove_stream_density_by_course': {'easy': 0, 'normal': 0, 'hard': 0, 'oni': 0, 'ura': 0.55}, 'groove_triple_style': 'dense_meter', 'groove_phrase_cadence': 'classic_4bar', 'groove_triple_max_hits': 6, 'groove_triple_max_bpm': 225, 'groove_triple_ramp': 0.55, 'section_phrase_variety': 0.0, 'snare_upbeat_triple_chance': 0.15, 'groove_syncopation_variety': 0.2, 'groove_don_kat_balance': 0.35, 'kusudama_density': 0, 'enable_big_notes': False, 'fold_blasts_to_rolls': False, 'hihat_mode': 'ignore', 'ride_cymbal_mode': 'ignore', 'cymbal_sensitivity': 0.8, 'vocal_min_strength': 0.36, 'guitar_min_strength': 0.53, 'default_blend_style': 'simultaneous', 'default_phrasing_lead': 'drums', 'selective_phrase_parts': False, 'difficulty_overrides': {'easy': {'follow_mode': 'drums', 'source_policy': 'preferred', 'density_scale': 0.85, 'phrase_variation': 0}, 'normal': {'follow_mode': 'drums', 'source_policy': 'preferred', 'density_scale': 1.0, 'phrase_variation': 0}, 'hard': {'follow_mode': 'drums', 'source_policy': 'preferred', 'density_scale': 1.2, 'phrase_variation': 0}, 'oni': {'follow_mode': 'drums', 'source_policy': 'preferred', 'density_scale': 1.5, 'phrase_variation': 0.05}, 'ura': {'follow_mode': 'drums', 'source_policy': 'preferred', 'density_scale': 1.75, 'phrase_variation': 0.15}}, 'tom_mode': 'legacy', 'tom_ka_bias': 0.5, 'tom_alternate': False, 'breathing_room_by_course': {'easy': 0.8, 'normal': 0.7, 'hard': 0.5, 'oni': 0.1, 'ura': 0}, 'recovery_cadence_by_course': {'easy': 'adaptive', 'normal': 'adaptive', 'hard': 'adaptive', 'oni': 'adaptive', 'ura': 'adaptive'}, 'target_highway_speed_by_course': {'easy': 115, 'normal': 140, 'hard': 175, 'oni': 210, 'ura': 220}}, 'Compound Fills - Source Accents': {'big_note_threshold': 0.9, 'quiet_guitar_rms_threshold': 0.25, 'quiet_guitar_behavior': 'empty', 'fill_roll_density_by_course': {'easy': 0.6, 'normal': 0.45, 'hard': 0.25, 'oni': 0, 'ura': 0}, 'groove_double_density_by_course': {'easy': 0, 'normal': 0, 'hard': 0, 'oni': 0, 'ura': 0}, 'groove_triple_density_by_course': {'easy': 0, 'normal': 0, 'hard': 0.35, 'oni': 0.6, 'ura': 0.7}, 'groove_quad_density_by_course': {'easy': 0, 'normal': 0, 'hard': 0.1, 'oni': 0.2, 'ura': 0.3}, 'groove_triple_complexity_by_course': {'easy': 0, 'normal': 0, 'hard': 0.35, 'oni': 0.6, 'ura': 0.7}, 'groove_stream_density_by_course': {'easy': 0, 'normal': 0, 'hard': 0, 'oni': 0, 'ura': 0.45}, 'groove_triple_style': 'compound_overlay', 'groove_phrase_cadence': 'classic_4bar', 'groove_triple_max_hits': 6, 'groove_triple_max_bpm': 225, 'groove_triple_ramp': 0.55, 'section_phrase_variety': 0.0, 'snare_upbeat_triple_chance': 0.15, 'groove_syncopation_variety': 0.2, 'groove_don_kat_balance': 0.35, 'kusudama_density': 0, 'enable_big_notes': False, 'fold_blasts_to_rolls': False, 'hihat_mode': 'ignore', 'ride_cymbal_mode': 'ignore', 'cymbal_sensitivity': 0.8, 'vocal_min_strength': 0.36, 'guitar_min_strength': 0.53, 'default_blend_style': 'simultaneous', 'default_phrasing_lead': 'drums', 'selective_phrase_parts': False, 'difficulty_overrides': {'easy': {'follow_mode': 'drums', 'source_policy': 'preferred', 'density_scale': 0.85, 'phrase_variation': 0}, 'normal': {'follow_mode': 'drums', 'source_policy': 'preferred', 'density_scale': 1.0, 'phrase_variation': 0}, 'hard': {'follow_mode': 'drums', 'source_policy': 'preferred', 'density_scale': 1.2, 'phrase_variation': 0}, 'oni': {'follow_mode': 'drums', 'source_policy': 'preferred', 'density_scale': 1.45, 'phrase_variation': 0.05}, 'ura': {'follow_mode': 'drums', 'source_policy': 'preferred', 'density_scale': 1.65, 'phrase_variation': 0.15}}, 'tom_mode': 'legacy', 'tom_ka_bias': 0.5, 'tom_alternate': False, 'breathing_room_by_course': {'easy': 0.75, 'normal': 0.65, 'hard': 0.45, 'oni': 0.1, 'ura': 0}, 'recovery_cadence_by_course': {'easy': 'adaptive', 'normal': 'adaptive', 'hard': 'adaptive', 'oni': 'adaptive', 'ura': 'adaptive'}, 'target_highway_speed_by_course': {'easy': 115, 'normal': 140, 'hard': 175, 'oni': 210, 'ura': 220}}}
_h2_missing_info={'Odd Meter - Metric Development': {'description': 'Native 3/4, 6/8 and changing meters. Modest anchored triples and local fill development; preserves timing and avoids blanket double-time.', 'motifs': []}, 'Compound Fills - Source Accents': {'description': 'Localized compound-feel fills on a straight chart, without changing the measure or tempo; ordinary grooves remain intact.', 'motifs': []}}
_h2_descriptions={'Rhythm Test - Density A - Control': 'High density allowance, no added pattern families. Compare to B on the same grid.', 'Rhythm Test - Density B - Native Streams': 'Source-metric streams: one bounded pocket per ordinary bar, source-backed fills, speed ceiling and plain response bars.', 'Rhythm Test - Density C - Native Triples': 'Source-metric triples at accent/phrase pockets, with straight/compound evidence and speed ceilings.', 'Rhythm Test - Density D - Compound Overlay': 'Compound development only in actual fills, native compound meters or explicit sections; generated speed capped.', 'Rhythm Test - Density E - Streams With Recovery': 'Source-metric streams plus deliberate phrase-end recovery; matched to B.'}
_h2_known=['Drum Fidelity', 'Odd-Meter Fidelity', 'Arcade Rock - Balanced Recovery', 'Fast Punk - Groove Calls', 'Technical Drums - Fill Recovery', 'Melodic Rock - Quiet Sustains', 'Endurance - Source Led', 'Odd Meter - Metric Development', 'Compound Fills - Source Accents', 'Rhythm Test - Balanced Recovery A - Off', 'Rhythm Test - Balanced Recovery B - Strong', 'Rhythm Test - Vocal Accents & Recovery', 'Rhythm Test - Roll Clearance Stress', 'Rhythm Test - Extended Rolls - Lower Difficulties', 'Rhythm Test - Protected Groove A - Off', 'Rhythm Test - Protected Groove B - Fills', 'Rhythm Test - Recovery Cadence A - 4 Bars', 'Rhythm Test - Recovery Cadence B - 8 Bars', 'Rhythm Test - Recovery Cadence C - 16 Bars', 'Rhythm Test - Recovery Cadence D - 16 Bars + Fills', 'Rhythm Test - Quiet Sustain A - Off', 'Rhythm Test - Quiet Sustain B - Rolls', 'Rhythm Test - Density A - Control', 'Rhythm Test - Density B - Native Streams', 'Rhythm Test - Density C - Native Triples', 'Rhythm Test - Density D - Compound Overlay', 'Rhythm Test - Density E - Streams With Recovery']
for _h2_name in _h2_retired:
    BUILTIN_PROFILES.pop(_h2_name,None)
    PROFILE_INFO.pop(_h2_name,None)
for _h2_name,_h2_raw in _h2_missing.items():
    BUILTIN_PROFILES.setdefault(_h2_name,_h2_raw)
    PROFILE_INFO.setdefault(_h2_name,_h2_missing_info[_h2_name])
for _h2_name,_h2_text in _h2_descriptions.items():
    if _h2_name in BUILTIN_PROFILES:
        PROFILE_INFO.setdefault(_h2_name,{})["description"]=_h2_text
for _h2_name in _h2_known:
    if _h2_name not in BUILTIN_PROFILES:
        continue
    _h2_raw=BUILTIN_PROFILES[_h2_name]
    _h2_raw["enable_big_notes"]=False
    _h2_raw["fold_blasts_to_rolls"]=False
    if _h2_name.startswith("Rhythm Test -") or _h2_name in ("Drum Fidelity","Odd-Meter Fidelity"):
        _h2_raw["hihat_mode"]="ignore"
        _h2_raw["ride_cymbal_mode"]="ignore"
    _h2_raw.setdefault("target_highway_speed_by_course",
        dict(zip(("easy","normal","hard","oni","ura"),(115,140,175,210,220),strict=True)))
    ChartControlSettings.model_validate(_h2_raw)
_h2_order=sorted(BUILTIN_PROFILES,key=lambda n:n.startswith("Rhythm Test -"))
_h2_profiles={n:BUILTIN_PROFILES[n] for n in _h2_order}
_h2_info={n:PROFILE_INFO.get(n,{}) for n in _h2_order}
BUILTIN_PROFILES.clear();BUILTIN_PROFILES.update(_h2_profiles)
PROFILE_INFO.clear();PROFILE_INFO.update(_h2_info)


# 14H3: accurate descriptions for section-only synthetic overlays.
for _h3_name in ("Compound Fills - Source Accents","Rhythm Test - Density D - Compound Overlay"):
    if _h3_name in PROFILE_INFO:
        PROFILE_INFO[_h3_name]["description"]="Native 3/4 and compound meters can develop automatically. In straight or non-compound odd meters, choose Compound Overlay explicitly in Section Builder; source-authored hits remain intact."

# Sprint 14I: consolidate only the built-in catalog; saved personal profiles are separate.
from copy import deepcopy as _h4_copy
_h4_old = _h4_copy(BUILTIN_PROFILES)
_h4_info = _h4_copy(PROFILE_INFO)
def _h4_clone(old,new,description):
    if old not in _h4_old:
        raise ValueError("Sprint 14I expected built-in profile: "+old)
    BUILTIN_PROFILES[new]=_h4_copy(_h4_old[old])
    PROFILE_INFO[new]=dict(_h4_info.get(old,{}),description=description)
    return BUILTIN_PROFILES[new]
_h4_streams=_h4_clone("Rhythm Test - Density B - Native Streams","Metric Streams",
    "Promoted from passing Density B. Source-metric streams with short, bounded pockets and unchanged response bars.")
_h4_triples=_h4_clone("Rhythm Test - Density C - Native Triples","Metric Triples",
    "Promoted from passing Density C. Anchored triples with a generated speed ceiling and deliberate rests.")
_h4_punk=_h4_clone("Fast Punk - Groove Calls","Fast Punk - Phrase Calls",
    "Alternating short color-coherent burst phrases and original groove responses; verified local source evidence also works on corrected grids.")
_h4_punk.update(groove_triple_max_bpm=220,groove_triple_max_hits=10,
    groove_triple_density_by_course=dict(easy=0,normal=0,hard=.55,oni=.75,ura=.90),
    groove_triple_complexity_by_course=dict(easy=0,normal=0,hard=.15,oni=.45,ura=.75),
    groove_phrase_cadence="call_resp_8bar")
_h4_punk["difficulty_overrides"]["hard"]["density_scale"]=1.20
_h4_punk["difficulty_overrides"]["oni"]["density_scale"]=1.55
_h4_punk["difficulty_overrides"]["ura"]["density_scale"]=1.75
_h4_odd=_h4_clone("Odd Meter - Metric Development","Odd Meter - Native Pulses",
    "Anchored native meter development, including 3/4 on 6-, 9- or 12-cell grids. No forced 4/4 compound overlay or timing changes.")
_h4_odd.update(groove_triple_style="dense_meter",groove_triple_max_hits=8,groove_triple_max_bpm=235,
    groove_triple_density_by_course=dict(easy=0,normal=0,hard=1.,oni=1.,ura=1.),
    groove_quad_density_by_course=dict(easy=0,normal=0,hard=0,oni=.25,ura=.4),
    groove_stream_density_by_course=dict(easy=0,normal=0,hard=0,oni=.35,ura=.6),
    groove_triple_complexity_by_course=dict(easy=0,normal=0,hard=.65,oni=.8,ura=.9))
for _h4_course,_h4_scale in (("hard",1.5),("oni",1.8),("ura",2.1)):
    _h4_odd["difficulty_overrides"][_h4_course]["density_scale"]=_h4_scale
# Two new controlled stress variants, not large collections of obsolete A/B presets.
BUILTIN_PROFILES["Rhythm Test - Punk Calls Stress"]=_h4_copy(_h4_punk)
PROFILE_INFO["Rhythm Test - Punk Calls Stress"]={"description":"Four-bar calls and four-bar source responses; higher color development on Oni/Ura.","motifs":[]}
_h4_stress=BUILTIN_PROFILES["Rhythm Test - Punk Calls Stress"]
_h4_stress["groove_triple_density_by_course"].update(hard=.90,oni=1.,ura=1.)
_h4_stress["groove_triple_complexity_by_course"].update(oni=.85,ura=1.)
_h4_stress["breathing_room_by_course"].update(hard=0,oni=0,ura=0)
BUILTIN_PROFILES["Rhythm Test - Native Meter Stress"]=_h4_copy(_h4_odd)
PROFILE_INFO["Rhythm Test - Native Meter Stress"]={"description":"Maximize native-metric opportunities with recovery off, no synthetic compound overlay; compare against Native Pulses.","motifs":[]}
_h4_stress=BUILTIN_PROFILES["Rhythm Test - Native Meter Stress"]
_h4_stress["groove_stream_density_by_course"].update(hard=.55,oni=.85,ura=1.)
_h4_stress["groove_quad_density_by_course"].update(hard=.25,oni=.5,ura=.65)
_h4_stress["breathing_room_by_course"].update(hard=0,oni=0,ura=0)
_h4_keep_tests={"Rhythm Test - Punk Calls Stress","Rhythm Test - Native Meter Stress"}
_h4_retired={"Fast Punk - Groove Calls","Odd Meter - Metric Development","Compound Fills - Source Accents","Odd-Meter Fidelity"}
for _h4_name in list(BUILTIN_PROFILES):
    if _h4_name in _h4_retired or (_h4_name.startswith("Rhythm Test -") and _h4_name not in _h4_keep_tests):
        BUILTIN_PROFILES.pop(_h4_name,None);PROFILE_INFO.pop(_h4_name,None)
for _h4_name,_h4_raw in BUILTIN_PROFILES.items():
    _h4_raw["enable_big_notes"]=False
    _h4_raw["fold_blasts_to_rolls"]=False
    ChartControlSettings.model_validate(_h4_raw)
_h4_order=sorted(BUILTIN_PROFILES,key=lambda n:n.startswith("Rhythm Test -"))
_h4_ordered={n:BUILTIN_PROFILES[n] for n in _h4_order}
_h4_ordered_info={n:PROFILE_INFO.get(n,{}) for n in _h4_order}
BUILTIN_PROFILES.clear();BUILTIN_PROFILES.update(_h4_ordered)
PROFILE_INFO.clear();PROFILE_INFO.update(_h4_ordered_info)

# Sprint 14J: keep production catalog, replace obsolete stress tests with matched pulse experiments.
from copy import deepcopy as _j_copy
_j_punk=BUILTIN_PROFILES["Fast Punk - Phrase Calls"]
_j_punk.update(rhythm_pulse_multiplier=1.,rhythm_speed_mode="mixed",burst_speed_ceiling=220.,
               groove_triple_max_bpm=220)
_j_punk["groove_double_density_by_course"].update(hard=.15,oni=.45,ura=.55)
_j_punk["groove_quad_density_by_course"].update(hard=.2,oni=.65,ura=.8)
_j_punk["groove_stream_density_by_course"].update(hard=.1,oni=.45,ura=.65)
_j_punk["groove_triple_complexity_by_course"].update(hard=.25,oni=.55,ura=.8)
PROFILE_INFO["Fast Punk - Phrase Calls"]["description"]="Repeated fast punk and slower gallops: pulse-aware regular and double-speed pockets, source fills and response bars preserved. Physical ceiling 220."
_j_odd=BUILTIN_PROFILES["Odd Meter - Native Pulses"]
_j_odd.update(rhythm_pulse_multiplier=1.,rhythm_speed_mode="auto",burst_speed_ceiling=None)
# Native production keeps the established 9/12-cell behavior; the matched test
# uses explicit pulse/family selection instead.
for _j_name in ("Rhythm Test - Punk Calls Stress","Rhythm Test - Native Meter Stress"):
    BUILTIN_PROFILES.pop(_j_name,None);PROFILE_INFO.pop(_j_name,None)
def _j_test(label,source,pulse,mode,cap,description):
    name="Rhythm Test - "+label
    raw=_j_copy(BUILTIN_PROFILES[source])
    raw.update(rhythm_pulse_multiplier=pulse,rhythm_speed_mode=mode,burst_speed_ceiling=cap)
    raw["breathing_room_by_course"].update(hard=0,oni=0,ura=0)
    raw["enable_big_notes"]=False
    raw["fold_blasts_to_rolls"]=False
    # Explicit match for every trial; source policies and section choices retained.
    raw["include_ura"]=True
    ChartControlSettings.model_validate(raw)
    BUILTIN_PROFILES[name]=raw
    PROFILE_INFO[name]={"description":description,"motifs":[]}
_j_test("Pulse A - Regular","Fast Punk - Phrase Calls",1.,"regular",225.,
        "Punk baseline; ordinary pulse only. No half-speed fallback.")
_j_test("Pulse B - Mixed","Fast Punk - Phrase Calls",1.,"mixed",225.,
        "Regular and double-speed pockets. 225 ceiling allows modest local tempo drift around 110 BPM.")
_j_test("Pulse C - Half Pulse","Fast Punk - Phrase Calls",.5,"mixed",220.,
        "Halve the arrangement pulse without retiming the chart. Regular and double-speed pockets around the felt pulse.")
_j_test("Pulse D - Odd Meter Half","Odd Meter - Native Pulses",.5,"mixed",220.,
        "Native 3/4 or compound-meter development with half pulse and real-time cap. No meter conversion.")
for _j_name,_j_raw in BUILTIN_PROFILES.items():
    ChartControlSettings.model_validate(_j_raw)

# BEGIN SPRINT 15D TEMPORARY MIDI TEST PROFILES — remove this block after testing.
from copy import deepcopy as _midi_test_copy
def _midi_test(label,description,weights=None,*,focus=False,required=(),min_families=1,creative=False,recovery=False):
    name="MIDI Test - "+label
    # Same density, no big notes or unrelated pattern generation for the A/B
    # tests; the development/recovery trials deliberately change those knobs.
    raw=_midi_test_copy(BUILTIN_PROFILES["Metric Streams" if creative else "Drum Fidelity"])
    courses=("easy","normal","hard","oni","ura")
    raw.update(enable_big_notes=False,fold_blasts_to_rolls=False,hihat_mode="ignore",
               ride_cymbal_mode="ignore",vocal_min_strength=.1,guitar_min_strength=.1,
               breathing_room_by_course=dict.fromkeys(courses,0.),
               fill_roll_density_by_course=dict.fromkeys(courses,0.),
               recovery_cadence_by_course=dict.fromkeys(courses,"adaptive"),
               kusudama_density=0., quiet_guitar_behavior="empty")
    if not creative:
        for field in ("groove_double_density_by_course","groove_triple_density_by_course",
                      "groove_quad_density_by_course","groove_stream_density_by_course",
                      "groove_triple_complexity_by_course"):
            raw[field]=dict.fromkeys(courses,0.)
        raw.update(snare_upbeat_triple_chance=0.,groove_syncopation_variety=0.,
                   section_phrase_variety=0.)
        for rule in raw["difficulty_overrides"].values():rule["phrase_variation"]=0.
    if recovery:
        raw["breathing_room_by_course"]=dict(zip(courses,(.85,.8,.65,.15,0.)))
        raw["fill_roll_density_by_course"]=dict(zip(courses,(.85,.7,.45,.15,0.)))
    # Metadata, not song-specific ChartControlSettings: resolved on each load.
    recipe=None if weights is None else {
        "role_weights":{r:int(weights.get(r,0)) for r in ("drums","guitar","bass","keys","vocals","percussion","other")},
        "blend_mode":"phrase_focus" if focus else "simultaneous",
        "required_roles":list(required),"min_families":min_families}
    ChartControlSettings.model_validate(raw)
    BUILTIN_PROFILES[name]=raw
    PROFILE_INFO[name]={"description":description,"motifs":[],"midi_routing_recipe":recipe}

_midi_test("A - Legacy Drums","Matched pre-routing drum baseline; no added patterns.")
_midi_test("B - MIDI Drums","Same arrangement settings, selected MIDI drum family only.",{"drums":100},required=("drums",))
_midi_test("C - Guitar Fidelity","All detected guitar tracks combined, no other sources or generated bursts.",{"guitar":100},required=("guitar",))
_midi_test("D - Bass Fidelity","All detected bass tracks combined, no other sources or generated bursts.",{"bass":100},required=("bass",))
_midi_test("E - Keys Fidelity","All keyboard and synth tracks combined, no other sources or generated bursts.",{"keys":100},required=("keys",))
_midi_test("F - Vocal Fidelity","Diagnostic only: vocal attacks and durations with all other instruments excluded.",{"vocals":100},required=("vocals",))
_midi_test("G - Guitar Lead + Drums","Guitar dominant with drum accents and a little bass; phrase focus.",{"guitar":100,"drums":45,"bass":15},focus=True,required=("guitar","drums"))
_midi_test("H - Bass Lead + Drums","Bass dominant with drum accents; phrase focus.",{"bass":100,"drums":55,"guitar":10},focus=True,required=("bass","drums"))
_midi_test("I - Keys Lead + Drums","Keys dominant with drum accents and a little bass; phrase focus.",{"keys":100,"drums":45,"bass":15},focus=True,required=("keys","drums"))
_midi_test("J - Vocal Accents","Drum-led vocal punctuation with lower-course phrase recovery and roll eligibility.",{"drums":100,"vocals":40,"bass":20},required=("drums","vocals"),recovery=True)
_midi_test_blend={"drums":100,"bass":65,"guitar":65,"keys":65,"vocals":40,"percussion":20}
_midi_test("K - Simultaneous Blend","Matched blend A: all available selected families compete at the same time.",_midi_test_blend,min_families=2)
_midi_test("L - Phrase Focus Blend","Matched blend B: exactly the same weights as K, with four-bar phrase focus.",_midi_test_blend,focus=True,min_families=2)
_midi_test("M - Guitar Development","Guitar-only source, with Metric Streams arrangement settings to expose development limits.",{"guitar":100},required=("guitar",),creative=True)
_midi_test("N - Bass Development","Bass-only source, with Metric Streams arrangement settings to expose development limits.",{"bass":100},required=("bass",),creative=True)
# END SPRINT 15D TEMPORARY MIDI TEST PROFILES

# BEGIN SPRINT 15E DEVELOPMENT TRIALS — kept with the temporary MIDI test catalog.
def _midi_dev_profile(name,source,amount,*,sustain=0,description):
    raw=_midi_test_copy(BUILTIN_PROFILES[source])
    info=_midi_test_copy(PROFILE_INFO[source])
    recipe=info["midi_routing_recipe"]
    recipe["instrument_development"]=amount
    recipe["sustain_rolls"]=sustain
    if amount:
        # Matching controls for all pitched sources. No automatic compound
        # subdivision; the new pass consumes these shape preferences.
        raw.update(groove_triple_style="pockets",rhythm_pulse_multiplier=1.,
                   rhythm_speed_mode="mixed",burst_speed_ceiling=220.,groove_triple_max_hits=7)
        raw["groove_double_density_by_course"]=dict(easy=0,normal=0,hard=.25,oni=.45,ura=.5)
        raw["groove_triple_density_by_course"]=dict(easy=0,normal=0,hard=.65,oni=.85,ura=.95)
        raw["groove_quad_density_by_course"]=dict(easy=0,normal=0,hard=.25,oni=.60,ura=.85)
        raw["groove_stream_density_by_course"]=dict(easy=0,normal=0,hard=0,oni=.35,ura=.75)
        raw["groove_triple_complexity_by_course"]=dict(easy=0,normal=0,hard=.2,oni=.45,ura=.75)
    info["description"]=description
    ChartControlSettings.model_validate(raw)
    BUILTIN_PROFILES[name]=raw
    PROFILE_INFO[name]=info
_midi_dev_profile("MIDI Test - M - Guitar Development","MIDI Test - C - Guitar Fidelity",85,
    description="Guitar attacks anchor short regular or double-time pockets; 220 generated-hit ceiling.")
_midi_dev_profile("MIDI Test - N - Bass Development","MIDI Test - D - Bass Fidelity",85,
    description="Bass attacks anchor playable color-coherent pockets; 220 generated-hit ceiling.")
_midi_dev_profile("MIDI Test - O - Keys Development","MIDI Test - E - Keys Fidelity",85,
    description="Keyboard and synth attacks anchor short pockets, with real spacing and source constraints.")
_midi_dev_profile("MIDI Test - P - Vocal Sustain","MIDI Test - F - Vocal Fidelity",0,sustain=100,
    description="Actual vocal note-off durations create clearance-safe rolls on lower courses. Match against F.")
_midi_dev_profile("MIDI Test - Q - Keys Sustain","MIDI Test - E - Keys Fidelity",0,sustain=100,
    description="Actual keyboard and synth note-off durations create rolls on lower courses. Match against E.")
_midi_dev_profile("MIDI Test - R - Blend Development","MIDI Test - L - Phrase Focus Blend",65,
    description="Develop source-anchored instrumental pockets only in phrases led by a pitched family.")
# END SPRINT 15E DEVELOPMENT TRIALS

# BEGIN SPRINT 15F PHRASE TRIALS
def _phrase_trial(letter,name,base,description):
    source=next(k for k in BUILTIN_PROFILES if k.startswith("MIDI Test - "+base+" - "))
    target="MIDI Test - "+letter+" - "+name
    BUILTIN_PROFILES[target]=_midi_test_copy(BUILTIN_PROFILES[source])
    info=_midi_test_copy(PROFILE_INFO[source])
    info["midi_routing_recipe"]["instrument_phrasing"]=100
    info["description"]=description
    PROFILE_INFO[target]=info
_phrase_trial("S","Guitar Phrasing","M","Matched M comparison: moving riffs favor coherent triple and quad pockets, repeated grooves stay compact.")
_phrase_trial("T","Bass Phrasing","N","Matched N comparison: repeated bass grooves favor compact, color-coherent pockets over isolated streams.")
_phrase_trial("U","Keys Phrasing","O","Matched O comparison: moving lines favor longer safe pockets, held notes and sparse attacks resist enrichment.")
_phrase_trial("V","Blend Phrasing","R","Matched R comparison: phrase-aware pockets based only on the selected lead instrument evidence.")
# END SPRINT 15F PHRASE TRIALS

# BEGIN SPRINT 15G HANDOFF TRIALS
def _handoff_trial(letter,name,base,support,description):
    source=next(k for k in BUILTIN_PROFILES if k.startswith("MIDI Test - "+base+" - "))
    target="MIDI Test - "+letter+" - "+name
    BUILTIN_PROFILES[target]=_midi_test_copy(BUILTIN_PROFILES[source])
    info=_midi_test_copy(PROFILE_INFO[source])
    info["midi_routing_recipe"].update(blend_mode="adaptive_handoff",handoff_support=support)
    info["description"]=description
    PROFILE_INFO[target]=info
_handoff_trial("W","Adaptive Handoff","L",25,"Matched L blend: one evidence-led instrument per four-bar phrase, sparse supporting accents and bar-local fallback.")
_handoff_trial("X","Adaptive Development","V",25,"Matched V development: same phrase-aware burst controls plus adaptive handoff.")
_handoff_trial("Y","Lead Handoff","L",0,"Matched W handoff with supporting accents disabled; silent lead bars still fall back to an active selected family.")
_handoff_trial("Z","Instrument Handoff","L",25,"Pitched instruments emphasized, drums still available as a supporting or fallback family. Try when W remains drum-led.")
PROFILE_INFO["MIDI Test - Z - Instrument Handoff"]["midi_routing_recipe"]["role_weights"].update(drums=75,bass=100,guitar=100,keys=100,vocals=65)
# END SPRINT 15G HANDOFF TRIALS

# Production built-ins explicitly restore the original rhythm-source pipeline.
# Older user profiles without a recipe retain their historical load behavior.
for _info in PROFILE_INFO.values():
    _info.setdefault("midi_routing_recipe", None)

# Studio experimental profiles: deliberately matched configurations for listening tests.
from taikolab.ui.profile_recipes import MidiRoutingRecipe, StudioSourceRecipe

def _studio_trial(label, description, weights, *, fidelity="develop", patterns=(0,0,0,0),
                  development=0, sustain=0, phrase=0, blend="simultaneous",
                  support=0, lead="auto", primary="blend", course_focus=None):
    name="Studio Test - "+label
    raw=_midi_test_copy(BUILTIN_PROFILES["MIDI Test - B - MIDI Drums"])
    courses=("easy","normal","hard","oni","ura")
    # Identical density and other settings, except specifically named trial knobs.
    for key,value in zip(("double","triple","quad","stream"),patterns):
        raw["groove_"+key+"_density_by_course"]=dict(zip(courses,(0,value*.25,value*.65,value,value)))
    raw["groove_triple_complexity_by_course"]=dict(zip(courses,(0,.1,.2,.85,.85)))
    raw["groove_stream_density_by_course"]["hard"]=min(.05,raw["groove_stream_density_by_course"]["hard"])
    raw["groove_triple_max_bpm"]=300
    raw["groove_triple_max_hits"]=10
    # Give source-guided trials access to both safe rhythmic subdivisions.
    raw.update(rhythm_speed_mode="mixed",burst_speed_ceiling=250,
               hihat_mode="full",ride_cymbal_mode="full_kat")

    # Keep density and pattern eligibility consistent across matched trials.
    for course,scale in zip(courses,(.85,1.,1.15,1.5,1.5)):
        raw["difficulty_overrides"][course]["density_scale"]=scale
        if fidelity=="develop":
            raw["difficulty_overrides"][course]["phrase_variation"]={"easy":0,"normal":0,"hard":.35,"oni":.75,"ura":.85}[course]
    route=MidiRoutingRecipe(role_weights=weights,required_roles=list(weights),min_families=len(weights),
        blend_mode=blend,instrument_development=development,instrument_phrasing=phrase,
        sustain_rolls=sustain,handoff_support=support)
    source=StudioSourceRecipe(fidelity=fidelity,lead=lead,primary=primary,courseFocus=course_focus or {})
    source.validate_route(route)
    ChartControlSettings.model_validate(raw)
    BUILTIN_PROFILES[name]=raw
    PROFILE_INFO[name]={"description":description,"motifs":[],"midi_routing_recipe":route.model_dump(),
                        "studio_source_recipe":source.model_dump()}

_patterns=(.55,.85,.65,.5)
_studio_trial("A - Drums Preserve","Drums only. Baseline for B; no additive pattern development.",{"drums":100},fidelity="preserve")
_studio_trial("B - Drums Develop","Matched A, adding source-anchored doubles, triples, quads and streams.",{"drums":100},patterns=_patterns,development=85)
_studio_trial("C - Bass Preserve","Bass only. Baseline for D; no added hits.",{"bass":100},fidelity="preserve")
_studio_trial("D - Bass Develop","Matched C with the same pattern settings as B. Listen for bass-anchored taiko phrasing.",{"bass":100},patterns=_patterns,development=85)
_studio_trial("E - Guitar Triples","Guitar only. High triple preference, other pattern preferences off.",{"guitar":100},patterns=(0,1,0,0),development=100)
_studio_trial("F - Guitar Quads & Streams","Matched E; quad and stream preferences instead of triples.",{"guitar":100},patterns=(0,0,1,1),development=100)
_studio_trial("G - Vocals Preserve","Vocal attacks only. Baseline for H.",{"vocals":100},fidelity="preserve")
_studio_trial("H - Vocal Sustain","Matched G, with actual vocal-duration rolls on every course and 25% balloons; no additive patterns.",{"vocals":100},sustain=100)
BUILTIN_PROFILES["Studio Test - H - Vocal Sustain"]["source_balloon_share"]=.25
_studio_trial("I - Bass + Drums Layered","Matched blend baseline for J. Bass preferred on collisions; drums at 65%.",{"bass":100,"drums":65},lead="bass")
_studio_trial("J - Bass + Drums Handoff","Matched I with adaptive phrase handoff and 25% supporting accents.",{"bass":100,"drums":65},lead="bass",blend="adaptive_handoff",support=25)
_studio_trial("K - Course Source Split","Easy drums only, Normal bass only, Hard drums first, Oni bass only, Ura layered. Same authorized tracks.",{"bass":100,"drums":100},patterns=_patterns,development=85,
              course_focus={"easy":"drums:only","normal":"bass:only","hard":"drums:fallback","oni":"bass:only","ura":"all"})

# Feedback 3: isolated color comparison; identical timing and pattern settings.
for _tag,_ratio in (("L - Drum Colors Don",0.),("M - Drum Colors Ka",1.)):
    _studio_trial(_tag,"Matched A. Isolated cymbal and unknown MIDI hits colored "+("Don." if _ratio==0 else "Ka."),{"drums":100},fidelity="preserve")
    BUILTIN_PROFILES["Studio Test - "+_tag].update(isolated_cymbal_ka_ratio=_ratio,unknown_drum_ka_ratio=_ratio)

# Feedback 4: matched high-development stress tests; no timing changes.
for _tag,_prefs in (("N - Drums Intensive",(.8,1.,1.,1.)),("O - Drums Streams",(0.,0.,0.,1.))):
    _studio_trial(_tag,"Intensive development: up to 3 safe source-anchored pockets per Oni/Ura measure; "+("all pattern families." if _tag.startswith("N") else "streams only."),{"drums":100},patterns=_prefs,development=100)
    BUILTIN_PROFILES["Studio Test - "+_tag]["pattern_pockets_per_bar"]=3

# Preserve definitions for old saved projects; don't crowd the live chooser.
for _n,_meta in PROFILE_INFO.items():
    if _n.startswith(("MIDI Test - ","Rhythm Test - ","Studio Test - L - ","Studio Test - M - ")):
        _meta["archived"]=True
PROFILE_INFO["Studio Test - O - Drums Streams"]["description"]="Stream-only diagnostic, not a finished playable arrangement. Compare with N to assess subdivision selection."
_studio_trial("P - Drums Intensive Regular","Matched N, regular subdivisions only. Same source, density, complexity and family settings; no double-speed additions.",{"drums":100},patterns=(.8,1.,1.,1.),development=100)
BUILTIN_PROFILES["Studio Test - P - Drums Intensive Regular"].update(pattern_pockets_per_bar=3,rhythm_speed_mode="regular")

_studio_trial("Q - Drum Fill Rolls","Matched B with explicit drum fill rolls, 25% balloons and extra clearance. High courses protect fast grooves; lower courses permit dense groove compression.",{"drums":100},patterns=_patterns,development=85)
BUILTIN_PROFILES["Studio Test - Q - Drum Fill Rolls"].update(fill_roll_density_by_course={c:.8 for c in ("easy","normal","hard","oni","ura")},breathing_room_by_course={c:.35 for c in ("easy","normal","hard","oni","ura")},source_balloon_share=.25)

# Feedback 13: explicit, authorized per-bar fallback rather than silent strict drums.
_studio_trial("R - Drums First Guitar Fallback","Drums where present, guitar when no eligible drums are present. Moderate patterns; no unauthorized sources.",{"drums":100,"guitar":100},patterns=_patterns,development=65,lead="drums",primary="fallback")

# Feedback 14: mixed sources yield only during selected sustained vocals.
_studio_trial("S - Vocal Holds Over Blend","Layer drums, guitar and vocals. During selected vocal holds of at least 1.2 seconds, other attacks yield until note-off. Moderate pattern development and sustain rolls.",{"drums":100,"guitar":70,"vocals":100},patterns=(.35,.55,.35,.25),development=55,sustain=100)
PROFILE_INFO["Studio Test - S - Vocal Holds Over Blend"]["studio_source_recipe"]["vocalSustainPriority"]=True
BUILTIN_PROFILES["Studio Test - S - Vocal Holds Over Blend"]["source_balloon_share"]=.25
_vocal_blend_name="Vocal Holds Over Blend"
BUILTIN_PROFILES[_vocal_blend_name]=_midi_test_copy(BUILTIN_PROFILES["Studio Test - S - Vocal Holds Over Blend"])
PROFILE_INFO[_vocal_blend_name]=_midi_test_copy(PROFILE_INFO["Studio Test - S - Vocal Holds Over Blend"])
PROFILE_INFO[_vocal_blend_name]["description"]=(
    "MIDI-informed drums, guitar and vocal blend with vocal-hold priority, "
    "actual-duration sustain rolls, 25% balloons and shared arrangement controls."
)

# Feedback 15: Q explicitly permits independent CPU-detected fill rolls only
# in completely unoccupied MIDI bars; other profiles remain exact-source.
PROFILE_INFO["Studio Test - Q - Drum Fill Rolls"]["studio_source_recipe"]["audioFillRolls"]=True
PROFILE_INFO["Studio Test - Q - Drum Fill Rolls"]["description"]+=" Also permits genuine CPU-detected hand/cymbal roll evidence in otherwise empty MIDI bars."
