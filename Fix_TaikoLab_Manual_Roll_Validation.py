"""TaikoLab B.2: strict direct manual authoring, tolerant locked rebuild."""
import datetime
from pathlib import Path
import shutil
import subprocess
import sys

CHANGES = {'src/taikolab/arranger/difficulty.py': [('    difficulty: DifficultyLevel,\n'
                                          '    cfg: AppConfig,\n'
                                          '    overrides: SongOverrides | None = None,\n'
                                          '    base_slots: list[MeasureSlot] | None = None,\n'
                                          '    rule_difficulty: DifficultyLevel | None = None,\n'
                                          ') -> ChartDifficulty:\n'
                                          '    effective_rule_diff = rule_difficulty or difficulty\n'
                                          '    source_slots = base_slots if base_slots is not None else slots\n'
                                          '    warped = _slots_differ(source_slots, slots)\n'
                                          '\n',
                                          '    difficulty: DifficultyLevel,\n'
                                          '    cfg: AppConfig,\n'
                                          '    overrides: SongOverrides | None = None,\n'
                                          '    base_slots: list[MeasureSlot] | None = None,\n'
                                          '    rule_difficulty: DifficultyLevel | None = None,\n'
                                          '    *,\n'
                                          '    repair_manual_rolls: bool = False,\n'
                                          ') -> ChartDifficulty:\n'
                                          '    effective_rule_diff = rule_difficulty or difficulty\n'
                                          '    source_slots = base_slots if base_slots is not None else slots\n'
                                          '    warped = _slots_differ(source_slots, slots)\n'
                                          '\n'),
                                         ('                flipped.append(_color_flip[n] if do_inv else n)\n'
                                          '            measure.notes = flipped\n'
                                          '        elif plan.invert_colors:\n'
                                          '            measure.notes = [_color_flip.get(n, n) for n in measure.notes]\n'
                                          '\n'
                                          '    if overrides and overrides.note_edits:\n'
                                          '        prefix = f"{difficulty}:"\n'
                                          '        valid_codes = {n.value for n in TaikoNote}\n'
                                          '        base_lengths = [len(measure.notes) for measure in measures]\n'
                                          '        base_edits: list[tuple[int, int, int]] = []\n',
                                          '                flipped.append(_color_flip[n] if do_inv else n)\n'
                                          '            measure.notes = flipped\n'
                                          '        elif plan.invert_colors:\n'
                                          '            measure.notes = [_color_flip.get(n, n) for n in measure.notes]\n'
                                          '\n'
                                          '    # First clean generated markers, before any intentional manual '
                                          'placements.\n'
                                          '    prune_invalid_rolls(measures)\n'
                                          '    manual_roll_codes = {\n'
                                          '        TaikoNote.DRUMROLL.value, TaikoNote.BIG_DRUMROLL.value,\n'
                                          '        TaikoNote.BALLOON.value, TaikoNote.KUSUDAMA.value, '
                                          'TaikoNote.END.value,\n'
                                          '    }\n'
                                          '    applied_manual_roll_marker = False\n'
                                          '    if overrides and overrides.note_edits:\n'
                                          '        prefix = f"{difficulty}:"\n'
                                          '        valid_codes = {n.value for n in TaikoNote}\n'
                                          '        base_lengths = [len(measure.notes) for measure in measures]\n'
                                          '        base_edits: list[tuple[int, int, int]] = []\n'),
                                         ('        for m_idx, s_idx, code in base_edits:\n'
                                          '            cur_len = len(measures[m_idx].notes)\n'
                                          '            base_len = base_lengths[m_idx]\n'
                                          '            target_slot = s_idx * (cur_len // base_len)\n'
                                          '            measures[m_idx].notes[target_slot] = code\n'
                                          '\n'
                                          '        # Map off-grid deletion markers onto the final rendered grid. These '
                                          'markers\n'
                                          '        # only cancel matching manual placements below; they never erase '
                                          'original\n'
                                          '        # chart notes on their own.\n'
                                          '        off_grid_deletion_slots: set[tuple[int, int]] = set()\n',
                                          '        for m_idx, s_idx, code in base_edits:\n'
                                          '            cur_len = len(measures[m_idx].notes)\n'
                                          '            base_len = base_lengths[m_idx]\n'
                                          '            target_slot = s_idx * (cur_len // base_len)\n'
                                          '            measures[m_idx].notes[target_slot] = code\n'
                                          '            applied_manual_roll_marker |= code in manual_roll_codes\n'
                                          '\n'
                                          '        # Map off-grid deletion markers onto the final rendered grid. These '
                                          'markers\n'
                                          '        # only cancel matching manual placements below; they never erase '
                                          'original\n'
                                          '        # chart notes on their own.\n'
                                          '        off_grid_deletion_slots: set[tuple[int, int]] = set()\n'),
                                         ('                raise ValueError(\n'
                                          '                    f"Manual note edit in measure {m_idx} quantizes onto an '
                                          'existing chart note "\n'
                                          '                    f"at slot {target_slot}"\n'
                                          '                )\n'
                                          '            measure.notes[target_slot] = code\n'
                                          '    # Manual placements and groove passes can invalidate one end of a '
                                          'roll.\n'
                                          '    # Drop the unusable roll, rather than rejecting the chart or erasing a '
                                          'hit.\n'
                                          '    prune_invalid_rolls(measures)\n'
                                          '    stars = estimate_star_rating(effective_rule_diff, measures)\n'
                                          '    if overrides and difficulty in overrides.difficulty_overrides:\n'
                                          '        ov_star = overrides.difficulty_overrides[difficulty].star_rating\n'
                                          '        if ov_star is not None:\n'
                                          '            stars = ov_star\n',
                                          '                raise ValueError(\n'
                                          '                    f"Manual note edit in measure {m_idx} quantizes onto an '
                                          'existing chart note "\n'
                                          '                    f"at slot {target_slot}"\n'
                                          '                )\n'
                                          '            measure.notes[target_slot] = code\n'
                                          '            applied_manual_roll_marker |= code in manual_roll_codes\n'
                                          '\n'
                                          '    # Ordinary edits can leave a generated roll incomplete. Repair that '
                                          'damage.\n'
                                          '    # Locked rebuilds also tolerate old manual placements that no longer '
                                          'fit.\n'
                                          '    # Direct manual roll authoring, however, must retain its markers so '
                                          'the\n'
                                          '    # existing API validator can reject invalid input instead of discarding '
                                          'it.\n'
                                          '    if repair_manual_rolls or not applied_manual_roll_marker:\n'
                                          '        prune_invalid_rolls(measures)\n'
                                          '    stars = estimate_star_rating(effective_rule_diff, measures)\n'
                                          '    if overrides and difficulty in overrides.difficulty_overrides:\n'
                                          '        ov_star = overrides.difficulty_overrides[difficulty].star_rating\n'
                                          '        if ov_star is not None:\n'
                                          '            stars = ov_star\n')],
 'src/taikolab/arranger/chart_rebuild.py': [('            for k in ov.note_edits\n'
                                             '        ):\n'
                                             '            raise ValueError(f"{old.difficulty}: legacy slot edits '
                                             'cannot be safely reapplied. Use Replace manual edits or cancel.")\n'
                                             '        rebuilt = build_course(analysis, frozen, old.difficulty, cfg, '
                                             'ov,\n'
                                             '                               base_slots=base[:count],\n'
                                             '                               '
                                             'rule_difficulty=ov.course_sources.get(old.difficulty, old.difficulty))\n'
                                             '        if len(rebuilt.measures) != count:\n'
                                             '            raise ValueError("Rebuild changed the measure count.")\n'
                                             '        if [geometry(m) for m in rebuilt.measures] != [geometry(m) for m '
                                             'in old.measures]:\n'
                                             '            raise ValueError("Rebuild changed chart timing; result '
                                             'discarded.")\n'
                                             '        for previous, new in zip(old.measures, rebuilt.measures):\n',
                                             '            for k in ov.note_edits\n'
                                             '        ):\n'
                                             '            raise ValueError(f"{old.difficulty}: legacy slot edits '
                                             'cannot be safely reapplied. Use Replace manual edits or cancel.")\n'
                                             '        rebuilt = build_course(analysis, frozen, old.difficulty, cfg, '
                                             'ov,\n'
                                             '                               base_slots=base[:count],\n'
                                             '                               '
                                             'rule_difficulty=ov.course_sources.get(old.difficulty, old.difficulty),\n'
                                             '                               repair_manual_rolls=True)\n'
                                             '        if len(rebuilt.measures) != count:\n'
                                             '            raise ValueError("Rebuild changed the measure count.")\n'
                                             '        if [geometry(m) for m in rebuilt.measures] != [geometry(m) for m '
                                             'in old.measures]:\n'
                                             '            raise ValueError("Rebuild changed chart timing; result '
                                             'discarded.")\n'
                                             '        for previous, new in zip(old.measures, rebuilt.measures):\n')],
 'tests/test_sprint_b2_roll_integrity.py': [('        response = '
                                             'self.client.post(f"/api/songs/{self.key}/arrange?preview_only=true",\n'
                                             '                                    json=self.ov.model_dump())\n'
                                             '        self.assertEqual(response.status_code, 200, response.text)\n'
                                             '        '
                                             'self.assertEqual(response.json()["overrides"]["balloon_counts_by_course"]["oni"], '
                                             '[])\n'
                                             '\n'
                                             '    def '
                                             'test_rebuild_ignores_removed_start_and_saves_valid_snapshot(self):\n'
                                             '        self.setup_song(False)\n'
                                             '        self.ov.note_edits = {"oni:0:p0/1": 1}\n'
                                             '        self.ov.balloon_counts_by_course = {"oni": [21, 31]}\n'
                                             '        self.chart.courses[1].measures[0].notes = [7, 0, 8, 0, 0, 0, 0, '
                                             '0]\n',
                                             '        response = '
                                             'self.client.post(f"/api/songs/{self.key}/arrange?preview_only=true",\n'
                                             '                                    json=self.ov.model_dump())\n'
                                             '        self.assertEqual(response.status_code, 200, response.text)\n'
                                             '        '
                                             'self.assertEqual(response.json()["overrides"]["balloon_counts_by_course"]["oni"], '
                                             '[])\n'
                                             '\n'
                                             '    def '
                                             'test_direct_manual_roll_authoring_stays_strict_but_rebuild_can_repair(self):\n'
                                             '        from taikolab.arranger.engine import arrange_song\n'
                                             '        self.setup_song(False)\n'
                                             '        self.analysis.drum_hits = []\n'
                                             '        self.analysis_path.write_text(self.analysis.model_dump_json(), '
                                             'encoding="utf-8")\n'
                                             '        self.ov.fill_roll_density_by_course = {"oni": 0.0}\n'
                                             '        self.ov.balloon_counts_by_course = {"oni": [12]}\n'
                                             '        url = f"/api/songs/{self.key}/arrange?preview_only=true"\n'
                                             '\n'
                                             '        with patch("taikolab.ui.server.arrange_song", arrange_song):\n'
                                             '            self.ov.note_edits = {"oni:0:p1/16": 7}\n'
                                             '            response = self.client.post(url, json=self.ov.model_dump())\n'
                                             '            self.assertEqual(response.status_code, 422, response.text)\n'
                                             '            self.assertIn("unclosed roll", response.json()["detail"])\n'
                                             '\n'
                                             '            # A valid authored pair still survives a normal arrange.\n'
                                             '            self.ov.note_edits["oni:0:p3/16"] = 8\n'
                                             '            valid = self.client.post(url, json=self.ov.model_dump())\n'
                                             '            self.assertEqual(valid.status_code, 200, valid.text)\n'
                                             '            course = next(c for c in valid.json()["chart"]["courses"] if '
                                             'c["difficulty"] == "oni")\n'
                                             '            self.assertEqual(course["balloon_counts"], [12])\n'
                                             '            self.assertEqual([n for m in course["measures"] for n in '
                                             'm["notes"] if n in (7,8)], [7,8])\n'
                                             '\n'
                                             '            # Direct authoring must reject an explicitly orphaned end as '
                                             'well.\n'
                                             '            self.ov.note_edits = {"oni:0:p3/16": 8}\n'
                                             '            response = self.client.post(url, json=self.ov.model_dump())\n'
                                             '            self.assertEqual(response.status_code, 422, response.text)\n'
                                             '            self.assertIn("end marker without a roll", '
                                             'response.json()["detail"])\n'
                                             '\n'
                                             '        # Rebuilding an existing chart is a distinct, explicitly '
                                             'tolerant path.\n'
                                             '        rebuilt = self.request(difficulties=["oni"])\n'
                                             '        self.assertEqual(rebuilt.status_code, 200, rebuilt.text)\n'
                                             '        accepted = TaikoChart.model_validate(rebuilt.json()["chart"])\n'
                                             '        _validate_manual_rolls(accepted)\n'
                                             '        '
                                             'self.assertEqual(rebuilt.json()["overrides"]["balloon_counts_by_course"]["oni"], '
                                             '[])\n'
                                             '        self.assertFalse(any(n in (7,8) for m in '
                                             'accepted.courses[1].measures for n in m.notes))\n'
                                             '\n'
                                             '    def '
                                             'test_rebuild_ignores_removed_start_and_saves_valid_snapshot(self):\n'
                                             '        self.setup_song(False)\n'
                                             '        self.ov.note_edits = {"oni:0:p0/1": 1}\n'
                                             '        self.ov.balloon_counts_by_course = {"oni": [21, 31]}\n'
                                             '        self.chart.courses[1].measures[0].notes = [7, 0, 8, 0, 0, 0, 0, '
                                             '0]\n')]}

def apply_changes():
    branch = subprocess.check_output(["git", "branch", "--show-current"], text=True).strip()
    if branch != "feat/chart-builder-rebuild":
        sys.exit(f"Current branch {branch!r}. Expected feat/chart-builder-rebuild. No changes made.")
    if not Path("tests/test_sprint_b2_roll_integrity.py").is_file():
        sys.exit("Apply the B.2 roll-integrity patch first. No changes made.")
    pending = {}
    for name, edits in CHANGES.items():
        path = Path(name)
        if path.is_symlink() or not path.resolve().is_relative_to(Path.cwd().resolve()):
            sys.exit(f"Unexpected path: {path}")
        original = path.read_bytes() if path.exists() else None
        old = (original or b"").decode("utf-8-sig").replace("\r\n", "\n")
        if name.endswith("styles.css"):
            old = old.rstrip() + "\n"
        if isinstance(edits, str):
            if original is not None and old != edits:
                sys.exit(f"Existing custom file: {name}. No changes made.")
            new = edits
        else:
            new = old
            for a,b in edits:
                if b in new:
                    continue
                if new.count(a) != 1:
                    sys.exit(f"Unexpected source in {name} near {a[:100]!r}. No changes made.")
                new = new.replace(a,b,1)
        if new == old:
            continue
        if path.suffix == ".py":
            compile(new, name, "exec")
        if original and b"\r\n" in original:
            new = new.replace("\n", "\r\n")
        encoding = "utf-8-sig" if original and original.startswith(b"\xef\xbb\xbf") else "utf-8"
        pending[path] = (original,new.encode(encoding))
    if not pending:
        print("Already applied.")
        return
    folder = Path(".taikolab_patch_backup") / datetime.datetime.now().strftime("sprint-b2-manual-roll-validation-%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    for path,(original,data) in pending.items():
        if original is not None:
            (folder/path).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,folder/path)
    (folder/"added_files.txt").write_text("\n".join(str(p) for p,(o,_) in pending.items() if o is None),encoding="utf-8")
    print("Backup:", folder, flush=True)
    written = []
    try:
        for path,(original,data) in pending.items():
            if (path.read_bytes() if path.exists() else None) != original:
                sys.exit(f"Changed while patching: {path}")
            written.append(path)
            path.write_bytes(data)
        if shutil.which("node"):
            for script in ["app.js"]:
                subprocess.run(["node","--check","src/taikolab/ui/static/"+script],check=True)
    except BaseException:
        for path in written:
            if pending[path][0] is None:
                path.unlink(missing_ok=True)
            else:
                shutil.copy2(folder/path,path)
        raise
    print("Applied changes to",len(pending),"files.",flush=True)


if __name__ == "__main__":
    apply_changes()
    for args in [["tests/test_sprint_b2_roll_integrity.py", "tests/test_ui_and_overrides.py", "tests/test_sprint_b2_preview.py", "tests/test_sprint_a_undo_and_prefs.py", "tests/test_sprint_b_chart_rebuild.py", "tests/test_sprint_a3_files.py",
                  "tests/test_editor_naming_safety.py", "tests/test_sprint_a2_tracking.py",
                  "tests/test_sprint_a_customizer.py", "tests/test_tail_trim.py"], []]:
        if subprocess.call([sys.executable, "-m", "pytest", "-q", *args]):
            sys.exit("Tests failed. Changes retained for review. Do not merge.")
    subprocess.run(["git", "diff", "--check"], check=True)
    subprocess.run(["git", "status", "--short"], check=True)
    print("Tests passed. Restart TaikoLab and retry the previously failing Chart Builder profile.")
