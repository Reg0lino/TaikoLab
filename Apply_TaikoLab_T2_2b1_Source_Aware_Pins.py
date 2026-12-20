"""TaikoLab T2.2b1 — guarded source-aware pin patch. Run from repo root."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

BRANCH = "feat/midi-alignment-refinement"
GUARDS = {
    "src/taikolab/schemas.py": "6456ae67ebf6174f3ffeeed6b0d6d8455f1ac02d",
    "src/taikolab/ingest/alignment/artifact.py": "3ee434a987f007a3143468110f5031096bc7e261",
    "src/taikolab/ingest/alignment/score_map.py": "2cb41f40bb6f9b9bc083ff1d6dd885ab0d7c5325",
    "src/taikolab/arranger/quantizer.py": "5788810471b5c237ea54faf62b34216a3618bb35",
    "pyproject.toml": "7f8b0c0863967e30043ad868dde3b963656f5694",
}

REPLACEMENTS = {'src/taikolab/ingest/tab_sync.py': ('7ea2a6f0409c6b339258651f6247180d8dce7c8c',
                                     '64be5e89c32fb0a1ce2509b5657ff7618a0fd4bf',
                                     [(1223,
                                       1223,
                                       '',
                                       '\n'
                                       '\n'
                                       'def sync_source_barlines_between_pins(\n'
                                       '    barline_times: list[float], start_bar: int, end_bar: int,\n'
                                       '    templates, audio_path: Path, *, audio_offset_sec: float = 0.0,\n'
                                       ') -> list[float]:\n'
                                       '    """Source-aware repair uses the fingerprinted full mix, not '
                                       'unverified stems."""\n'
                                       '    from taikolab.ingest.alignment.pin_repair import '
                                       'solve_source_pins\n'
                                       '\n'
                                       '    if not 0 <= start_bar < end_bar < len(barline_times) or '
                                       'end_bar-start_bar < 2:\n'
                                       '        raise ValueError("Need at least 2 bars between pinned start '
                                       'and end barlines.")\n'
                                       '    if len(templates) > 128:\n'
                                       '        raise ValueError("Select at most 128 measures for '
                                       'source-aware repair.")\n'
                                       '    flux = _extract_two_band_percussive_flux(audio_path, '
                                       'is_isolated_drums=False)\n'
                                       '    return solve_source_pins(barline_times, start_bar, end_bar, '
                                       'templates, flux,\n'
                                       '                             offset_sec=audio_offset_sec)\n')]),
 'src/taikolab/ui/server.py': ('10529a2d124bf6e998a5a34c5240abcb5d6474b5',
                               '901daf28787737e19e5d73a68c3f7be105d80420',
                               [(510,
                                 510,
                                 '',
                                 '    overrides: SongOverrides | None = None\n'
                                 '    meters: list[tuple[int, int]] | None = None\n'),
                                (2325,
                                 2326,
                                 '        from taikolab.ingest.tab_sync import sync_barlines_between_pins\n',
                                 '        from taikolab.arranger.quantizer import '
                                 'build_base_and_warped_slots\n'
                                 '        from taikolab.ingest.alignment.artifact import '
                                 'load_alignment_artifact\n'
                                 '        from taikolab.ingest.alignment.pin_repair import '
                                 'build_pin_templates, verify_pin_grid\n'
                                 '        from taikolab.ingest.tab_sync import (\n'
                                 '            _GM_DRUM_MAP, _AUX_PERCUSSION_KEYWORDS, '
                                 'sync_barlines_between_pins,\n'
                                 '            sync_source_barlines_between_pins,\n'
                                 '        )\n'),
                                (2336,
                                 2336,
                                 '',
                                 '        mode = "legacy"\n'
                                 '        reason = "No valid captured source map; legacy pin repair '
                                 'used."\n'),
                                (2337,
                                 2340,
                                 '            updated = sync_barlines_between_pins(\n'
                                 '                req.barline_times, req.start_bar, req.end_bar, analysis, '
                                 'audio_file\n'
                                 '            )\n',
                                 '            artifact = load_alignment_artifact(song_dir) if '
                                 'analysis.alignment_id else None\n'
                                 '            if artifact is not None and req.overrides is not None and '
                                 'req.meters is not None:\n'
                                 '                if analysis.song_id != song_id or req.overrides.song_id != '
                                 'song_id:\n'
                                 '                    raise ValueError("Pin request does not match the '
                                 'active song.")\n'
                                 '                if not 0 <= req.start_bar < req.end_bar < '
                                 'len(req.barline_times) or req.end_bar-req.start_bar < 2:\n'
                                 '                    raise ValueError("Need at least 2 bars between pinned '
                                 'start and end barlines.")\n'
                                 '                base, _ = build_base_and_warped_slots(analysis, '
                                 'req.overrides)\n'
                                 '                count = len(req.barline_times)-1\n'
                                 '                if count != len(base) and req.overrides.trim_end_sec is '
                                 'None:\n'
                                 '                    raise ValueError("Chart measure count differs from its '
                                 'source grid.")\n'
                                 '                verify_pin_grid(artifact, base, req.meters, count, '
                                 'req.start_bar, req.end_bar)\n'
                                 '                templates = build_pin_templates(\n'
                                 '                    artifact, req.start_bar, req.end_bar, _GM_DRUM_MAP, '
                                 '_AUX_PERCUSSION_KEYWORDS,\n'
                                 '                )\n'
                                 '                if len(templates) > 128:\n'
                                 '                    raise ValueError("Select at most 128 measures for '
                                 'source-aware repair.")\n'
                                 '                mode = "source"\n'
                                 '                updated = sync_source_barlines_between_pins(\n'
                                 '                    req.barline_times, req.start_bar, req.end_bar, '
                                 'templates, audio_file,\n'
                                 '                    audio_offset_sec=req.overrides.global_offset_ms / '
                                 '1000.0,\n'
                                 '                )\n'
                                 '                reason = ("Source-aware pin repair; two-band evidence '
                                 'improved."\n'
                                 '                          if updated != req.barline_times else\n'
                                 '                          "No supported improvement from the source-aware '
                                 'pin repair.")\n'
                                 '            else:\n'
                                 '                if artifact is not None:\n'
                                 '                    reason = "Editor did not provide source grid metadata; '
                                 'legacy pin repair used."\n'
                                 '                updated = sync_barlines_between_pins(\n'
                                 '                    req.barline_times, req.start_bar, req.end_bar, '
                                 'analysis, audio_file\n'
                                 '                )\n'),
                                (2342,
                                 2343,
                                 '        return {"barline_times": updated}\n',
                                 '        return {"barline_times": updated, "alignment_mode": mode, '
                                 '"reason": reason,\n'
                                 '                "changed": updated != req.barline_times}\n')]),
 'src/taikolab/ui/static/app.js': ('d2bd3235cd340e718d94af358156117e3cd0bd77',
                                   '703b6875f3130fa09acad1b9a08693398bce1241',
                                   [(5851,
                                     5852,
                                     '    body: JSON.stringify({ barline_times: barlines, start_bar: '
                                     'startBar, end_bar: endBar }),\n',
                                     '    body: JSON.stringify({\n'
                                     '      barline_times: barlines, start_bar: startBar, end_bar: endBar,\n'
                                     '      overrides: state.data.overrides,\n'
                                     '      meters: course.measures.map(m => [m.numerator, m.denominator]),\n'
                                     '    }),\n'),
                                    (5860,
                                     5860,
                                     '',
                                     '  if (json.changed === false) {\n'
                                     '    showToast(json.reason || "No timing change suggested.");\n'
                                     '    return;\n'
                                     '  }\n'),
                                    (5861,
                                     5862,
                                     '    showToast(`Auto-synced bars #${startBar}–#${endBar - 1} to audio '
                                     'transients (notes locked)!`);\n',
                                     '    const method = json.alignment_mode === "source" ? "Source-aware" : '
                                     '"Legacy";\n'
                                     '    showToast(`${method} pin repair: bars #${startBar}–#${endBar - 1} '
                                     '(notes locked)!`);\n')]),
 'src/taikolab/ui/static/index.html': ('91566aa199e022f920908b24de8ea4d2066d0f43',
                                       '08f3a48cbeb6c6c23b475ecee38b0d019d908228',
                                       [(1262,
                                         1263,
                                         '  <script '
                                         'src="/static/app.js?v=sprint-b3-profile-layout"></script>\n',
                                         '  <script '
                                         'src="/static/app.js?v=sprint-t2-2b-source-pins"></script>\n')]),
 'tests/test_sprint_b3_preview_guard.py': ('f401b3edd9bb3198daf6d52d179e8800a4a8c4dd',
                                           '967352f10746e00e4dfdaa239c05a46a5e698a59',
                                           [(14,
                                             15,
                                             '        '
                                             "self.assertIn('app.js?v=sprint-b3-profile-layout',html)\n",
                                             '        '
                                             "self.assertIn('app.js?v=sprint-t2-2b-source-pins',html)\n"),
                                            (21,
                                             22,
                                             '                '
                                             "self.assertIn('app.js?v=sprint-b3-profile-layout',response.text)\n",
                                             '                '
                                             "self.assertIn('app.js?v=sprint-t2-2b-source-pins',response.text)\n")]),
 'TODO.md': ('1ad88825208d69b8e2751eb988e2ce4b85cf7d91',
             '4c41fd782eb99a7be2b0bf5d8e9356a57d45d620',
             [(26,
               27,
               '- [ ] T2.2a: capture raw MIDI identity from the same parsed bytes, the selected legacy warp, '
               'file fingerprints and explicit kept/split/clipped output lineage in versioned local '
               'alignment.json. Bind to analysis ID and byte digest; fail open to legacy analysis on '
               'unavailable/stale capture. Diagnostic only: no pin/quantizer behavior change until '
               'validated. GP structure reconciliation and authoritative grid remain T2.2b.\n',
               '- [x] T2.2a: captured raw MIDI identity, selected legacy warp, file fingerprints and '
               'kept/split/clipped output lineage in local alignment.json; user reported tests passed (exact '
               'count not supplied).\n'
               '- [ ] T2.2b1: source-aware two-pin repair on verified existing MIDI grids, exact pinned '
               'boundaries, immutable raw membership, preserve notes; ambiguous/clipped/padded selected bars '
               'reject, old/stale caches use labeled legacy path. Score-time fractions preserve source tempo '
               'inside bars. Full-mix evidence only; local confidence/class-aware transient acceptance is '
               'T2.3. Playtest on new import.\n'
               '- [ ] T2.2b2: GP structure reconciliation and canonical quantizer geometry; prevent legacy '
               'output-index GP meter reassignment, keep deliberate overrides explicit and protect '
               'topology.\n')])}

NEW_FILES = {'src/taikolab/ingest/alignment/pin_repair.py': '"""Source-aware, bounded pin repair. The existing solver '
                                                'remains the legacy route."""\n'
                                                'from __future__ import annotations\n'
                                                '\n'
                                                'from bisect import bisect_right\n'
                                                'from dataclasses import dataclass\n'
                                                'from fractions import Fraction\n'
                                                'from math import isfinite\n'
                                                'from typing import Mapping, Sequence\n'
                                                '\n'
                                                'import numpy as np\n'
                                                '\n'
                                                'from .artifact import AlignmentArtifact\n'
                                                '\n'
                                                '\n'
                                                '@dataclass(frozen=True)\n'
                                                'class PinEvent:\n'
                                                '    source_id: tuple[int, int]\n'
                                                '    fraction: float  # fraction of nominal score TIME, '
                                                'preserves intra-bar tempo\n'
                                                '    drum_class: str\n'
                                                '\n'
                                                '\n'
                                                '@dataclass(frozen=True)\n'
                                                'class PinTemplate:\n'
                                                '    source_duration: float\n'
                                                '    meter: tuple[int, int]\n'
                                                '    events: tuple[PinEvent, ...]\n'
                                                '\n'
                                                '\n'
                                                'def verify_pin_grid(artifact, base_slots, meters, count, '
                                                'start, end):\n'
                                                '    """Require verified raw geometry for every bar through '
                                                'the requested span.\n'
                                                '\n'
                                                '    Current dragged timestamps are not used to infer '
                                                'identity. A reconstructed,\n'
                                                '    merged, inserted or meter-modified base grid is not a '
                                                'safe correspondence.\n'
                                                '    """\n'
                                                '    if not 0 <= start < end <= count or len(meters) != '
                                                'count:\n'
                                                '        raise ValueError("Invalid pin grid topology")\n'
                                                '    if count > len(base_slots) or count > '
                                                'len(artifact.output_bars):\n'
                                                '        raise ValueError("Chart has bars not represented by '
                                                'source alignment")\n'
                                                '    for i in range(count):\n'
                                                '        slot, bar = base_slots[i], artifact.output_bars[i]\n'
                                                '        if (slot.measure_idx != i\n'
                                                '                or abs(slot.start_sec - '
                                                'bar.audio_start_sec) > 0.001\n'
                                                '                or (start <= i < end and abs(slot.end_sec - '
                                                'bar.audio_end_sec) > 0.001)\n'
                                                '                or (slot.numerator, slot.denominator) != '
                                                '(bar.numerator, bar.denominator)\n'
                                                '                or tuple(meters[i]) != (bar.numerator, '
                                                'bar.denominator)):\n'
                                                '            raise ValueError("Current chart grid does not '
                                                'correspond to the captured MIDI measures")\n'
                                                '\n'
                                                '\n'
                                                'def build_pin_templates(\n'
                                                '    artifact: AlignmentArtifact, start: int, end: int,\n'
                                                '    drum_map: Mapping[int, str], aux_keywords: '
                                                'Sequence[str],\n'
                                                ') -> tuple[PinTemplate, ...]:\n'
                                                '    if not 0 <= start < end <= len(artifact.output_bars):\n'
                                                '        raise ValueError("Invalid source pin range")\n'
                                                '    # Event coordinates come from raw MIDI ticks and its '
                                                'exact tempo map.\n'
                                                '    # Legacy split points are in score seconds, not '
                                                'necessarily integer ticks.\n'
                                                '    tempos = artifact.source_tempos\n'
                                                '    tempo_ticks = [p.tick for p in tempos]\n'
                                                '    events_by_bar: dict[int, list[tuple[float, PinEvent]]] '
                                                '= {}\n'
                                                '    seen: dict[str, float] = {}\n'
                                                '    for e in sorted(artifact.source_events, key=lambda e: '
                                                '(e.tick, e.track_index, e.message_index)):\n'
                                                '        if e.channel != 9 or any(k in '
                                                'artifact.track_names[e.track_index].lower() for k in '
                                                'aux_keywords):\n'
                                                '            continue\n'
                                                '        cls = drum_map.get(e.pitch, "unknown")\n'
                                                '        if cls not in ("kick", "snare", "tom", "crash"):\n'
                                                '            continue\n'
                                                '        p = tempos[bisect_right(tempo_ticks, e.tick) - 1]\n'
                                                '        t = float((Fraction(p.elapsed_microseconds) +\n'
                                                '                   Fraction((e.tick - p.tick) * '
                                                'p.microseconds_per_quarter,\n'
                                                '                            artifact.ticks_per_quarter)) / '
                                                '1_000_000)\n'
                                                '        # Mirror the legacy drum filter without changing '
                                                'raw event identities.\n'
                                                '        if cls in seen and t - seen[cls] < 0.015:\n'
                                                '            continue\n'
                                                '        seen[cls] = t\n'
                                                '        events_by_bar.setdefault(e.bar_id, []).append((t, '
                                                'PinEvent(\n'
                                                '            (e.track_index, e.message_index), 0.0, cls,\n'
                                                '        )))\n'
                                                '    templates = []\n'
                                                '    for b in artifact.output_bars[start:end]:\n'
                                                '        if (b.lineage != "contained" or '
                                                'len(b.source_bar_ids) != 1\n'
                                                '                or abs(b.audio_start_sec - '
                                                'b.full_audio_start_sec) > 1e-7\n'
                                                '                or abs(b.audio_end_sec - '
                                                'b.full_audio_end_sec) > 1e-7):\n'
                                                '            raise ValueError("Pinned range contains an '
                                                'ambiguous, padded or clipped source measure")\n'
                                                '        raw = artifact.source_bars[b.source_bar_ids[0]]\n'
                                                '        if (raw.numerator, raw.denominator) != '
                                                '(b.numerator, b.denominator):\n'
                                                '            raise ValueError("Pinned range has conflicting '
                                                'source/output meter")\n'
                                                '        dur = b.source_end_sec - b.source_start_sec\n'
                                                '        bar_events = []\n'
                                                '        for t, event in events_by_bar.get(raw.bar_id, ()):\n'
                                                '            if b.source_start_sec - 1e-9 <= t < '
                                                'b.source_end_sec - 1e-9:\n'
                                                '                bar_events.append(PinEvent(event.source_id, '
                                                'max(0.0, (t-b.source_start_sec)/dur),\n'
                                                '                                           '
                                                'event.drum_class))\n'
                                                '        templates.append(PinTemplate(dur, (b.numerator, '
                                                'b.denominator), tuple(bar_events)))\n'
                                                '    return tuple(templates)\n'
                                                '\n'
                                                '\n'
                                                'def _evidence(template, left, duration, flux, offset_sec):\n'
                                                '    total = np.zeros(np.broadcast_shapes(np.shape(left), '
                                                'np.shape(duration)), dtype=float)\n'
                                                '    if not template.events:\n'
                                                '        return total\n'
                                                '    weight_sum = 0.0\n'
                                                '    fps = float(flux["fps"])\n'
                                                '    for event in template.events:\n'
                                                '        weight = {"kick": 1.0, "snare": 1.2, "tom": 0.9, '
                                                '"crash": 2.5}[event.drum_class]\n'
                                                '        values = flux["low"] if event.drum_class == "kick" '
                                                'else flux["mid"]\n'
                                                '        # Interpolation avoids changing feature samples at '
                                                'rounding boundaries.\n'
                                                '        positions = (left + duration * event.fraction + '
                                                'offset_sec) * fps\n'
                                                '        indices = np.floor(positions).astype(np.int64)\n'
                                                '        valid = (positions >= 0) & (positions <= '
                                                'len(values)-1)\n'
                                                '        lo = np.clip(indices, 0, len(values)-1)\n'
                                                '        hi = np.minimum(lo+1, len(values)-1)\n'
                                                '        alpha = positions-indices\n'
                                                '        total += weight * np.where(valid, '
                                                'values[lo]*(1-alpha) + values[hi]*alpha, 0.0)\n'
                                                '        weight_sum += weight\n'
                                                '    return total / weight_sum\n'
                                                '\n'
                                                '\n'
                                                'def solve_source_pins(barlines, start, end, templates, '
                                                'flux, *, offset_sec=0.0):\n'
                                                '    """Bounded offline search using stable source templates '
                                                'and exact endpoints.\n'
                                                '\n'
                                                '    Same two-band evidence as legacy, not an independent '
                                                'confidence metric.\n'
                                                '    A candidate must improve observed evidence and stay '
                                                'within rate bounds;\n'
                                                '    silent spans provide no evidence. Returns original grid '
                                                'when unsupported.\n'
                                                '    """\n'
                                                '    out = list(barlines)\n'
                                                '    if not (0 <= start < end < len(out) and end-start >= 2\n'
                                                '            and len(templates) == end-start\n'
                                                '            and all(isfinite(t) and t >= 0 for t in out)\n'
                                                '            and all(b > a for a, b in zip(out, out[1:])) '
                                                'and isfinite(offset_sec)):\n'
                                                '        raise ValueError("Invalid pinned timing range")\n'
                                                '    if len(templates) > 128:\n'
                                                '        raise ValueError("Source-aware pin repair supports '
                                                'up to 128 measures per selection")\n'
                                                '    if not flux or sum(len(t.events) for t in templates) < '
                                                '2:\n'
                                                '        return out\n'
                                                '    fps = float(flux["fps"])\n'
                                                '    if not isfinite(fps) or fps <= 0 or any(\n'
                                                '        len(flux[k]) < 2 or not np.isfinite(flux[k]).all() '
                                                'for k in ("low", "mid")\n'
                                                '    ):\n'
                                                '        return out\n'
                                                '    old = np.asarray(out[start:end+1], dtype=float)\n'
                                                '    nominal = np.asarray([t.source_duration for t in '
                                                'templates], dtype=float)\n'
                                                '    rate = (old[-1]-old[0])/nominal.sum()\n'
                                                '    if not 0.45 <= rate <= 2.2:\n'
                                                '        return out\n'
                                                '    center = old[0] + np.r_[0.0, np.cumsum(nominal)] * '
                                                'rate\n'
                                                '    center[-1] = old[-1]\n'
                                                '    width = min(3.0, max(0.60, 0.04 * (old[-1]-old[0])))\n'
                                                '    prev_times = np.array([old[0]])\n'
                                                '    prev_rates = np.array([rate])\n'
                                                '    costs = np.array([0.0])\n'
                                                '    paths = [(float(old[0]),)]\n'
                                                '    for i, template in enumerate(templates):\n'
                                                '        if i == len(templates)-1:\n'
                                                '            targets = np.array([old[-1]])  # hard right pin '
                                                'in the objective\n'
                                                '        else:\n'
                                                '            offsets = np.arange(-int(width*100), '
                                                'int(width*100)+1) * 0.01\n'
                                                '            targets = np.unique(np.r_[center[i+1]+offsets, '
                                                'old[i+1]])\n'
                                                '            targets = targets[(targets > old[0]) & (targets '
                                                '< old[-1])]\n'
                                                '        if not len(targets):\n'
                                                '            return out\n'
                                                '        duration = targets[None, :] - prev_times[:, None]\n'
                                                '        local = duration / nominal[i]\n'
                                                '        n, d = template.meter\n'
                                                '        valid = ((local >= max(0.45, rate*0.65)) & (local '
                                                '<= min(2.2, rate*1.45))\n'
                                                '                 & (duration > max(0.15, 240*n/(d*500))) & '
                                                '(duration < 240*n/(d*20)))\n'
                                                '        if not valid.any():\n'
                                                '            return out\n'
                                                '        safe_duration = np.where(valid, duration, 0.0)\n'
                                                '        support = _evidence(template, prev_times[:, None], '
                                                'safe_duration, flux, offset_sec)\n'
                                                '        step_cost = (costs[:, None] - 3.5*support + '
                                                '2.0*(local-rate)**2\n'
                                                '                     + 12.0*(local-prev_rates[:, '
                                                'None])**2)\n'
                                                '        step_cost[~valid] = np.inf\n'
                                                '        parent = np.argmin(step_cost, axis=0)\n'
                                                '        best = step_cost[parent, np.arange(len(targets))]\n'
                                                '        # Keep a bounded set of time candidates. T3 will '
                                                'expand rate hypotheses.\n'
                                                '        choice = np.argsort(best, kind="stable")[:48]\n'
                                                '        choice = choice[np.isfinite(best[choice])]\n'
                                                '        if not len(choice):\n'
                                                '            return out\n'
                                                '        paths = [paths[parent[j]] + (float(targets[j]),) '
                                                'for j in choice]\n'
                                                '        prev_rates = local[parent[choice], choice]\n'
                                                '        prev_times = targets[choice]\n'
                                                '        costs = best[choice]\n'
                                                '    solved = np.array(paths[int(np.argmin(costs))])\n'
                                                '    # Relative evidence comparison, not ground truth. No '
                                                'changes on ties.\n'
                                                '    def score(edges):\n'
                                                '        return sum(float(_evidence(t, edges[i], '
                                                'edges[i+1]-edges[i], flux, offset_sec))\n'
                                                '                   for i, t in enumerate(templates) if '
                                                't.events)\n'
                                                '    support_count = sum(bool(t.events) for t in templates)\n'
                                                '    if score(solved) <= score(old) + 0.01*support_count:\n'
                                                '        return out\n'
                                                '    for k in range(1, len(solved)-1):\n'
                                                '        out[start+k] = round(float(solved[k]), 4)\n'
                                                '    for i, template in enumerate(templates):\n'
                                                '        dur = out[start+i+1]-out[start+i]\n'
                                                '        n,d = template.meter\n'
                                                '        if dur <= 0.15 or not 20 < 240*n/(d*dur) < 500:\n'
                                                '            return list(barlines)\n'
                                                '    return out\n',
 'tests/test_alignment_source_pins.py': 'from dataclasses import dataclass\n'
                                        'from types import SimpleNamespace as NS\n'
                                        'import unittest\n'
                                        '\n'
                                        'import numpy as np\n'
                                        '\n'
                                        'from taikolab.ingest.alignment.artifact import capture_artifact\n'
                                        'from taikolab.ingest.alignment.pin_repair import (\n'
                                        '    build_pin_templates, solve_source_pins, verify_pin_grid,\n'
                                        ')\n'
                                        'from taikolab.ingest.alignment.score_map import build_score_map\n'
                                        '\n'
                                        '\n'
                                        'DRUM_MAP = {36:"kick", 38:"snare"}\n'
                                        '\n'
                                        '\n'
                                        'def fixture():\n'
                                        '    positions = [(480,36),(1440,38),(2160,36),(2400,38),(2640,36),\n'
                                        '                 (2880,38),(3120,36),(3360,38)]\n'
                                        '    messages, previous = [], 0\n'
                                        '    for tick, pitch in positions:\n'
                                        '        messages.append(NS(type="note_on", time=tick-previous, '
                                        'channel=9, note=pitch, velocity=90))\n'
                                        '        previous = tick\n'
                                        '    messages.append(NS(type="end_of_track", time=5760-previous))\n'
                                        '    score = '
                                        'build_score_map(NS(type=1,ticks_per_beat=480,tracks=[messages]),source_sha256="a"*64)\n'
                                        '    return capture_artifact(\n'
                                        '        '
                                        'score=score,track_names=["Drums"],solver_bars=[(0,2,120,4,4),(2,4,120,4,4),(4,6,120,4,4)],\n'
                                        '        '
                                        'warped_bars=[(0,2,120,4,4,0,2),(2,4,120,4,4,2,2),(4,6,120,4,4,4,2)],\n'
                                        '        kept_indices=[0,1,2],score_knots=[0,6],audio_knots=[0,6],\n'
                                        '        '
                                        'reference_duration=6,solver="manual-offset",ingest_mode="cpu_hpss",\n'
                                        '        '
                                        'alignment_id="case",analysis_bytes=b"{}",audio_sha256="b"*64,input_audio_sha256="c"*64,\n'
                                        '    )\n'
                                        '\n'
                                        '\n'
                                        '@dataclass\n'
                                        'class Slot:\n'
                                        '    measure_idx: int\n'
                                        '    start_sec: float\n'
                                        '    end_sec: float\n'
                                        '    numerator: int = 4\n'
                                        '    denominator: int = 4\n'
                                        '\n'
                                        '\n'
                                        'class SourcePinsTests(unittest.TestCase):\n'
                                        '    def test_uneven_counts_offbeat_first_hit_and_silent_bar(self):\n'
                                        '        t = build_pin_templates(fixture(),0,3,DRUM_MAP,())\n'
                                        '        self.assertEqual([len(x.events) for x in t],[2,6,0])\n'
                                        '        self.assertEqual([x.fraction for x in '
                                        't[0].events],[0.25,0.75])\n'
                                        '        self.assertEqual(t[1].events[0].fraction,0.125)\n'
                                        '        self.assertEqual(len({e.source_id for bar in t for e in '
                                        'bar.events}),8)\n'
                                        '\n'
                                        '    def '
                                        'test_grid_gate_ignores_dragged_edges_but_rejects_topology(self):\n'
                                        '        a = fixture()\n'
                                        '        slots = [Slot(0,0,2),Slot(1,2,4),Slot(2,4,6)]\n'
                                        '        verify_pin_grid(a,slots,[(4,4)]*3,3,0,2)\n'
                                        '        with self.assertRaises(ValueError):\n'
                                        '            '
                                        'verify_pin_grid(a,[Slot(0,0,1),Slot(1,1,4),slots[2]],[(4,4)]*3,3,0,2)\n'
                                        '        with self.assertRaises(ValueError):\n'
                                        '            verify_pin_grid(a,slots,[(4,4),(3,4),(4,4)],3,0,2)\n'
                                        '\n'
                                        '    def test_clipped_or_ambiguous_span_is_refused(self):\n'
                                        '        a=fixture()\n'
                                        '        '
                                        'b=a.output_bars[0].model_copy(update={"audio_start_sec":0.05})\n'
                                        '        '
                                        'altered=a.model_copy(update={"output_bars":(b,*a.output_bars[1:])})\n'
                                        '        with self.assertRaisesRegex(ValueError,"clipped"):\n'
                                        '            build_pin_templates(altered,0,2,DRUM_MAP,())\n'
                                        '\n'
                                        '    def test_synthetic_local_drift_exact_pins_and_offset(self):\n'
                                        '        templates=build_pin_templates(fixture(),0,2,DRUM_MAP,())\n'
                                        '        fps=200\n'
                                        '        flux={"fps":fps,"low":np.zeros(1500),"mid":np.zeros(1500)}\n'
                                        '        true=[0.0,1.7,4.0]\n'
                                        '        offset=0.125\n'
                                        '        for i,t in enumerate(templates):\n'
                                        '            for e in t.events:\n'
                                        '                '
                                        'position=(true[i]+(true[i+1]-true[i])*e.fraction+offset)*fps\n'
                                        '                arr=flux["low" if e.drum_class=="kick" else "mid"]\n'
                                        '                arr[:] += '
                                        'np.exp(-0.5*((np.arange(len(arr))-position)/1.2)**2)\n'
                                        '        previous=[0.0,2.4,4.0,6.0]\n'
                                        '        '
                                        'result=solve_source_pins(previous,0,2,templates,flux,offset_sec=offset)\n'
                                        '        '
                                        'self.assertEqual([result[0],result[2],result[3]],[0.0,4.0,6.0])\n'
                                        '        self.assertLess(abs(result[1]-1.7),0.03)\n'
                                        '        self.assertEqual(previous,[0.0,2.4,4.0,6.0])\n'
                                        '        # Re-solving must still use the same original membership.\n'
                                        '        '
                                        'again=solve_source_pins(result,0,2,templates,flux,offset_sec=offset)\n'
                                        '        self.assertEqual(again,result)\n'
                                        '\n'
                                        '    def test_no_evidence_preserves_grid(self):\n'
                                        '        templates=build_pin_templates(fixture(),0,2,DRUM_MAP,())\n'
                                        '        previous=[0.0,2.3,4.0,6.0]\n'
                                        '        flux={"fps":200,"low":np.zeros(1500),"mid":np.zeros(1500)}\n'
                                        '        '
                                        'self.assertEqual(solve_source_pins(previous,0,2,templates,flux),previous)\n'
                                        '\n'
                                        '    def '
                                        'test_intra_bar_tempo_retained_as_score_time_fraction(self):\n'
                                        '        # The raw fraction is 3/4, but after a tempo change the '
                                        'note sits at 2/3 of score time.\n'
                                        '        msgs=[NS(type="set_tempo",time=0,tempo=500000),\n'
                                        '              NS(type="set_tempo",time=960,tempo=1000000),\n'
                                        '              '
                                        'NS(type="note_on",time=480,channel=9,note=36,velocity=90),\n'
                                        '              NS(type="end_of_track",time=480)]\n'
                                        '        '
                                        'score=build_score_map(NS(type=1,ticks_per_beat=480,tracks=[msgs]),source_sha256="d"*64)\n'
                                        '        '
                                        'a=capture_artifact(score=score,track_names=["Drums"],solver_bars=[(0,3,80,4,4)],\n'
                                        '            '
                                        'warped_bars=[(0,3,80,4,4,0,3)],kept_indices=[0],score_knots=[0,3],audio_knots=[0,3],\n'
                                        '            '
                                        'reference_duration=3,solver="manual-offset",ingest_mode="cpu_hpss",alignment_id="tempo",\n'
                                        '            '
                                        'analysis_bytes=b"{}",audio_sha256="b"*64,input_audio_sha256="c"*64)\n'
                                        '        self.assertEqual(a.source_events[0].bar_fraction,"3/4")\n'
                                        '        '
                                        'self.assertAlmostEqual(build_pin_templates(a,0,1,DRUM_MAP,())[0].events[0].fraction,2/3)\n',
 'tests/test_alignment_source_pins_api.py': '"""Pin route regression: source path, refused topology and '
                                            'explicit legacy path."""\n'
                                            'from hashlib import sha256\n'
                                            'import unittest\n'
                                            'from unittest.mock import patch\n'
                                            '\n'
                                            'from taikolab.schemas import BeatEvent, SongAnalysis, '
                                            'TempoRegion\n'
                                            'from test_alignment_source_pins import fixture\n'
                                            'from test_editor_naming_safety import TestEditorFiles as '
                                            '_Fixture\n'
                                            '\n'
                                            '\n'
                                            'class SourcePinsApiTests(unittest.TestCase):\n'
                                            '    setUp = _Fixture.setUp\n'
                                            '\n'
                                            '    def test_bound_artifact_routes_and_no_disk_writes(self):\n'
                                            '        analysis = SongAnalysis(\n'
                                            '            '
                                            'song_id=self.key,title=self.title,audio_path="audio.wav",duration_sec=6,\n'
                                            '            alignment_id="case", '
                                            'beats=[BeatEvent(time_sec=i*0.5,is_downbeat=i%4==0)\n'
                                            '                                       for i in range(12)],\n'
                                            '            '
                                            'tempo_regions=[TempoRegion(start_sec=0,end_sec=6,bpm=120)],\n'
                                            '        )\n'
                                            '        analysis_path=self.folder/"analysis.json"\n'
                                            '        analysis_bytes=analysis.model_dump_json().encode()\n'
                                            '        analysis_path.write_bytes(analysis_bytes)\n'
                                            '        mix=(self.folder/"audio.wav").read_bytes()\n'
                                            '        artifact=fixture().model_copy(update={\n'
                                            '            '
                                            '"analysis_sha256":sha256(analysis_bytes).hexdigest(),\n'
                                            '            "audio_sha256":sha256(mix).hexdigest(),\n'
                                            '        })\n'
                                            '        sidecar=self.folder/"alignment.json"\n'
                                            '        sidecar_bytes=artifact.model_dump_json().encode()\n'
                                            '        sidecar.write_bytes(sidecar_bytes)\n'
                                            '        self.ov.barline_times=[0,2.4,4,6]\n'
                                            '        '
                                            'payload=dict(barline_times=[0,2.4,4,6],start_bar=0,end_bar=2,\n'
                                            '                     '
                                            'overrides=self.ov.model_dump(),meters=[[4,4]]*3)\n'
                                            '        url=f"/api/songs/{self.key}/grid/sync-between-pins"\n'
                                            '        with '
                                            'patch("taikolab.ingest.tab_sync.sync_source_barlines_between_pins",\n'
                                            '                   return_value=[0,1.7,4,6]) as source, \\\n'
                                            '             '
                                            'patch("taikolab.ingest.tab_sync.sync_barlines_between_pins",\n'
                                            '                   return_value=[0,2.4,4,6]) as legacy:\n'
                                            '            result=self.client.post(url,json=payload)\n'
                                            '            '
                                            'self.assertEqual(result.status_code,200,result.text)\n'
                                            '            '
                                            'self.assertEqual(result.json()["alignment_mode"],"source")\n'
                                            '            self.assertTrue(result.json()["changed"])\n'
                                            '            templates=source.call_args.args[3]\n'
                                            '            self.assertEqual([len(t.events) for t in '
                                            'templates],[2,6])\n'
                                            '            legacy.assert_not_called()\n'
                                            '            wrong=dict(payload,meters=[[4,4],[3,4],[4,4]])\n'
                                            '            result=self.client.post(url,json=wrong)\n'
                                            '            '
                                            'self.assertEqual(result.status_code,422,result.text)\n'
                                            '            source.assert_called_once()\n'
                                            '            legacy.assert_not_called()\n'
                                            '            '
                                            'self.assertEqual(analysis_path.read_bytes(),analysis_bytes)\n'
                                            '            '
                                            'self.assertEqual(sidecar.read_bytes(),sidecar_bytes)\n'
                                            '            sidecar.unlink()\n'
                                            '            result=self.client.post(url,json=payload)\n'
                                            '            '
                                            'self.assertEqual(result.status_code,200,result.text)\n'
                                            '            '
                                            'self.assertEqual(result.json()["alignment_mode"],"legacy")\n'
                                            '            self.assertFalse(result.json()["changed"])\n'
                                            '            legacy.assert_called_once()\n'
                                            '\n'
                                            '\n'
                                            'del _Fixture\n'}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, encoding="utf-8").stdout.strip()


def canonical(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def blob_sha(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def checked_path(root: Path, relative: str) -> Path:
    path = root / relative
    if not path.resolve().is_relative_to(root):
        raise RuntimeError(f"Unsafe path: {relative}")
    for parent in [path, *path.parents]:
        if parent == root:
            break
        if parent.is_symlink():
            raise RuntimeError(f"Refusing symlink: {parent}")
    return path


def atomic_replace(path: Path, contents: bytes) -> None:
    fd, name = tempfile.mkstemp(prefix=".taikolab-t22-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(contents)
        shutil.copymode(path, name)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def apply(check_only: bool) -> None:
    root = Path.cwd().resolve()
    if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        raise RuntimeError("Run from the TaikoLab repository root")
    if git("branch", "--show-current") != BRANCH:
        raise RuntimeError(f"Switch to {BRANCH} first")
    for relative, expected in GUARDS.items():
        source = checked_path(root, relative)
        if not source.is_file() or blob_sha(canonical(source.read_bytes())) != expected:
            raise RuntimeError(f"Source checkpoint mismatch: {relative}; no changes made")

    new_files: dict[Path, bytes] = {}
    changed_files: dict[Path, tuple[bytes, bytes]] = {}
    for relative, (old_sha, new_sha, edits) in REPLACEMENTS.items():
        path = checked_path(root, relative)
        original = path.read_bytes()
        norm = canonical(original)
        seen = blob_sha(norm)
        if seen == new_sha:
            continue
        if seen != old_sha:
            raise RuntimeError(f"Unexpected source version: {relative}; no changes made")
        lines = norm.decode("utf-8").splitlines(keepends=True)
        for start, end, before, after in reversed(edits):
            if "".join(lines[start:end]) != before:
                raise RuntimeError(f"Patch landmark mismatch: {relative}")
            lines[start:end] = after.splitlines(keepends=True)
        replacement = "".join(lines)
        payload = replacement.encode("utf-8")
        if blob_sha(payload) != new_sha:
            raise RuntimeError(f"Generated replacement hash mismatch: {relative}")
        if path.suffix == ".py":
            compile(replacement, relative, "exec")
        if b"\r\n" in original:
            payload = payload.replace(b"\n", b"\r\n")
        changed_files[path] = (original, payload)

    for relative, content in NEW_FILES.items():
        path = checked_path(root, relative)
        payload = content.encode("utf-8")
        compile(content, relative, "exec")
        if path.exists():
            if not path.is_file() or canonical(path.read_bytes()) != payload:
                raise RuntimeError(f"Existing file differs: {relative}; no changes made")
        else:
            new_files[path] = payload

    if not changed_files and not new_files:
        print("T2.2b1 already applied; no changes made.")
        return
    print(f"Validated: {len(new_files)} new files, {len(changed_files)} updates")
    if check_only:
        print("Check only: no files changed.")
        return

    backup_base = checked_path(root, ".taikolab_patch_backup")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    backup = backup_base / f"T2_2b1-source-pins-{stamp}"
    backup.mkdir(parents=True, exist_ok=False)
    for path in changed_files:
        dest = backup / path.relative_to(root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
    manifest = {
        "branch": BRANCH,
        "head": git("rev-parse", "HEAD"),
        "new_files": [p.relative_to(root).as_posix() for p in new_files],
        "backed_up_files": [p.relative_to(root).as_posix() for p in changed_files],
    }
    (backup / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n",
                                          encoding="utf-8")
    created: list[Path] = []
    updated: list[Path] = []
    try:
        for path, payload in new_files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                created.append(path)
                stream.write(payload)
        for path, (original, payload) in changed_files.items():
            if path.read_bytes() != original:
                raise RuntimeError(f"File changed during application: {path}")
            atomic_replace(path, payload)
            updated.append(path)
        for path, payload in new_files.items():
            if path.read_bytes() != payload:
                raise RuntimeError(f"Post-write verification failed: {path}")
        for path, (_, payload) in changed_files.items():
            if path.read_bytes() != payload:
                raise RuntimeError(f"Post-write verification failed: {path}")
    except BaseException:
        for path in reversed(updated):
            atomic_replace(path, changed_files[path][0])
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
    print("T2.2b1 applied. Verified source-aware pin repair available on new MIDI imports.")
    print("Production import solver and legacy quantizer unchanged. No dependency changes.")
    print(f"Backup/manifest: {backup.relative_to(root)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate without writing")
    args = parser.parse_args()
    try:
        apply(args.check)
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"Patch stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
