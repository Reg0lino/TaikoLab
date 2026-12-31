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
        enable_big_notes=True, fold_blasts_to_rolls=False,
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


_add("Drum Fidelity", "Strict drum sources with no generated fills or color variation. Full eligible hats; course density limits still apply.",
     modes=("drums",)*4, density=(.85, 1., 1.15, 1.5), doubles=(0,)*4, triples=(0,)*4,
     quads=(0,)*4, complexity=(0,)*4, rolls=(0,)*4, variation=(0,)*4,
     style="pockets", hats="full", ride="full_kat", cymbals=1., sync=0, snare=0, kusu=0)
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
_add("Odd-Meter Fidelity", "Drum sources and no synthetic clusters. Keeps the existing aligned meter and subdivisions; adaptive hats reduce clutter.",
     modes=("drums",)*4, density=(.85, 1., 1.15, 1.45), doubles=(0,)*4,
     triples=(0,)*4, quads=(0,)*4, complexity=(0,)*4, rolls=(0,)*4,
     variation=(0,)*4, style="pockets", sync=0, snare=0, kusu=0)
_add("Dense Streams & Endurance", "Higher Oni/Ura density, frequent eligible quads and mini-streams using the legacy Hybrid phrase engine. Hard still avoids generated quads.",
     modes=("hybrid", "hybrid", "drums", "hybrid"), density=(.90, 1., 1.15, 1.65),
     doubles=(0, .05, .25, .45), triples=(0, .15, .55, .90), quads=(0, 0, 0, .90),
     complexity=(0, .10, .15, .85), cadence="escalate_4bar", max_hits=10,
     max_bpm=290, ramp=.75, cymbals=.65, motifs=("DDDD", "DDKK", "DDKKDDKK"))
