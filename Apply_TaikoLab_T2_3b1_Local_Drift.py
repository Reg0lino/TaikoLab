"""T2.3b1: bounded class-aware local drift refinement. Run from TaikoLab root.
Usage: python Apply_TaikoLab_T2_3b1_Local_Drift.py [--dry-run]
No dependencies, network, song workspace writes or Git operations.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

EDITS = {'src/taikolab/ingest/tab_sync.py': [('        for diagnostic in intro_diagnostics:\n            print(f"[TaikoLab Alignment] {diagnostic}")\n\n    def warp(t: float) -> float:', '        for diagnostic in intro_diagnostics:\n            print(f"[TaikoLab Alignment] {diagnostic}")\n\n        # Small residual correction after structural/intro selection, before\n        # mapping events or publishing measure geometry. Manual offsets bypass.\n        from taikolab.ingest.alignment.local_refinement import polish_local_drift\n        protected_through = max(2, opening.prefix_index + 1 if opening is not None else 2)\n        polish = polish_local_drift(\n            knots_m, knots_a, bars, drums, real_drums, align_flux,\n            protected_through=protected_through,\n        )\n        if polish.changed and (opening is None or opening_valid(\n                polish.score_knots, polish.audio_knots, bars, opening)):\n            knots_m, knots_a = polish.score_knots, polish.audio_knots\n            summary = (f"Local drift polish: {len(polish.changed)} boundaries refined "\n                       f"(max {max(abs(d) for _,d in polish.changed)*1000:.0f}ms); "\n                       f"class-aware ±20ms matches {polish.before.hits20}->{polish.after.hits20}, "\n                       f"±35ms {polish.before.hits35}->{polish.after.hits35}.")\n        else:\n            reason = polish.reason if not polish.changed else "opening constraint rejected candidate"\n            summary = f"Local drift polish: unchanged ({reason})."\n        intro_diagnostics += (summary,)\n        print(f"[TaikoLab Alignment] {summary}")\n\n    def warp(t: float) -> float:'), ('    else:\n        print("[TaikoLab SyncAudit] All 4-bar phrases verified within +/-28ms!")', '    else:\n        print("[TaikoLab SyncAudit] Legacy nearest-hit audit found no flagged 4-bar windows; "\n              "not an independent alignment verification.")'), ('        _print_honest_sync_audit(warped_bars, warped_drums, real_drums, flux=align_flux)\n\n    beats: list[BeatEvent] = []', '        _print_honest_sync_audit(warped_bars, warped_drums, real_drums, flux=align_flux)\n        from taikolab.ingest.alignment.local_refinement import class_audit\n        for audit_line in class_audit(warped_drums, real_drums, warped_bars):\n            print(f"[TaikoLab SyncAudit] {audit_line}")\n\n    beats: list[BeatEvent] = []')]}
NEW = {'src/taikolab/ingest/alignment/local_refinement.py': '"""Bounded residual timing refinement, not a structural alignment solver.\n\nA candidate may adjust an internal boundary by at most 30 ms. Require\nclass-aware one-to-one improvement and independent flux improvement,\nretain exact anchors and reject global metric regression.\n"""\nfrom __future__ import annotations\n\nfrom dataclasses import dataclass\nfrom bisect import bisect_left, bisect_right\nimport numpy as np\n\nfrom .matching import TimedEvent, match_ordered\nfrom .intro_guard import _warp, _valid_knots\n\nCLASSES = ("kick", "snare")\n\n\n@dataclass(frozen=True)\nclass Evidence:\n    expected: int\n    actual: int\n    hits35: int\n    hits20: int\n    error_ms: float\n    p95_ms: float\n    class35: tuple[int, int]\n    class20: tuple[int, int]\n\n\ndef _events(hits):\n    return sorted((TimedEvent(float(h.time_sec),h.drum_class) for h in hits\n                   if h.drum_class in CLASSES),key=lambda h:h.time_sec)\n\n\ndef _evidence(expected, actual):\n    broad=match_ordered(expected,actual,.035)\n    tight=match_ordered(expected,actual,.020)\n    residuals=[abs(x.residual_sec)*1000 for x in broad.matches]\n    return Evidence(len(expected),len(actual),len(broad.matches),len(tight.matches),\n                    float(np.mean(residuals)) if residuals else float("inf"),\n                    float(np.percentile(residuals,95)) if residuals else float("inf"),\n                    tuple(sum(m.event_class==c for m in broad.matches) for c in CLASSES),\n                    tuple(sum(m.event_class==c for m in tight.matches) for c in CLASSES))\n\n\ndef _project(events,times):\n    return [TimedEvent(float(t),h.event_class) for h,t in zip(events,times)]\n\n\ndef _warp_events(events,m,a):\n    return _project(events,_warp([h.time_sec for h in events],m,a))\n\n\ndef _nonregress(new,old):\n    return (new.hits35>=old.hits35 and new.hits20>=old.hits20\n            and all(x>=y for x,y in zip(new.class35,old.class35))\n            and all(x>=y for x,y in zip(new.class20,old.class20)))\n\n\ndef _flux_quality(expected,flux):\n    """Mean class-band peak within ±10ms; outside audio receives no credit."""\n    fps=float(flux["fps"])\n    if not np.isfinite(fps) or fps<=0:\n        raise ValueError("Invalid flux frame rate")\n    values=[]\n    for c,band in zip(CLASSES,("low","mid")):\n        env=np.asarray(flux[band])\n        if not env.size:\n            raise ValueError("Empty flux")\n        times=np.array([h.time_sec for h in expected if h.event_class==c])\n        idx=np.round(times*fps).astype(int)\n        peak=np.zeros(len(idx))\n        for off in range(-max(1,round(.010*fps)),max(1,round(.010*fps))+1):\n            j=idx+off\n            valid=(j>=0)&(j<len(env))\n            peak[valid]=np.maximum(peak[valid],env[j[valid]])\n        values.extend(peak)\n    return float(np.mean(values)) if values else 0.0\n\n\n@dataclass(frozen=True)\nclass PolishResult:\n    score_knots: np.ndarray\n    audio_knots: np.ndarray\n    changed: tuple[tuple[int,float], ...]\n    before: Evidence | None\n    after: Evidence | None\n    reason: str\n\n\ndef polish_local_drift(m,a,bars,midi_hits,audio_hits,flux,*,protected_through=2):\n    """Evaluate two-bar hinge candidates on the selected warp.\n\n    No topology changes, no extra audio decode/ML, no leading/trailing\n    boundary changes. Protected boundary indices are inclusive.\n    """\n    m=np.asarray(m,dtype=float); a=np.asarray(a,dtype=float)\n    if len(bars)<5 or not _valid_knots(m,a):\n        return PolishResult(m,a,(),None,None,"insufficient valid geometry")\n    if flux is None:\n        return PolishResult(m,a,(),None,None,"no independent onset flux")\n    source=_events(midi_hits); actual=_events(audio_hits)\n    if len(source)<12 or len(actual)<10:\n        return PolishResult(m,a,(),None,None,"insufficient classified hits")\n    edges=np.array([b[0] for b in bars]+[bars[-1][1]],dtype=float)\n    if np.any(np.diff(edges)<=0) or any(abs(b[1]-c[0])>1e-6 for b,c in zip(bars,bars[1:])):\n        return PolishResult(m,a,(),None,None,"nonmonotonic source bars")\n    # Inserting existing piecewise-linear positions does not change the warp.\n    km=np.unique(np.concatenate((m,edges)))\n    ka=_warp(km,m,a)\n    st=np.array([h.time_sec for h in source])\n    at=[h.time_sec for h in actual]\n    es=_warp(edges,km,ka)\n    try:\n        before=_evidence(_warp_events(source,km,ka),actual)\n        candidates=[]\n        # The last two source boundaries are protected, including the outro.\n        for i in range(max(1,protected_through+1),len(bars)-1):\n            lo,center,hi=edges[i-1:i+2]\n            if min(es[i]-es[i-1],es[i+1]-es[i])<.30:\n                continue\n            s0,s1=np.searchsorted(st,[lo,hi],side="left")\n            subset=source[s0:s1]\n            if len(subset)<8:\n                continue\n            times=st[s0:s1]\n            projected=_warp(times,km,ka)\n            # Compare the same observed events for all candidates.\n            r0=bisect_left(at,es[i-1]-.070)\n            r1=bisect_right(at,es[i+1]+.070)\n            reference=actual[r0:r1]\n            baseline_events=_project(subset,projected)\n            baseline=_evidence(baseline_events,reference)\n            if baseline.hits35<max(5,int(.40*len(subset))):\n                continue\n            weight=np.where(times<=center,(times-lo)/(center-lo),(hi-times)/(hi-center))\n            baseline_flux=_flux_quality(baseline_events,flux)\n            if not np.isfinite(baseline_flux) or baseline_flux<.08:\n                continue\n            max_shift=min(.030,.035*(es[i]-es[i-1]),.035*(es[i+1]-es[i]))\n            local=[]\n            for delta in (-.030,-.020,-.010,.010,.020,.030):\n                if abs(delta)>max_shift+1e-9:\n                    continue\n                shifted=_project(subset,projected+delta*weight)\n                metric=_evidence(shifted,reference)\n                if not _nonregress(metric,baseline):\n                    continue\n                gain=metric.hits20-baseline.hits20\n                gain35=metric.hits35-baseline.hits35\n                # A better nearest-hit count alone is insufficient. Need\n                # tighter timing and a material reduction in residual.\n                improvement=baseline.error_ms-metric.error_ms\n                if not ((gain>=2 and improvement>=1.5)\n                        or (gain35>=2 and gain>=1 and improvement>=1.0)):\n                    continue\n                f=_flux_quality(shifted,flux)\n                if not np.isfinite(f) or f<baseline_flux+max(.005,.01*baseline_flux):\n                    continue\n                local.append((gain,gain35,improvement,f-baseline_flux,-abs(delta),delta))\n            if local:\n                candidates.append((max(local),i))\n        # Non-overlapping two-bar spans; best supported candidates first.\n        chosen=[]\n        for rank,i in sorted(candidates,reverse=True):\n            if any(abs(i-j)<2 for j,_ in chosen):\n                continue\n            chosen.append((i,rank[-1]))\n            if len(chosen)>=max(1,min(32,len(bars)//5)):\n                break\n        if not chosen:\n            return PolishResult(m,a,(),before,before,"no supported correction")\n        result=ka.copy()\n        for i,delta in chosen:\n            lo,center,hi=edges[i-1:i+2]\n            mask=(km>lo)&(km<hi)\n            t=km[mask]\n            w=np.where(t<=center,(t-lo)/(center-lo),(hi-t)/(hi-center))\n            result[mask]+=delta*w\n        if not _valid_knots(km,result):\n            return PolishResult(m,a,(),before,before,"candidate not monotonic")\n        after=_evidence(_warp_events(source,km,result),actual)\n        if (not _nonregress(after,before) or after.error_ms>before.error_ms+.1\n                or after.p95_ms>before.p95_ms+1.0):\n            return PolishResult(m,a,(),before,before,"global evidence rejected correction")\n        return PolishResult(km,result,tuple(sorted(chosen)),before,after,"accepted")\n    except (ValueError,KeyError,TypeError,IndexError,OverflowError):\n        return PolishResult(m,a,(),None,None,"invalid or over-budget matching evidence")\n\n\ndef class_audit(warped_hits,audio_hits,warped_bars):\n    """Report independent class-aware recall/precision and unreliable windows.\n    These assess detected transients, not independently annotated ground truth.\n    """\n    expected=_events(warped_hits); actual=_events(audio_hits)\n    if not expected or not actual:\n        return ("Class-aware audit: insufficient detected kick/snare evidence.",)\n    try:\n        e=_evidence(expected,actual)\n        text=(f"Class-aware one-to-one: {100*e.hits20/e.expected:.1f}% recall ±20ms, "\n              f"{100*e.hits35/e.expected:.1f}% recall ±35ms, "\n              f"{100*e.hits35/e.actual:.1f}% precision ±35ms; "\n              f"matched mean/p95 error {e.error_ms:.1f}/{e.p95_ms:.1f}ms "\n              f"({e.hits35}/{e.expected} MIDI, {e.actual} audio).")\n        counts = [sum(h.event_class==c for h in expected) for c in CLASSES]\n        obs_counts = [sum(h.event_class==c for h in actual) for c in CLASSES]\n        report=[text, "Per class ±35ms: "+", ".join(\n            f"{c} {matched}/{n} MIDI, {observed} detected"\n            for c,matched,n,observed in zip(CLASSES,e.class35,counts,obs_counts))]\n        et=[h.time_sec for h in expected]; at=[h.time_sec for h in actual]\n        low=[]; unknown=0\n        for i in range(0,len(warped_bars),4):\n            end=min(i+3,len(warped_bars)-1)\n            s=warped_bars[i][0]; t=warped_bars[end][1]\n            exp=expected[bisect_left(et,s):bisect_left(et,t)]\n            obs=actual[bisect_left(at,s-.035):bisect_right(at,t+.035)]\n            if len(exp)<6:\n                unknown+=1\n                continue\n            match=match_ordered(exp,obs,.035)\n            if len(match.matches)/len(exp)<.60:\n                low.append(f"{i+1}-{end+1} ({len(match.matches)}/{len(exp)})")\n        if low:\n            report.append("Low one-to-one coverage, output bars (1-based): "+", ".join(low[:10])\n                          +(f" (+{len(low)-10} more)" if len(low)>10 else ""))\n        if unknown:\n            report.append(f"{unknown} four-bar window(s) with insufficient MIDI drum evidence.")\n        return tuple(report)\n    except ValueError:\n        return ("Class-aware audit unavailable: invalid or over-budget match evidence.",)\n', 'tests/test_alignment_local_refinement.py': 'from types import SimpleNamespace as NS\nimport unittest\nimport numpy as np\n\nfrom taikolab.ingest.alignment.local_refinement import (\n    class_audit, polish_local_drift,\n)\n\n\ndef fixture(shift=.03,center=4):\n    m=np.arange(0,10.01,1)\n    bars=[(s,e,240,4,4) for s,e in zip(m,m[1:])]\n    midi=[NS(time_sec=float(s+d),drum_class=c) for s,e,*_ in bars\n          for d,c in [(0,"kick"),(.125,"snare"),(.25,"kick"),(.375,"snare"),\n                      (.5,"kick"),(.625,"snare"),(.75,"kick"),(.875,"snare")]]\n    real=[NS(time_sec=h.time_sec+shift*max(0,1-abs(h.time_sec-center)),\n             drum_class=h.drum_class) for h in midi]\n    fps=200\n    flux={"fps":fps,"low":np.zeros(2200),"mid":np.zeros(2200)}\n    for h in real:\n        k=round(h.time_sec*fps)\n        band="low" if h.drum_class=="kick" else "mid"\n        flux[band][k]=1\n        if k>0:\n            flux[band][k-1]=.60\n        flux[band][k+1]=.60\n    return m,bars,midi,real,flux\n\n\nclass LocalRefinementTests(unittest.TestCase):\n    def test_small_consistent_drift_corrected_with_anchors_unchanged(self):\n        m,bars,midi,real,flux=fixture()\n        r=polish_local_drift(m,m,bars,midi,real,flux,protected_through=2)\n        self.assertTrue(r.changed,r.reason)\n        self.assertIn((4,.03),r.changed)\n        self.assertGreater(r.after.hits20,r.before.hits20)\n        self.assertGreaterEqual(r.after.hits35,r.before.hits35)\n        np.testing.assert_allclose(r.audio_knots[:3],m[:3])\n        self.assertEqual(r.audio_knots[-1],m[-1])\n        self.assertTrue(np.all(np.diff(r.audio_knots)>0))\n\n    def test_correct_warp_unchanged(self):\n        m,bars,midi,real,flux=fixture(0)\n        r=polish_local_drift(m,m,bars,midi,real,flux)\n        self.assertFalse(r.changed)\n        np.testing.assert_array_equal(r.audio_knots,m)\n\n    def test_protected_opening_unchanged(self):\n        m,bars,midi,real,flux=fixture(.03,center=2)\n        r=polish_local_drift(m,m,bars,midi,real,flux,protected_through=3)\n        self.assertFalse(r.changed)\n        np.testing.assert_array_equal(r.audio_knots,m)\n\n    def test_no_independent_flux_no_correction(self):\n        m,bars,midi,real,flux=fixture()\n        self.assertFalse(polish_local_drift(m,m,bars,midi,real,None).changed)\n\n    def test_flux_disagrees_with_transcriber_reject(self):\n        m,bars,midi,real,_=fixture()\n        _,_,_,_,flux=fixture(0)\n        r=polish_local_drift(m,m,bars,midi,real,flux)\n        self.assertFalse(r.changed)\n\n    def test_class_audit_never_reuses_or_swaps_hits(self):\n        expected=[NS(time_sec=1,drum_class="kick"),NS(time_sec=1.01,drum_class="kick"),\n                  NS(time_sec=2,drum_class="snare")]\n        actual=[NS(time_sec=1.005,drum_class="kick"),NS(time_sec=2,drum_class="kick")]\n        a=class_audit(expected,actual,[(0,4,120,4,4,0,4)])\n        self.assertIn("1/3 MIDI",a[0])\n        self.assertIn("50.0% precision",a[0])\n'}
TODO_NOTE = '\n- [ ] T2.3b1: bounded local hinge polish after warp selection (max 30ms, no topology changes, protected intro/outro, exact class-aware matching and independent flux improvement, reject global regression). One-to-one 20/35ms recall/precision, class counts and low coverage; audio detection is not ground truth. Next: structural phase/version mismatch alternatives and independent benchmark.\n'

def normalized(data):
    return data.decode("utf-8-sig").replace("\r\n", "\n")

def encode_like(text, old):
    if old and b"\r\n" in old:
        text = text.replace("\n", "\r\n")
    return (b"\xef\xbb\xbf" if old and old.startswith(b"\xef\xbb\xbf") else b"") + text.encode("utf-8")

def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix="."+path.name+".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    root = Path.cwd()
    if not (root/"tests/test_alignment_opening_constraint.py").is_file():
        raise SystemExit("Run from TaikoLab root after T2.3a2.")
    plan = {}
    for name, pairs in EDITS.items():
        path = root/name
        previous = path.read_bytes()
        updated = normalized(previous)
        for before, after in pairs:
            if updated.count(after) == 1:
                continue
            if updated.count(before) != 1:
                raise SystemExit(f"Unexpected source at {name}: {before[:80]!r}. Nothing written.")
            updated = updated.replace(before, after, 1)
        if updated != normalized(previous):
            plan[path] = (previous, encode_like(updated, previous))
    for name, contents in NEW.items():
        path = root/name
        if path.exists():
            if normalized(path.read_bytes()) != contents:
                raise SystemExit(f"Refusing to overwrite different existing {name}. Nothing written.")
        else:
            plan[path] = (None, contents.encode("utf-8"))
    todo = root/"TODO.md"
    if todo.is_file():
        previous = todo.read_bytes()
        before = normalized(previous)
        if "T2.3b1: bounded local hinge polish" not in before:
            plan[todo] = (previous, encode_like(before.rstrip()+"\n"+TODO_NOTE, previous))
    for path, (_, data) in plan.items():
        if path.suffix == ".py":
            compile(normalized(data), str(path), "exec")
    if not plan:
        print("T2.3b1 already applied.")
        return
    print(f"Validated {len(plan)} file(s). No requirements or existing song files changed.")
    if args.dry_run:
        return
    backup = root/".taikolab_patch_backup"/("T2_3b1-local-drift-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    manifest = {}
    for path, (old, new) in plan.items():
        rel = path.relative_to(root)
        if old is not None:
            target = backup/"original"/rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(old)
        manifest[rel.as_posix()] = {"before": None if old is None else sha256(old).hexdigest(),
                                  "after": sha256(new).hexdigest()}
    backup.mkdir(parents=True, exist_ok=True)
    (backup/"manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    changed = []
    try:
        for path, (old,new) in plan.items():
            current = path.read_bytes() if path.exists() else None
            if current != old:
                raise RuntimeError(f"{path} changed during update")
            atomic(path, new)
            changed.append(path)
    except BaseException:
        for path in reversed(changed):
            old, new = plan[path]
            if path.exists() and path.read_bytes() == new:
                if old is None:
                    path.unlink()
                else:
                    atomic(path, old)
        raise
    print(f"T2.3b1 applied. Backup: {backup.relative_to(root)}")
    print("Run focused tests, then full pytest. Rebuild one regression song only when ready.")

if __name__ == "__main__":
    main()
