import argparse
import ast
import datetime
import json
import re
import shutil
from pathlib import Path

FILES = {'src/taikolab/exporters/chart_dna.py': '"""Read-only, resolution-invariant chart metrics inspired by '
                                        'TJAPlaylister.\n'
                                        '\n'
                                        'One playable course/path at a time. Quarter-note distances '
                                        'determine groups;\n'
                                        'seconds determine physical density. Neither input nor chart exports '
                                        'are changed.\n'
                                        '"""\n'
                                        'from collections import Counter\n'
                                        'from fractions import Fraction\n'
                                        'from math import isfinite\n'
                                        '\n'
                                        'VERSION = 1\n'
                                        'MAX_GROUP_GAP = Fraction(1, 2)  # eighth-note or closer\n'
                                        'FAMILIES = ("single", "double", "triple", "quad", "mini_stream", '
                                        '"stream")\n'
                                        '\n'
                                        '\n'
                                        'def _family(n):\n'
                                        '    return FAMILIES[n - 1] if n <= 4 else ("mini_stream" if n < 8 '
                                        'else "stream")\n'
                                        '\n'
                                        '\n'
                                        'def _peak(times, window):\n'
                                        '    left = best = 0\n'
                                        '    for right, t in enumerate(times):\n'
                                        '        while left < right and t - times[left] >= window - 1e-9:\n'
                                        '            left += 1\n'
                                        '        best = max(best, right - left + 1)\n'
                                        '    return round(best / window, 2)\n'
                                        '\n'
                                        '\n'
                                        'def analyze_chart_dna(course):\n'
                                        '    """Accept a ChartDifficulty (or compatible object); return '
                                        'JSON-safe metrics.\n'
                                        '\n'
                                        '    Maximal groups join adjacent hits no farther than an eighth '
                                        'note apart,\n'
                                        '    including across contiguous barlines. A gap in audio geometry, '
                                        'special note,\n'
                                        '    or free-timing bar breaks groups. Free-timing hits count as '
                                        'unclassified,\n'
                                        '    not guessed metric rhythms. Count overlapping motifs '
                                        'separately.\n'
                                        '    """\n'
                                        '    groups = Counter()\n'
                                        '    group_hits = Counter()\n'
                                        '    signatures = {family: Counter() for family in FAMILIES}\n'
                                        '    interval_counts = Counter()\n'
                                        '    windows = {3: Counter(), 4: Counter()}\n'
                                        '    colors = Counter()\n'
                                        '    specials = Counter()\n'
                                        '    unclassified = big = color_changes = transitions = '
                                        'gallop_candidates = 0\n'
                                        '    times = []\n'
                                        '    run = []\n'
                                        '    gaps = []\n'
                                        '    longest = 0\n'
                                        '    last_end = None\n'
                                        '    beat = Fraction(0)\n'
                                        '    special_active = False\n'
                                        '\n'
                                        '    def flush():\n'
                                        '        nonlocal longest, color_changes, transitions, '
                                        'gallop_candidates\n'
                                        '        if not run:\n'
                                        '            return\n'
                                        '        n = len(run)\n'
                                        '        family = _family(n)\n'
                                        '        groups[family] += 1\n'
                                        '        group_hits[family] += n\n'
                                        '        longest = max(longest, n)\n'
                                        '        pattern = "".join(h[1] for h in run)\n'
                                        '        # Bound individual signature size; preserve actual run '
                                        'length separately.\n'
                                        '        if n <= 32:\n'
                                        '            signatures[family][pattern] += 1\n'
                                        '        transitions += n - 1\n'
                                        '        color_changes += sum(a != b for a, b in zip(pattern, '
                                        'pattern[1:]))\n'
                                        '        for size, counts in windows.items():\n'
                                        '            for index in range(n - size + 1):\n'
                                        '                counts[pattern[index:index + size]] += 1\n'
                                        '        for a, b in zip(gaps, gaps[1:]):\n'
                                        '            if min(a, b) > 0 and max(a, b) / min(a, b) in (2, 3):\n'
                                        '                gallop_candidates += 1\n'
                                        '        run.clear()\n'
                                        '        gaps.clear()\n'
                                        '\n'
                                        '    for m in course.measures:\n'
                                        '        start, end = float(m.start_sec), float(m.end_sec)\n'
                                        '        if not (isfinite(start) and isfinite(end) and end > '
                                        'start):\n'
                                        '            raise ValueError("Chart DNA needs finite, positive '
                                        'measure durations")\n'
                                        '        if last_end is not None and start < last_end - 1e-6:\n'
                                        '            raise ValueError("Chart DNA needs non-overlapping '
                                        'ordered measures")\n'
                                        '        if last_end is not None and abs(start - last_end) > 1e-6:\n'
                                        '            flush()\n'
                                        '        span = Fraction(4 * m.numerator, m.denominator)\n'
                                        '        if m.free_timing:\n'
                                        '            flush()\n'
                                        '        for i, code in enumerate(m.notes):\n'
                                        '            if code == 0:\n'
                                        '                continue\n'
                                        '            if code not in (1, 2, 3, 4):\n'
                                        '                flush()\n'
                                        '                if code in (5, 6, 7, 9):\n'
                                        '                    specials[str(code)] += 1\n'
                                        '                    special_active = True\n'
                                        '                elif code == 8:\n'
                                        '                    special_active = False\n'
                                        '                continue\n'
                                        '            pos = Fraction(i, len(m.notes))\n'
                                        '            q = beat + span * pos\n'
                                        '            t = start + float(pos) * (end - start)\n'
                                        '            color = "D" if code in (1, 3) else "K"\n'
                                        '            times.append(t)\n'
                                        '            colors[color] += 1\n'
                                        '            big += code in (3, 4)\n'
                                        '            if m.free_timing or special_active:\n'
                                        '                flush()\n'
                                        '                unclassified += 1\n'
                                        '                continue\n'
                                        '            if run:\n'
                                        '                gap = q - run[-1][0]\n'
                                        '                if not 0 < gap <= MAX_GROUP_GAP:\n'
                                        '                    flush()\n'
                                        '                else:\n'
                                        '                    gaps.append(gap)\n'
                                        '                    interval_counts[str(gap)] += 1\n'
                                        '            run.append((q, color))\n'
                                        '        if m.free_timing:\n'
                                        '            flush()\n'
                                        '        beat += span\n'
                                        '        last_end = end\n'
                                        '    flush()\n'
                                        '    total = len(times)\n'
                                        '    duration = (course.measures[-1].end_sec - '
                                        'course.measures[0].start_sec\n'
                                        '                if course.measures else 0)\n'
                                        '    return {\n'
                                        '        "version": VERSION,\n'
                                        '        "difficulty": str(course.difficulty),\n'
                                        '        "total_hits": total,\n'
                                        '        "don": colors["D"], "ka": colors["K"], "big": big,\n'
                                        '        "unclassified_hits": unclassified,\n'
                                        '        "duration_seconds": round(duration, 6),\n'
                                        '        "average_nps": round(total / duration, 2) if duration else '
                                        '0,\n'
                                        '        "peak_nps": {str(w): _peak(times, w) for w in (0.5, 1.0, '
                                        '2.0)},\n'
                                        '        "minimum_interval_ms": round(min((b-a)*1000 for a,b in '
                                        'zip(times, times[1:])), 3) if total > 1 else None,\n'
                                        '        "groups": dict(groups),\n'
                                        '        "group_hits": dict(group_hits),\n'
                                        '        "top_patterns": {f: signatures[f].most_common(6) for f in '
                                        'FAMILIES},\n'
                                        '        "longest_group": longest,\n'
                                        '        "overlapping_triples": sum(windows[3].values()),\n'
                                        '        "overlapping_quads": sum(windows[4].values()),\n'
                                        '        "dense_gap_quarter_beats": dict(interval_counts),\n'
                                        '        "color_change_share": round(color_changes / transitions, 4) '
                                        'if transitions else 0,\n'
                                        '        "gallop_candidates": gallop_candidates,\n'
                                        '        "special_starts": dict(specials),\n'
                                        '    }\n',
 'src/taikolab/ui/static/chart-dna-editor.js': '/* Loaded after app.js. Read-only course snapshot analytics, '
                                               'never changes model. */\n'
                                               '(function () {\n'
                                               '  "use strict";\n'
                                               '  const button = document.getElementById("btnChartDna");\n'
                                               '  const panel = document.getElementById("chartDnaPanel");\n'
                                               '  let requestVersion = 0;\n'
                                               '  function invalidate() {\n'
                                               '    requestVersion++;\n'
                                               '    panel.hidden = true;\n'
                                               '    panel.replaceChildren();\n'
                                               '    button.setAttribute("aria-expanded", "false");\n'
                                               '    button.disabled = !getActiveCourse();\n'
                                               '  }\n'
                                               '  window.invalidateChartDna = invalidate;\n'
                                               '  button.addEventListener("click", async () => {\n'
                                               '    if (!panel.hidden) { invalidate(); return; }\n'
                                               '    if (chartBuilderDraft) { showToast("Apply or discard '
                                               'Chart Builder changes first."); return; }\n'
                                               '    const course = getActiveCourse();\n'
                                               '    if (!course) return;\n'
                                               '    const version = ++requestVersion;\n'
                                               '    const snapshot = JSON.stringify(course);\n'
                                               '    const owner = state.data;\n'
                                               '    const editSeq = state.editSeq;\n'
                                               '    panel.hidden = false;\n'
                                               '    button.setAttribute("aria-expanded", "true");\n'
                                               '    panel.textContent = "Analyzing accepted chart…";\n'
                                               '    const isCurrent = () => version === requestVersion && '
                                               'owner === state.data &&\n'
                                               '      editSeq === state.editSeq && course === '
                                               'getActiveCourse() &&\n'
                                               '      !chartBuilderDraft && snapshot === '
                                               'JSON.stringify(course);\n'
                                               '    try {\n'
                                               '      const response = await fetch("/api/chart-dna", '
                                               '{method:"POST", headers:{"Content-Type":"application/json"}, '
                                               'body:snapshot});\n'
                                               '      if (!response.ok) throw new Error("Chart DNA analysis '
                                               'failed (" + response.status + ").");\n'
                                               '      const result = await response.json();\n'
                                               '      if (!isCurrent()) { if (version === requestVersion) '
                                               'invalidate(); return; }\n'
                                               '      window.TaikoPatternVisuals.showReport(panel, result);\n'
                                               '    } catch (err) {\n'
                                               '      if (isCurrent()) panel.textContent = err.message || '
                                               '"Chart DNA analysis failed.";\n'
                                               '      else if (version === requestVersion) invalidate();\n'
                                               '    }\n'
                                               '  });\n'
                                               '  invalidate();\n'
                                               '})();\n',
 'src/taikolab/ui/static/pattern-visuals.css': '.dna-pattern-strip { display:inline-flex; '
                                               'align-items:center; gap:.24em; flex-wrap:nowrap; '
                                               'vertical-align:middle; }\n'
                                               '.dna-pattern-dot { display:inline-block; flex:none; '
                                               'width:.8em; height:.8em; border:1px solid #eee; '
                                               'border-radius:50%; box-sizing:border-box; }\n'
                                               '.dna-pattern-dot.dna-don { background:#e34d38; }\n'
                                               '.dna-pattern-dot.dna-ka { background:#489cdb; }\n'
                                               '.dna-pattern-dot.dna-rest { width:.35em; height:.35em; '
                                               'margin:0 .225em; background:var(--muted,#888); border:0; }\n'
                                               '.dna-report { margin-top:6px; border:1px solid '
                                               'var(--border,#333); padding:8px; '
                                               'background:var(--surface-alt,#101010); }\n'
                                               '.dna-report[hidden] { display:none !important; }\n'
                                               '.dna-report p { margin:5px 0; color:var(--muted,#aaa); }\n'
                                               '.dna-report-grid { display:grid; '
                                               'grid-template-columns:repeat(auto-fit,minmax(155px,1fr)); '
                                               'gap:6px; }\n'
                                               '.dna-report-grid > div { border:1px solid '
                                               'var(--border,#333); padding:6px; min-width:0; }\n'
                                               '.dna-report-grid small { display:block; '
                                               'color:var(--muted,#aaa); margin:3px 0; }\n'
                                               '.dna-report-pattern { display:flex; align-items:center; '
                                               'gap:6px; margin-top:4px; overflow:auto; }\n'
                                               '.dna-report-pattern .dna-pattern-strip { flex-shrink:0; }\n'
                                               '.dna-fill-don { border-color:#e34d38 !important; }\n'
                                               '.dna-fill-ka { border-color:#489cdb !important; }\n',
 'src/taikolab/ui/static/pattern-visuals.js': '/* One accessible, reusable visual component. No assets or '
                                              'external libraries. */\n'
                                              '(function () {\n'
                                              '  "use strict";\n'
                                              '  function render(pattern, label) {\n'
                                              '    const strip = document.createElement("span");\n'
                                              '    strip.className = "dna-pattern-strip";\n'
                                              '    strip.setAttribute("role", "img");\n'
                                              '    strip.setAttribute("aria-label", label || '
                                              '[...pattern].map(n => ({D:"Don", K:"Ka", ".":"rest"}[n] || '
                                              'n)).join(" "));\n'
                                              '    for (const n of pattern) {\n'
                                              '      const dot = document.createElement("i");\n'
                                              '      dot.className = "dna-pattern-dot " + (n === "D" ? '
                                              '"dna-don" : n === "K" ? "dna-ka" : "dna-rest");\n'
                                              '      dot.setAttribute("aria-hidden", "true");\n'
                                              '      strip.append(dot);\n'
                                              '    }\n'
                                              '    return strip;\n'
                                              '  }\n'
                                              '  function enhance() {\n'
                                              '    // Existing examples are sourced from the existing '
                                              'generation rules; preserve descriptions.\n'
                                              '    for (const example of '
                                              'document.querySelectorAll("[data-pattern-spec] '
                                              '.pattern-notes")) {\n'
                                              '      const spec = '
                                              'example.closest("[data-pattern-spec]").dataset.patternSpec;\n'
                                              '      if (!/^[ab_]+$/.test(spec)) continue;\n'
                                              '      const pattern = spec.replace(/a/g, "D").replace(/b/g, '
                                              '"K").replace(/_/g, ".");\n'
                                              '      example.replaceChildren(render(pattern));\n'
                                              '    }\n'
                                              '    for (const example of '
                                              'document.querySelectorAll(".cb-pattern")) {\n'
                                              '      const dots = [...example.querySelectorAll(".cb-hit")];\n'
                                              '      if (!dots.length) continue;\n'
                                              '      const pattern = dots.map(dot => '
                                              'dot.classList.contains("cb-d") ? "D" : '
                                              'dot.classList.contains("cb-k") ? "K" : ".").join("");\n'
                                              '      example.replaceChildren(render(pattern));\n'
                                              '    }\n'
                                              '  }\n'
                                              '  function showReport(container, data) {\n'
                                              '    const title = document.createElement("strong");\n'
                                              '    title.textContent = "Chart DNA · " + '
                                              'data.difficulty.toUpperCase() + " · accepted chart";\n'
                                              '    const info = document.createElement("p");\n'
                                              '    info.textContent = data.total_hits + " hits · Don " + '
                                              'data.don + " / Ka " + data.ka +\n'
                                              '      " · average " + data.average_nps + " NPS · peak (0.5 / '
                                              '1 / 2 s): " +\n'
                                              '      ["0.5", "1.0", "2.0"].map(k => data.peak_nps[k]).join(" '
                                              '/ ") +\n'
                                              '      " · longest group " + data.longest_group;\n'
                                              '    const grid = document.createElement("div");\n'
                                              '    grid.className = "dna-report-grid";\n'
                                              '    const labels = { single:"Singles", double:"Doubles", '
                                              'triple:"Triples", quad:"Quads", mini_stream:"Mini-streams '
                                              '(5–7)", stream:"Streams (8+)" };\n'
                                              '    for (const [family, label] of Object.entries(labels)) {\n'
                                              '      const card = document.createElement("div");\n'
                                              '      const heading = document.createElement("strong");\n'
                                              '      heading.textContent = label + " · " + '
                                              '(data.groups[family] || 0);\n'
                                              '      card.append(heading);\n'
                                              '      const share = document.createElement("small");\n'
                                              '      share.textContent = Math.round(100 * '
                                              '(data.group_hits[family] || 0) / Math.max(1, '
                                              'data.total_hits)) + "% of hits";\n'
                                              '      card.append(share);\n'
                                              '      for (const [pattern, count] of '
                                              '(data.top_patterns[family] || []).slice(0, 3)) {\n'
                                              '        const line = document.createElement("div");\n'
                                              '        line.className = "dna-report-pattern";\n'
                                              '        line.append(render(pattern), '
                                              'document.createTextNode(" ×" + count));\n'
                                              '        card.append(line);\n'
                                              '      }\n'
                                              '      grid.append(card);\n'
                                              '    }\n'
                                              '    const rhythm = document.createElement("p");\n'
                                              '    const intervals = '
                                              'Object.entries(data.dense_gap_quarter_beats).sort((a,b) => '
                                              'b[1]-a[1]).slice(0, 6);\n'
                                              '    rhythm.textContent = "Dense intervals (quarter-note '
                                              'units): " +\n'
                                              '      (intervals.map(([gap, count]) => gap + " ×" + '
                                              'count).join(", ") || "none") +\n'
                                              '      " · color changes " + '
                                              'Math.round(data.color_change_share * 100) + "% · uneven 2:1 / '
                                              '3:1 gap candidates " + data.gallop_candidates + ".";\n'
                                              '    const foot = document.createElement("p");\n'
                                              '    foot.textContent = "Rhythmic groups join strikes at '
                                              'eighth-note spacing or closer, independent of grid '
                                              'resolution. " +\n'
                                              '      "Rolling triple/quad windows: " + '
                                              'data.overlapping_triples + "/" + data.overlapping_quads +\n'
                                              '      " (overlapping, not separate groups). Unclassified '
                                              'free-timing/special-overlap hits: " + data.unclassified_hits '
                                              '+ ".";\n'
                                              '    container.replaceChildren(title, info, grid, rhythm, '
                                              'foot);\n'
                                              '  }\n'
                                              '  window.TaikoPatternVisuals = Object.freeze({ render, '
                                              'showReport });\n'
                                              '  if (document.readyState === "loading") '
                                              'document.addEventListener("DOMContentLoaded", enhance, { '
                                              'once: true });\n'
                                              '  else enhance();\n'
                                              '})();\n',
 'tests/test_chart_dna.py': 'from types import SimpleNamespace as NS\n'
                            '\n'
                            'from unittest import TestCase\n'
                            '\n'
                            'from taikolab.exporters.chart_dna import analyze_chart_dna\n'
                            '\n'
                            '\n'
                            'def measure(notes, start=0, end=2, numerator=4, denominator=4, free=False):\n'
                            '    return NS(notes=notes, start_sec=start, end_sec=end, numerator=numerator,\n'
                            '              denominator=denominator, free_timing=free)\n'
                            '\n'
                            '\n'
                            'def course(*measures):\n'
                            '    return NS(measures=list(measures), difficulty="oni")\n'
                            '\n'
                            '\n'
                            'def test_resolution_independence_and_overlapping_windows():\n'
                            '    notes = [1, 1, 2, 2, 1, 1, 2, 2]\n'
                            '    sparse = [v for n in notes for v in (n, 0, 0)]\n'
                            '    a = analyze_chart_dna(course(measure(notes)))\n'
                            '    b = analyze_chart_dna(course(measure(sparse)))\n'
                            '    assert a == b\n'
                            '    assert a["groups"] == {"stream": 1}\n'
                            '    assert a["group_hits"] == {"stream": 8}\n'
                            '    assert a["overlapping_triples"] == 6\n'
                            '    assert a["overlapping_quads"] == 5\n'
                            '    assert a["top_patterns"]["stream"] == [("DDKKDDKK", 1)]\n'
                            '\n'
                            '\n'
                            'def test_triplets_in_straight_meter():\n'
                            '    notes = [0] * 12\n'
                            '    notes[:3] = [2, 2, 1]\n'
                            '    result = analyze_chart_dna(course(measure(notes)))\n'
                            '    assert result["groups"] == {"triple": 1}\n'
                            '    assert result["dense_gap_quarter_beats"] == {"1/3": 2}\n'
                            '    assert result["top_patterns"]["triple"] == [("KKD", 1)]\n'
                            '\n'
                            '\n'
                            'def test_cross_bar_groups_odd_meter_and_specials():\n'
                            '    a = measure([0, 0, 0, 0, 0, 1], end=1.5, numerator=3)\n'
                            '    b = measure([2, 3, 5, 0, 8, 4, 0, 0], start=1.5, end=3.5)\n'
                            '    d = analyze_chart_dna(course(a, b))\n'
                            '    assert d["groups"] == {"triple": 1, "single": 1}\n'
                            '    assert d["big"] == 2\n'
                            '    assert d["special_starts"] == {"5": 1}\n'
                            '    assert sum(d["group_hits"].values()) + d["unclassified_hits"] == '
                            'd["total_hits"]\n'
                            '\n'
                            '\n'
                            'def test_delay_and_free_timing_do_not_invent_patterns():\n'
                            '    d = analyze_chart_dna(course(\n'
                            '        measure([0,0,0,1], end=2),\n'
                            '        measure([2,0,0,0], start=3, end=5),\n'
                            '        measure([1,2,3,4], start=5, end=7, free=True)))\n'
                            '    assert d["groups"] == {"single": 2}\n'
                            '    assert d["unclassified_hits"] == 4\n'
                            '\n'
                            '\n'
                            'def test_real_time_density_at_different_tempos():\n'
                            '    notes = [1] * 8\n'
                            '    fast = analyze_chart_dna(course(measure(notes, end=1)))\n'
                            '    slow = analyze_chart_dna(course(measure(notes, end=2)))\n'
                            '    assert fast["groups"] == slow["groups"]\n'
                            '    assert fast["peak_nps"]["1.0"] == 8\n'
                            '    assert slow["peak_nps"]["1.0"] == 4\n'
                            '    assert fast["minimum_interval_ms"] == 125\n'
                            '\n'
                            '\n'
                            'def test_gallop_candidates():\n'
                            '    # quarter-beat, half-beat\n'
                            '    d = analyze_chart_dna(course(measure([1,2,0,1]+[0]*12)))\n'
                            '    assert d["gallop_candidates"] == 1\n'
                            '\n'
                            '\n'
                            'def test_empty_and_malformed_geometry():\n'
                            '    assert analyze_chart_dna(course())["total_hits"] == 0\n'
                            '    with TestCase().assertRaises(ValueError):\n'
                            '        analyze_chart_dna(course(measure([1], start=1, end=0)))\n'
                            '    with TestCase().assertRaises(ValueError):\n'
                            '        analyze_chart_dna(course(measure([1]), measure([2],start=1,end=3)))\n',
 'tests/test_chart_dna_ui.py': 'from pathlib import Path\n'
                               'import shutil\n'
                               'import subprocess\n'
                               'from unittest import SkipTest\n'
                               '\n'
                               'STATIC = Path(__file__).resolve().parents[1] / "src/taikolab/ui/static"\n'
                               '\n'
                               '\n'
                               'def test_chart_dna_shared_assets_and_controls():\n'
                               '    for name in ("index.html", "wizard.html"):\n'
                               '        html = (STATIC / name).read_text(encoding="utf-8")\n'
                               '        assert "pattern-visuals.js" in html\n'
                               '        assert "pattern-visuals.css" in html\n'
                               '    html = (STATIC / "index.html").read_text(encoding="utf-8")\n'
                               '    for ident in ("btnSetDonSelection", "btnSetKaSelection", "btnChartDna", '
                               '"chartDnaPanel"):\n'
                               '        assert html.count(f\'id="{ident}"\') == 1\n'
                               '    assert html.index(\'src="/static/app.js?\') < '
                               'html.index(\'src="/static/chart-dna-editor.js?\')\n'
                               '\n'
                               '\n'
                               'def test_recolor_selection_js():\n'
                               '    node = shutil.which("node")\n'
                               '    if not node:\n'
                               '        raise SkipTest("Node is optional; install not required for '
                               'TaikoLab.")\n'
                               '    source = (STATIC / "app.js").read_text(encoding="utf-8")\n'
                               '    fn = source[source.index("function '
                               'setSelectionColor("):source.index("function flipSelectionColors(")]\n'
                               '    script = """\n'
                               'const vm = require("node:vm"), assert = require("node:assert/strict");\n'
                               'let undo=0, finish=0, patch;\n'
                               'const notes=[1,2,3,4,5].map((code,i)=>({code,key:"k"+i}));\n'
                               'const c={state:{data:{overrides:{}},selectedKeys:new '
                               'Set(notes.map(n=>n.key))},\n'
                               ' '
                               'chartBuilderDraft:null,editorBusy:false,getActiveCourse:()=>({}),computeFlattenedEvents:()=>({notes}),\n'
                               ' '
                               'saveUndoPoint:()=>undo++,applyOptimisticNotePatch:p=>patch=JSON.parse(JSON.stringify(p)),\n'
                               ' finishLocalNoteEdit:()=>finish++,showToast:()=>{}};\n'
                               'vm.createContext(c);\n'
                               'vm.runInContext(FUNCTION_SOURCE,c);\n'
                               'c.setSelectionColor("don");assert.deepEqual(patch,{k1:1,k3:3});\n'
                               'assert.equal(undo,1);assert.equal(finish,1);\n'
                               'c.setSelectionColor("ka");assert.deepEqual(patch,{k0:2,k2:4});assert.equal(undo,2);\n'
                               'c.state.selectedKeys=new '
                               'Set(["k1"]);c.setSelectionColor("ka");assert.equal(undo,2);\n'
                               'c.state.selectedKeys=new Set(["k0"]);notes[0].identityAmbiguous=true;\n'
                               'c.setSelectionColor("ka");assert.equal(undo,2);\n'
                               'notes[0].identityAmbiguous=false;c.chartBuilderDraft={};c.setSelectionColor("ka");assert.equal(undo,2);\n'
                               '"""\n'
                               '    import json\n'
                               '    subprocess.run([node, "-e", script.replace("FUNCTION_SOURCE", '
                               'json.dumps(fn), 1)], check=True, timeout=10)\n'}

def once(text, old, new, name):
    if text.count(old) != 1:
        raise ValueError(f"{name}: expected exactly one anchor {old[:90]!r}; nothing written")
    return text.replace(old, new, 1)

def edit_sources(repo):
    outputs = {}
    static = "src/taikolab/ui/static/"
    for file in ("index.html", "wizard.html"):
        name = static+file
        text = (repo/name).read_text(encoding="utf-8")
        if "pattern-visuals.js" in text:
            raise ValueError(f"{name}: already patched")
        text=once(text, "</head>", '  <link rel="stylesheet" href="/static/pattern-visuals.css?v=1" />\n</head>', name)
        anchor='  <script src="/static/scene-presets.js"></script>'
        text=once(text,anchor,'  <script src="/static/pattern-visuals.js?v=1"></script>\n'+anchor,name)
        if file=="index.html":
            anchor='<button type="button" id="btnFlipSelection"'
            match=re.search(r'<button type="button" id="btnFlipSelection"[^>]*>[^<]*</button>',text)
            if not match: raise ValueError("Cannot find Flip selection button")
            text=once(text,match.group(),match.group()+'''
          <button type="button" id="btnSetDonSelection" class="dna-fill-don" title="Set selected hits to Don. Big hits stay big; rolls and balloons are unchanged." disabled>Set Don</button>
          <button type="button" id="btnSetKaSelection" class="dna-fill-ka" title="Set selected hits to Ka. Big hits stay big; rolls and balloons are unchanged." disabled>Set Ka</button>''',name)
            text=once(text,'<div id="diagBar" class="diag-bar mono"></div>','''<div id="diagBar" class="diag-bar mono"></div>
      <button type="button" id="btnChartDna" aria-controls="chartDnaPanel" aria-expanded="false" title="Inspect the current accepted course without rebuilding or saving it." disabled>Chart DNA</button>
      <div id="chartDnaPanel" class="dna-report" hidden role="region" aria-label="Chart DNA report"></div>''',name)
            matches=list(re.finditer(r'<script src="/static/app\.js(?:\?[^"]*)?"></script>',text))
            if len(matches)!=1: raise ValueError("Cannot find unique app.js script")
            text=once(text,matches[0].group(),'<script src="/static/app.js?v=chart-dna-1"></script>\n  <script src="/static/chart-dna-editor.js?v=1"></script>',name)
        outputs[name]=text
    name=static+"app.js"
    text=(repo/name).read_text(encoding="utf-8")
    anchor='  document.getElementById("btnFlipSelection").disabled = state.selectedKeys.size === 0;'
    text=once(text,anchor,anchor+'''
  for (const id of ["btnSetDonSelection", "btnSetKaSelection"]) {
    document.getElementById(id).disabled = state.selectedKeys.size === 0;
  }''',name)
    anchor="function flipSelectionColors() {"
    text=once(text,anchor,'''function setSelectionColor(color) {
  if (!state.data || !state.selectedKeys.size || !["don", "ka"].includes(color)) return;
  if (chartBuilderDraft || state.rebuildInFlight || editorBusy || state.drag || state.tapArmed) {
    showToast("Finish the current chart operation before editing notes.");
    return;
  }
  const course = getActiveCourse();
  if (!course) return;
  const { notes } = computeFlattenedEvents(course);
  const selected = notes.filter(n => state.selectedKeys.has(n.key));
  if (selected.some(n => n.identityAmbiguous || !n.key)) {
    showToast("Cannot recolor ambiguous note positions.");
    return;
  }
  const patch = {};
  for (const n of selected) {
    if (![1, 2, 3, 4].includes(n.code)) continue;
    const code = (color === "don" ? 1 : 2) + (n.code >= 3 ? 2 : 0);
    if (code !== n.code) patch[n.key] = code;
  }
  if (!Object.keys(patch).length) return;
  saveUndoPoint(color === "don" ? "Set Don" : "Set Ka");
  Object.assign(state.data.overrides.note_edits ||= {}, patch);
  applyOptimisticNotePatch(patch);
  finishLocalNoteEdit();
}

'''+anchor,name)
    anchor='document.getElementById("btnFlipSelection").addEventListener("click", flipSelectionColors);'
    text=once(text,anchor,anchor+'''
document.getElementById("btnSetDonSelection").addEventListener("click", () => setSelectionColor("don"));
document.getElementById("btnSetKaSelection").addEventListener("click", () => setSelectionColor("ka"));''',name)
    anchor="function renderDiagnostics() {"
    text=once(text,anchor,anchor+'\n  window.invalidateChartDna?.();',name)
    outputs[name]=text
    name="src/taikolab/ui/server.py"
    text=(repo/name).read_text(encoding="utf-8")
    anchor="from taikolab.exporters.diagnostics import analyze_course"
    text=once(text,anchor,anchor+"\nfrom taikolab.exporters.chart_dna import analyze_chart_dna\nfrom taikolab.schemas import ChartDifficulty",name)
    anchor='    @app.get("/api/wizard/state")'
    text=once(text,anchor,'''    @app.post("/api/chart-dna")
    def chart_dna_report(course: ChartDifficulty):
        # Analyze the accepted snapshot without writing anything.
        try:
            return analyze_chart_dna(course)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

'''+anchor,name)
    outputs[name]=text
    # Local roadmap notes may differ from GitHub; append a distinct checkpoint.
    name="TODO.md"
    if (repo/name).exists():
        text=(repo/name).read_text(encoding="utf-8")
        marker="## Pattern intelligence — sprint 1"
        if marker in text: raise ValueError("Chart DNA checkpoint already exists")
        outputs[name]=text.rstrip()+'''

## Pattern intelligence — sprint 1

- [ ] Validate Set Don/Ka, undo/redo, and read-only Chart DNA report in Windows.
- [ ] Confirm group metrics are stable under equivalent grid subdivisions; current grouping threshold is an eighth-note gap or closer, not a difficulty rating.
- [ ] Next: generator pattern families, phrase/fill-aware scoring, ergonomic density limits, then redesigned profiles and profile inspector.
- Keep MIDI/audio alignment, source policy, and existing generation settings unchanged in sprint 1.
'''
    return outputs

def main():
    parser=argparse.ArgumentParser(description="Apply TaikoLab pattern intelligence sprint 1")
    parser.add_argument("--check",action="store_true",help="Validate without writing")
    args=parser.parse_args()
    repo=Path.cwd()
    if not (repo/"src/taikolab/ui/static/app.js").is_file():
        raise SystemExit("Run from TaikoLab repository root.")
    try:
        changed=edit_sources(repo)
        for name,text in FILES.items():
            if (repo/name).exists():
                raise ValueError(f"New file already exists: {name}")
            changed[name]=text
        for name,text in changed.items():
            if name.endswith(".py"): ast.parse(text, filename=name)
    except (ValueError, OSError, SyntaxError) as exc:
        raise SystemExit(f"Validation failed: {exc}") from exc
    print(f"Validated {len(changed)} files. Alignment, arranger, requirements untouched.")
    if args.check: return
    backup=repo/".taikolab_patch_backup"/("pattern-intelligence-1-"+datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    backup.mkdir(parents=True)
    existed={name:(repo/name).exists() for name in changed}
    for name,was in existed.items():
        if was:
            dst=backup/name
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(repo/name,dst)
    (backup/"manifest.json").write_text(json.dumps(existed,indent=2),encoding="utf-8")
    written=[]
    try:
        for name,text in changed.items():
            path=repo/name
            path.parent.mkdir(parents=True,exist_ok=True)
            tmp=path.with_name(path.name+".taikolab-dna-tmp")
            if tmp.exists(): raise OSError(f"Temporary file already exists: {tmp}")
            try:
                tmp.write_text(text,encoding="utf-8",newline="\n")
                tmp.replace(path)
                written.append(name)
            finally:
                if tmp.exists(): tmp.unlink()
    except Exception:
        for name in reversed(written):
            if existed[name]: shutil.copy2(backup/name,repo/name)
            else: (repo/name).unlink()
        raise
    print(f"Applied. Backup: {backup.relative_to(repo)}")

if __name__=="__main__":
    main()
