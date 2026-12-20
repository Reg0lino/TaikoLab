"""TaikoLab T1: capture the old cached-analysis grid before changing alignment.
Read-only for songs, drafts, exports and source media. Writes reports only.
Run from TaikoLab with its .venv. --self-test needs only the standard library.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
import subprocess
import sys
import time
import unittest
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace


def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def metrics(errors):
    if not errors:
        return {}
    values = sorted(abs(e) for e in errors)
    return dict(count=len(values), median_abs_ms=round(statistics.median(values), 2),
                p95_abs_ms=round(values[math.ceil(.95 * len(values)) - 1], 2),
                worst_abs_ms=round(values[-1], 2), median_signed_ms=round(statistics.median(errors), 2),
                over_35ms=sum(x > 35 for x in values), over_100ms=sum(x > 100 for x in values))


def grid(measures):
    if not measures:
        raise ValueError("empty grid")
    times, meters = [], []
    previous = None
    for i, m in enumerate(measures):
        if m.measure_idx != i or not finite(m.start_sec) or not finite(m.end_sec) or m.end_sec <= m.start_sec:
            raise ValueError("invalid measure index or timing")
        if previous is not None and abs(m.start_sec - previous) > .002:
            raise ValueError("noncontiguous measures")
        times.append(float(m.start_sec))
        meters.append((m.numerator, m.denominator))
        previous = float(m.end_sec)
    times.append(previous)
    if any(b <= a for a,b in zip(times, times[1:])):
        raise ValueError("nonmonotonic boundaries")
    return times, meters


def compatible(base, ref):
    if len(base[0]) != len(ref[0]):
        return "different measure counts (trim, pickup or structural change)"
    if base[1] != ref[1]:
        return "different meter sequence"
    return ""


def read_anchors(path):
    found = defaultdict(dict)
    if path:
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                value = (row.get("trusted_audio_time_sec") or "").strip()
                if not value:
                    continue
                song, idx, t = row["song_id"], int(row["boundary_index"]), float(value)
                if idx < 0 or not finite(t) or t < 0 or idx in found[song]:
                    raise ValueError(f"Invalid/duplicate trusted anchor: {song} / {idx}")
                found[song][idx] = (t, row.get("analysis_sha256", ""))
    return found


def write_csv(path, rows, fields):
    with path.open("x", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def run(args):
    repo = Path.cwd()
    if not (repo / "src/taikolab").is_dir():
        raise SystemExit("Run from the TaikoLab repository root.")
    sys.path.insert(0, str(repo / "src"))
    from taikolab.config import load_config
    from taikolab.schemas import SongAnalysis, SongOverrides, SavedProject
    from taikolab.arranger.quantizer import build_measure_slots

    cfg = load_config(root_dir=repo)
    ws = Path(args.workspace or cfg.settings.workspace_dir)
    if not ws.is_absolute():
        ws = cfg.root_dir / ws
    ws = ws.resolve()
    if not ws.is_dir():
        raise SystemExit(f"Workspace missing: {ws}")
    anchors = read_anchors(args.anchors)
    selected = set(args.song or [])
    stamp = datetime.now().strftime("baseline-%Y%m%d-%H%M%S-%f")
    out = Path(args.output or repo / "alignment_benchmarks" / stamp).resolve()
    if out == ws or out.is_relative_to(ws):
        raise SystemExit("Report directory must be outside the workspace.")
    # Refuse reports within game folders as well.
    sim = cfg.settings.opentaiko_songs_dir
    if sim and out.is_relative_to(Path(sim).resolve()):
        raise SystemExit("Report directory must be outside the simulator Songs directory.")
    out.mkdir(parents=True, exist_ok=False)
    issues, rows, details, review = [], [], [], []
    drafts = defaultdict(list)
    for p in sorted((ws / "saved_projects").glob("*.taikolab.json")):
        try:
            project = SavedProject.model_validate_json(p.read_bytes())
            if project.mode == "song" and project.song_id:
                drafts[project.song_id].append((p.name, project))
        except Exception as exc:
            issues.append(f"Unreadable draft {p.name}: {exc}")
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = None
    snapshot = {"version": 1, "created_at": datetime.now().isoformat(timespec="seconds"),
                "git_commit": commit, "quantizer_sha256": sha((repo/"src/taikolab/arranger/quantizer.py").read_bytes()),
                "songs": {}, "note": "Cached raw grid; draft differences are not independently verified errors."}
    seen = set()
    offset_default = cfg.settings.global_audio_offset_ms
    for folder in sorted(ws.iterdir(), key=lambda p:p.name.casefold()):
        path = folder / "analysis.json"
        if not folder.is_dir() or folder.is_symlink() or not path.is_file() or path.is_symlink() or folder.name.startswith("_"):
            continue
        if selected and folder.name not in selected:
            continue
        seen.add(folder.name)
        print("Auditing", folder.name, flush=True)
        try:
            raw = path.read_bytes()
            analysis = SongAnalysis.model_validate_json(raw)
            if analysis.song_id != folder.name:
                raise ValueError("analysis ID differs from folder")
            start = time.perf_counter()
            base = grid(build_measure_slots(analysis))
            elapsed = round(time.perf_counter()-start, 4)
            checksum = sha(raw)
            tab_hits = sum(h.source == "tab" for h in analysis.drum_hits)
            record = dict(title=analysis.title, artist=analysis.artist, duration_sec=analysis.duration_sec,
                          analysis_sha256=checksum, tab_hits=tab_hits, raw_grid_sec=base[0], meters=base[1],
                          grid_build_sec=elapsed, baseline_offset_ms=offset_default, comparisons=[])
            snapshot["songs"][folder.name] = record
            common = dict(song_id=folder.name, title=analysis.title, baseline_bars=len(base[1]), tab_hits=tab_hits)
            candidates = []
            ov_path = folder / "overrides.json"
            if ov_path.is_file():
                try:
                    candidates.append(("workspace overrides (reconstructed)", SongOverrides.model_validate_json(ov_path.read_bytes()), None))
                except Exception as exc:
                    issues.append(f"{folder.name}: unreadable overrides: {exc}")
            candidates += [(name, draft.overrides, draft.chart_snapshot) for name, draft in drafts.get(folder.name, [])]
            if not candidates:
                rows.append(dict(common, reference="", status="no saved reference"))
            for name, controls, chart in candidates:
                row = dict(common, reference=name)
                try:
                    if controls.song_id != folder.name:
                        raise ValueError("reference ID differs from analysis")
                    if chart is not None:
                        courses = [c for c in chart.courses if c.measures]
                        if not courses:
                            raise ValueError("draft has no measures")
                        course = next((c for c in courses if c.difficulty=="oni"), courses[0])
                        ref = grid(course.measures)
                        for c in courses:
                            other=grid(c.measures)
                            if compatible(ref,other) or any(abs(a-b)>.002 for a,b in zip(ref[0],other[0])):
                                raise ValueError("draft courses disagree on grid")
                        # Actual effective audio offset of this saved snapshot.
                        offset = (chart.offset_sec-ref[0][0])*1000
                    else:
                        if controls.trim_end_sec is not None:
                            raise ValueError("trimmed reference lacks exact chart snapshot")
                        ref = grid(build_measure_slots(analysis, controls))
                        offset = controls.global_offset_ms if controls.global_offset_ms is not None else offset_default
                    row.update(reference_bars=len(ref[1]), reference_offset_ms=round(offset,3))
                    reason = compatible(base, ref)
                    if reason:
                        raise ValueError(reason)
                    delta = [(b-a)*1000 for a,b in zip(base[0],ref[0])]
                    row.update(metrics(delta), status="draft proxy; not audio ground truth")
                    record["comparisons"].append(dict(reference=name, raw_grid_sec=ref[0], offset_ms=offset, metrics=metrics(delta)))
                    details.extend(dict(song_id=folder.name, reference=name, boundary_index=i,
                                        baseline_raw_sec=round(a,6), reference_raw_sec=round(b,6),
                                        reference_minus_baseline_ms=round((b-a)*1000,2))
                                   for i,(a,b) in enumerate(zip(base[0],ref[0])))
                except Exception as exc:
                    row["status"] = f"not comparable: {exc}"
                rows.append(row)
            trusted = anchors.get(folder.name, {})
            # Reject ambiguous anchors, out-of-range indices, and stale analysis.
            if any(i>=len(base[0]) or h!=checksum for i,(_,h) in trusted.items()):
                issues.append(f"{folder.name}: trusted anchors stale or invalid; skipped")
                trusted = {}
            ordered = sorted((i,t) for i,(t,_) in trusted.items())
            if any(b[1]<=a[1] for a,b in zip(ordered,ordered[1:])):
                issues.append(f"{folder.name}: nonmonotonic trusted anchors; skipped")
                trusted = {}
            if trusted:
                errors = [(base[0][i]+offset_default/1000-t)*1000 for i,(t,_) in trusted.items()]
                rows.append(dict(common, reference="explicit trusted audio anchors", status="baseline minus verified audio time", **metrics(errors)))
                record["trusted_anchors"] = {i:t for i,(t,_) in trusted.items()}
            for i in sorted(set(range(0,len(base[0]),args.every)) | {len(base[0])-1} | set(trusted)):
                review.append(dict(song_id=folder.name,boundary_index=i,analysis_sha256=checksum,
                                   baseline_audio_sec=round(base[0][i]+offset_default/1000,6),
                                   trusted_audio_time_sec=trusted.get(i,("", ""))[0]))
        except Exception as exc:
            issues.append(f"{folder.name}: {exc}")
    issues.extend(f"Selected song not found: {s}" for s in sorted(selected-seen))
    issues.extend(f"Trusted anchors not evaluated for: {s}" for s in sorted(set(anchors)-seen))
    write_csv(out/"summary.csv", rows, ["song_id","title","reference","status","baseline_bars","reference_bars","tab_hits",
              "reference_offset_ms","count","median_abs_ms","p95_abs_ms","worst_abs_ms","median_signed_ms","over_35ms","over_100ms"])
    write_csv(out/"barlines.csv", details, ["song_id","reference","boundary_index","baseline_raw_sec","reference_raw_sec","reference_minus_baseline_ms"])
    write_csv(out/"anchor_review.csv", review, ["song_id","boundary_index","analysis_sha256","baseline_audio_sec","trusted_audio_time_sec"])
    (out/"baseline.json").write_text(json.dumps(snapshot,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    lines = ["TaikoLab T1 alignment baseline", f"Songs audited: {len(snapshot['songs'])}",
             f"Git commit: {commit or 'unknown'}", "", "Largest raw-grid changes versus saved references (PROXIES):"]
    for row in sorted((r for r in rows if r["status"].startswith("draft proxy")),key=lambda r:r["p95_abs_ms"],reverse=True)[:20]:
        lines.append(f"{row['song_id']} | {row['reference']} | p95 {row['p95_abs_ms']} ms | worst {row['worst_abs_ms']} ms | >35 ms: {row['over_35ms']}")
    lines += ["", "Trusted audio comparisons:"] + [f"{r['song_id']} | {r['count']} checked | median {r['median_abs_ms']} ms | p95 {r['p95_abs_ms']} ms" for r in rows if r["reference"]=="explicit trusted audio anchors"]
    lines += ["", "No audio analysis, rebuild or export was performed.",
              "Default offset is current config, not historical. Proxy comparisons are raw grid only, not accuracy measurements.",
              "Matching counts and meter do not prove source measure identity. Structural mismatches are not scored.",
              "Anchor indices are zero-based; the final index is the final measure edge. Leave uncertain times blank.",
              "Grid build time is quantizer time only, not full alignment pipeline runtime.",
              "", "Issues:", *(issues or ["None"])]
    (out/"report.txt").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print("\n".join(lines[:8]), "\nReports:",out,flush=True)
    if not snapshot["songs"]:
        raise SystemExit("No auditable songs. See report.txt.")


class Tests(unittest.TestCase):
    def test_metrics(self):
        self.assertEqual(metrics([-10,20,100])["p95_abs_ms"],100)
        self.assertEqual(metrics([-10,20,100])["median_abs_ms"],20)
        self.assertEqual(metrics([]),{})
    def test_structure(self):
        self.assertTrue(compatible(([0,2],[(4,4)]),([0,1,2],[(4,4)]*2)))
        self.assertTrue(compatible(([0,2],[(4,4)]),([0,2],[(3,4)])))
        self.assertFalse(compatible(([0,2],[(4,4)]),([.1,2.1],[(4,4)])))
    def test_grid(self):
        a=SimpleNamespace(measure_idx=0,start_sec=0,end_sec=2,numerator=4,denominator=4)
        b=SimpleNamespace(measure_idx=1,start_sec=2,end_sec=4,numerator=4,denominator=4)
        self.assertEqual(grid([a,b]),([0,2,4],[(4,4),(4,4)]))
        b.start_sec=2.2
        with self.assertRaises(ValueError): grid([a,b])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workspace",type=Path)
    p.add_argument("--song",action="append",help="Song ID (repeatable); default all cached songs")
    p.add_argument("--output",type=Path,help="New report directory outside workspace and Songs")
    p.add_argument("--anchors",type=Path,help="Reviewed anchor_review.csv from same analysis snapshot")
    p.add_argument("--every",type=int,default=8,help="Suggested review anchor every N bars")
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    if args.self_test:
        unittest.main(argv=[sys.argv[0]])
    if args.every<1:
        p.error("--every must be positive")
    run(args)
