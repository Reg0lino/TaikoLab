from types import SimpleNamespace as NS

from unittest import TestCase

from taikolab.exporters.chart_dna import analyze_chart_dna


def measure(notes, start=0, end=2, numerator=4, denominator=4, free=False):
    return NS(notes=notes, start_sec=start, end_sec=end, numerator=numerator,
              denominator=denominator, free_timing=free)


def course(*measures):
    return NS(measures=list(measures), difficulty="oni")


def test_resolution_independence_and_overlapping_windows():
    notes = [1, 1, 2, 2, 1, 1, 2, 2]
    sparse = [v for n in notes for v in (n, 0, 0)]
    a = analyze_chart_dna(course(measure(notes)))
    b = analyze_chart_dna(course(measure(sparse)))
    assert a == b
    assert a["groups"] == {"stream": 1}
    assert a["group_hits"] == {"stream": 8}
    assert a["overlapping_triples"] == 6
    assert a["overlapping_quads"] == 5
    assert a["top_patterns"]["stream"] == [("DDKKDDKK", 1)]


def test_triplets_in_straight_meter():
    notes = [0] * 12
    notes[:3] = [2, 2, 1]
    result = analyze_chart_dna(course(measure(notes)))
    assert result["groups"] == {"triple": 1}
    assert result["dense_gap_quarter_beats"] == {"1/3": 2}
    assert result["top_patterns"]["triple"] == [("KKD", 1)]


def test_cross_bar_groups_odd_meter_and_specials():
    a = measure([0, 0, 0, 0, 0, 1], end=1.5, numerator=3)
    b = measure([2, 3, 5, 0, 8, 4, 0, 0], start=1.5, end=3.5)
    d = analyze_chart_dna(course(a, b))
    assert d["groups"] == {"triple": 1, "single": 1}
    assert d["big"] == 2
    assert d["special_starts"] == {"5": 1}
    assert sum(d["group_hits"].values()) + d["unclassified_hits"] == d["total_hits"]


def test_delay_and_free_timing_do_not_invent_patterns():
    d = analyze_chart_dna(course(
        measure([0,0,0,1], end=2),
        measure([2,0,0,0], start=3, end=5),
        measure([1,2,3,4], start=5, end=7, free=True)))
    assert d["groups"] == {"single": 2}
    assert d["unclassified_hits"] == 4


def test_real_time_density_at_different_tempos():
    notes = [1] * 8
    fast = analyze_chart_dna(course(measure(notes, end=1)))
    slow = analyze_chart_dna(course(measure(notes, end=2)))
    assert fast["groups"] == slow["groups"]
    assert fast["peak_nps"]["1.0"] == 8
    assert slow["peak_nps"]["1.0"] == 4
    assert fast["minimum_interval_ms"] == 125


def test_gallop_candidates():
    # quarter-beat, half-beat
    d = analyze_chart_dna(course(measure([1,2,0,1]+[0]*12)))
    assert d["gallop_candidates"] == 1


def test_empty_and_malformed_geometry():
    assert analyze_chart_dna(course())["total_hits"] == 0
    with TestCase().assertRaises(ValueError):
        analyze_chart_dna(course(measure([1], start=1, end=0)))
    with TestCase().assertRaises(ValueError):
        analyze_chart_dna(course(measure([1]), measure([2],start=1,end=3)))

def test_meter_mix_includes_default_4_4_and_separates_free_timing():
    bars = [
        measure([1, 2], start=i, end=i+1, numerator=n, denominator=d, free=free)
        for i, (n, d, free) in enumerate([(4,4,False)]*17 + [(7,8,False), (5,4,False), (4,4,True)])
    ]
    result = analyze_chart_dna(course(*bars))
    assert result["meter_bar_counts"] == {"4/4": 17, "7/8": 1, "5/4": 1}
    assert result["total_bars"] == 20
    assert result["free_timing_bars"] == 1
    assert result["free_timing_hits"] == 2
    assert sum(result["meter_bar_counts"].values()) + result["free_timing_bars"] == result["total_bars"]
    assert result["unclassified_hits"] == 2


def test_special_overlap_has_separate_reason():
    d = analyze_chart_dna(course(measure([5, 1, 2, 8, 3, 0, 0, 0])))
    assert d["unclassified_hits"] == 2
    assert d["special_overlap_hits"] == 2
    assert d["free_timing_hits"] == 0
    assert d["meter_bar_counts"] == {"4/4": 1}
    assert d["total_hits"] == 3
