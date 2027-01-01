"""Native arrangement preview and selected-course tuning panel."""
from PySide6.QtCore import Qt,QThread,Signal,Slot,QEvent
from PySide6.QtGui import QPainter,QColor,QPen
from PySide6.QtWidgets import (
    QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QGroupBox,QLabel,QComboBox,
    QCheckBox,QPushButton,QSlider,QSpinBox,QMessageBox,QSplitter,QSizePolicy,QTabWidget,QApplication,QLineEdit,QAbstractSpinBox,QTextEdit,QPlainTextEdit,
)
from .preview_model import CourseTuning, PreviewSession, build_preview, PATTERN_FIELDS
from .audition import Audition
from .audition_model import audio_offset, bar_at, grid_at_fraction
from .print_model import section_bars, build_print_preview
from .print_dialog import PrintDialog
from .note_edit import snap_grid, snap_position
from .highway import HighwayPanel
from .editor_controls import ChoiceStrip,show_shortcuts


def _label(text,kind="muted"):
    label=QLabel(text);label.setObjectName(kind);label.setWordWrap(True);return label


class SliderOverride(QWidget):
    changed=Signal()
    def __init__(self,minimum,maximum,default,tooltip,parent=None):
        super().__init__(parent);self.default=default
        layout=QHBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.override=QCheckBox("Set");self.override.setToolTip("Enable to change this course-level control. Off keeps the existing setting.")
        self.slider=QSlider(Qt.Orientation.Horizontal);self.slider.setRange(minimum,maximum);self.slider.setValue(default)
        self.slider.setToolTip(tooltip)
        self.value_label=QLabel();self.value_label.setMinimumWidth(88)
        layout.addWidget(self.override);layout.addWidget(self.slider,1);layout.addWidget(self.value_label)
        self.override.toggled.connect(self._changed);self.slider.valueChanged.connect(self._changed);self._changed()
    def _changed(self,*_):
        self.slider.setEnabled(self.override.isChecked())
        self.value_label.setText(f"{self.slider.value()}%" if self.override.isChecked() else "Keep current")
        self.changed.emit()
    def reset(self,value=None):
        self.override.setChecked(False);self.slider.setValue(self.default if value is None else round(value));self._changed()
    def value(self):
        return self.slider.value() if self.override.isChecked() else None


class PreviewThread(QThread):
    completed=Signal(object)
    failed=Signal(str)
    def __init__(self,session,settings,course,tuning,keep,parent=None):
        super().__init__(parent)
        self.inputs=(session.context,session.chart,session.overrides,settings,course,tuning,keep)
    def run(self):
        try:self.completed.emit(build_preview(*self.inputs))
        except Exception as exc:self.failed.emit(str(exc))


class PrintThread(QThread):
    completed=Signal(object)
    failed=Signal(str)
    def __init__(self,session,request,parent=None):
        super().__init__(parent);self.inputs=(session.context,session.chart,session.overrides,request)
    def run(self):
        try:self.completed.emit(build_print_preview(*self.inputs))
        except Exception as exc:self.failed.emit(str(exc))


class PreviewPanel(QWidget):
    busyChanged=Signal(bool)
    accepted=Signal(object)
    status=Signal(str)
    saveRequested=Signal()
    def __init__(self,source_settings,parent=None,source_data=None):
        super().__init__(parent);self.source_settings=source_settings;self.source_data=source_data;self.session=None;self.worker=None;self._syncing=False;self._context_error="";self._starts=[];self._ends=[];self._audio_offset=0.;self._audio_ms=0
        root=QVBoxLayout(self);root.setContentsMargins(0,8,0,0);root.setSpacing(8)
        toolbar=QHBoxLayout();toolbar.addWidget(_label("Course"))
        self.course=ChoiceStrip();self.course.setToolTip("Choose an existing difficulty to regenerate. Other courses stay unchanged.");toolbar.addWidget(self.course)
        self.keep=QCheckBox("Keep manual edits");self.keep.setChecked(True)
        self.keep.setToolTip("Preserve saved fractional manual edits. Off explicitly replaces edits for the selected course in the preview.")
        toolbar.addWidget(self.keep);toolbar.addStretch()
        self.generate=QPushButton("Build locked preview");self.generate.setObjectName("primary")
        self.generate.setToolTip("Generate only the chosen course on the current locked chart grid, using the source inspector draft.")
        self.accept_button=QPushButton("Accept in session");self.accept_button.setToolTip("Adopt the candidate into the native session only. Does not save, publish or export.")
        self.discard_button=QPushButton("Discard session chart");self.discard_button.setToolTip("Restore the published baseline in the native session; the source draft is retained.")
        for b in (self.generate,self.accept_button,self.discard_button):toolbar.addWidget(b)
        self.inspector_button=QPushButton("Arrangement");self.inspector_button.setCheckable(True);self.inspector_button.setChecked(True);self.inspector_button.setToolTip("Show or hide the course arrangement inspector.");toolbar.addWidget(self.inspector_button)
        self.shortcuts=QPushButton("Shortcuts");self.shortcuts.setToolTip("Search the keyboard shortcuts currently available in the editor.");self.shortcuts.clicked.connect(lambda:show_shortcuts(self));toolbar.addWidget(self.shortcuts)
        root.addLayout(toolbar)
        self.audition=Audition(self);root.addWidget(self.audition)
        self.state=_label("Open a verified aligned workspace to begin.");root.addWidget(self.state)
        split=QSplitter(Qt.Orientation.Horizontal);root.addWidget(split,1)
        left=QWidget();ll=QVBoxLayout(left);ll.setContentsMargins(0,0,5,0)
        comparison=QGroupBox("Chart highway");cl=QVBoxLayout(comparison)
        nav=QHBoxLayout();nav.addWidget(_label("From bar"))
        self.first=QSpinBox();self.first.setRange(1,1);self.first.setToolTip("Scroll the chart preview to this one-based measure.");nav.addWidget(self.first)
        nav.addWidget(_label("Window"));self.window=QComboBox();self.window.addItems(["1","2","4","8","16"]);self.window.setCurrentText("4")
        self.window.setToolTip("Number of measures visible. Use 2 or 4 bars for detailed note editing.");nav.addWidget(self.window)
        for text,step in (("◀",-1),("▶",1)):
            b=QPushButton(text);b.setToolTip("Previous or next visible measure window.");b.clicked.connect(lambda checked=False,n=step:self.first.setValue(self.first.value()+n*int(self.window.currentText())));nav.addWidget(b)
        nav.addWidget(_label("Section"))
        section_row=nav
        self.section=QComboBox();self.section.setToolTip("Jump to saved section bars (whole-bar midpoint ownership). Does not change section rules.")
        self.section.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon);self.section.setMinimumContentsLength(18)
        section_row.addWidget(self.section,1);cl.addLayout(section_row)
        self.section.currentIndexChanged.connect(self._section_selected)
        editrow=QHBoxLayout();editrow.addWidget(_label("Tool"))
        self.edit_tool=ChoiceStrip()
        for name,code,color,key in (("Seek",None,"#d0d0d0","A"),("Don",1,"#ed5945","D"),("Ka",2,"#53aaff","K"),("Big Don",3,"#ed5945","⇧D"),("Big Ka",4,"#53aaff","⇧K"),("Erase",0,"#f0a6aa","E")):
            self.edit_tool.addItem(f"{name} [{key}]",code,color,f"{name} tool ({key}). Click the current chart while paused.")
        editrow.addWidget(self.edit_tool)
        self.edit_grid=QComboBox()
        for name,cells in (("Existing grid",None),("8th",2),("8th triplet",3),("16th",4),("16th triplet",6),("32nd",8),("32nd triplet",12),("64th",16)):self.edit_grid.addItem(name,cells)
        self.edit_grid.setToolTip("Snap note edits to the chosen subdivision; other existing hit positions stay exact.");editrow.addWidget(self.edit_grid)
        self.undo_button=QPushButton("Undo");self.undo_button.setToolTip("Undo the last accepted chart edit or rebuild; independent source draft is retained.")
        self.redo_button=QPushButton("Redo");self.redo_button.setToolTip("Redo the last undone session chart change.")
        self.reject_button=QPushButton("Reject preview");self.reject_button.setToolTip("Cancel only the pending candidate. Keep accepted session edits.")
        for b in (self.undo_button,self.redo_button,self.reject_button):editrow.addWidget(b)
        editrow.addStretch();root.insertLayout(root.indexOf(split),editrow)
        self.highway=HighwayPanel(self.audition,self);self.lane=self.highway.canvas;cl.addWidget(self.highway,1)
        self.lane.noteRequested.connect(self._edit_note)
        self.edit_tool.currentIndexChanged.connect(self._edit_mode);self.edit_grid.currentIndexChanged.connect(self._edit_mode)
        self.undo_button.clicked.connect(lambda:self._history(False));self.redo_button.clicked.connect(lambda:self._history(True))
        self.reject_button.clicked.connect(self.invalidate)
        ll.addWidget(comparison,1)
        self.audition.playbackChanged.connect(self._refresh_buttons)
        self.audition.loop.toggled.connect(self._loop_changed)
        self.audition.positionChanged.connect(self._audio_position)
        self.audition.fromBar.connect(self._play_from_bar)
        self.audition.followChanged.connect(self._follow_changed)
        self.lane.seekRequested.connect(self._seek_grid)
        stats=QGroupBox("Preview results");st=QVBoxLayout(stats)
        self.metrics=_label("Build a preview to compare actual note counts and pacing.","summary");st.addWidget(self.metrics)
        self.details=_label("");st.addWidget(self.details)
        right=QWidget();rl=QVBoxLayout(right);rl.setContentsMargins(5,0,0,0)
        controls=QGroupBox("Course rhythm controls");form=QFormLayout(controls)
        self.fidelity=QComboBox()
        for name,value in (("Keep draft / course rules",None),("Preserve","preserve"),("Revoice","revoice"),("Develop","develop")):self.fidelity.addItem(name,value)
        self.fidelity.setToolTip("Optional selected-course override. Section-specific source rules still take precedence.")
        form.addRow("Rhythm fidelity",self.fidelity)
        self.sliders={}
        specifications=[("strength","Development",0,100,50,"Overall intensity for source-anchored additions, when fidelity is Develop."),
            ("density","Density",50,250,100,"Scale the course note budget. Does not enable unauthorized sources."),
            ("doubles","Doubles",0,100,50,"Preference for eligible two-hit patterns."),
            ("triples","Triples",0,100,50,"Preference for eligible three-hit patterns."),
            ("quads","Quads",0,100,50,"Preference for eligible four-hit patterns."),
            ("streams","Streams (5+) ",0,100,50,"Preference for eligible five-or-more-hit patterns."),
            ("complexity","Complexity",0,100,50,"Color-pattern complexity; timing and playability constraints remain active.")]
        for key,title,lo,hi,default,tip in specifications:
            w=SliderOverride(lo,hi,default,tip);self.sliders[key]=w;form.addRow(title,w)
            w.changed.connect(self._changed)
        rl.addWidget(controls)
        note=_label("Preserve retains selected-source rhythm. Revoice recolors eligible hits. Develop permits additive patterns; timing, meter, difficulty and playability limit what can be printed.")
        rl.addWidget(note)
        print_box=QGroupBox("Direct MIDI rhythm print");pl=QVBoxLayout(print_box)
        self.print_button=QPushButton("Print MIDI to bars…");self.print_button.setToolTip("Select exact MIDI tracks, bar range, subdivision and color independently of arrangement settings.")
        self.print_button.clicked.connect(self._print);pl.addWidget(self.print_button)
        pl.addWidget(_label("Direct attacks only. Compare before accepting; timing stays locked."))
        rl.addWidget(print_box);rl.addWidget(stats);rl.addStretch()
        split.addWidget(left);split.addWidget(right);self.inspector_button.toggled.connect(right.setVisible);split.setStretchFactor(0,4);split.setStretchFactor(1,1);split.setSizes([1050,340])
        self.course.currentIndexChanged.connect(self._selection_changed)
        self.keep.toggled.connect(self._changed);self.fidelity.currentIndexChanged.connect(self._changed)
        self.first.valueChanged.connect(self._navigate);self.window.currentTextChanged.connect(self._navigate)
        self.generate.clicked.connect(self._generate);self.accept_button.clicked.connect(self._accept);self.discard_button.clicked.connect(self._discard)
        self._refresh_buttons()
        QApplication.instance().installEventFilter(self)

    @property
    def pending(self):return bool(self.session and self.session.pending)
    @property
    def unsaved(self):return bool(self.session and self.session.unsaved)
    def set_context(self,context):
        self._context_error=""
        self.session=PreviewSession(context) if context else None
        self._syncing=True;self.course.clear()
        if self.session:
            for c in self.session.chart.courses:self.course.addItem(c.difficulty.upper(),c.difficulty,{"easy":"#e0af69","normal":"#85c67a","hard":"#75b8f5","oni":"#d5a3eb","ura":"#ee8181"}.get(c.difficulty,"#bbb"),f"Edit {c.difficulty.upper()} course.")
            i=self.course.findData("oni")
            if i>=0:self.course.setCurrentIndex(i)
        self._syncing=False;self._selection_changed()
        self.audition.load(context)

    def context_error(self,message):
        self.set_context(None);self._context_error=message;self.state.setText(message)

    def invalidate(self):
        if self.session:self.session.invalidate()
        self._show_current();self._refresh_buttons()

    def _changed(self,*_):
        if not self._syncing:self.invalidate()

    def _selection_changed(self,*_):
        if self._syncing:return
        self._syncing=True
        self.fidelity.setCurrentIndex(0)
        course=self.course.currentData()
        ov=self.session.overrides if self.session else None
        for key,w in self.sliders.items():
            value=None
            if ov and course:
                if key=="density":
                    rule=ov.difficulty_overrides.get(course)
                    if rule and rule.density_scale is not None:value=100*rule.density_scale
                elif key=="strength":
                    arrangement=ov.source_arrangement
                    if arrangement:value=arrangement.strength_by_course.get(course,arrangement.development_strength)
                else:
                    stored=getattr(ov,PATTERN_FIELDS[key]).get(course)
                    if stored is not None:value=stored*100
            w.reset(value)
        self.section.blockSignals(True);self.section.clear();self.section.addItem("Manual navigation",None)
        current=self._current()
        if current:
            for label,first,last in section_bars(current,self.session.overrides.sections):
                self.section.addItem(f"{label}  ·  bars {first}–{last}",(first,last))
        self.section.blockSignals(False)
        self.audition.loop.setChecked(False)
        self._syncing=False
        self.first.setValue(1);self.invalidate()

    def _section_selected(self,*_):
        bounds=self.section.currentData()
        if bounds:self.first.setValue(bounds[0])
        elif self.audition.loop.isChecked():self.audition.loop.setChecked(False)

    def _print(self):
        if not self.session or self.worker or not self.source_data:return
        current=self._current();data=self.source_data()
        if not current or not current.measures or data is None:return
        bounds=self.section.currentData()
        if not bounds:bounds=(self.first.value(),min(len(current.measures),self.first.value()+int(self.window.currentText())-1))
        dialog=PrintDialog(current,data,*bounds,self)
        self.audition.pause()
        if not dialog.exec():return
        self.session.invalidate();self._show_current()
        self.first.setValue(dialog.first.value())
        self.worker=PrintThread(self.session,dialog.request,self)
        self.worker.completed.connect(self._completed);self.worker.failed.connect(self._failed);self.worker.finished.connect(self._finished)
        self.busyChanged.emit(True);self._refresh_buttons();self.status.emit("Printing selected aligned MIDI attacks…");self.worker.start()

    def _current(self):
        if not self.session:return None
        return next((c for c in self.session.chart.courses if c.difficulty==self.course.currentData()),None)

    def _show_current(self):
        current=self._current()
        self.lane.selection=None;self.details.setStyleSheet("")
        self._starts=[m.start_sec for m in current.measures] if current else []
        self._ends=[m.end_sec for m in current.measures] if current else []
        self._audio_offset=audio_offset(self.session.chart,current) if current else 0.
        self.lane.offset=self._audio_offset
        self.lane.playhead=self._audio_ms/1000-self._audio_offset if current and self.audition.loaded else None
        if current:
            self.first.setMaximum(max(1,len(current.measures)))
            self.lane.set_courses(current)
            self.metrics.setText(f"{current.difficulty.upper()} · {len(current.measures)} bars. Build preview to compare.")
            self.details.setText("")
            self.state.setText(("Unsaved session chart; published chart unchanged." if self.unsaved else "Saved session chart; published chart unchanged.") if self.pending else ("Published chart loaded; session differs from saved draft." if self.unsaved else "Published chart loaded."))
        else:
            self.lane.set_courses(None);self.metrics.setText("Build a preview to compare actual note counts and pacing.")
            self.details.setText("");self.state.setText(self._context_error or "Open a verified aligned workspace to begin.")
        self._update_highway(current)
        self._navigate()

    def _update_highway(self,current,candidate=None):
        session=self.session
        if not current or not session:self.highway.set_courses(None,None,0.,101.343,True);return
        defaults=session.context.cfg.settings
        ov=session.overrides
        target=ov.target_highway_speed_by_course.get(current.difficulty,ov.target_highway_speed or defaults.target_highway_speed)
        self.highway.set_courses(current,candidate,self._audio_offset,target,defaults.normalize_scroll_on_bpm_change)

    def _navigate(self,*_):
        self.lane.first=self.first.value()-1;self.lane.count=int(self.window.currentText());self.lane.hover=None;self.lane.update()

    @Slot(int)
    def _audio_position(self,ms):
        self._audio_ms=ms
        grid=ms/1000-self._audio_offset
        self.lane.playhead=grid if self.audition.loaded else None
        if self.audition.follow.isChecked() and self._starts:
            index=bar_at(self._starts,self._ends,grid)
            if index is not None and not self.lane.first<=index<self.lane.first+self.lane.count:
                self.first.setValue((index//self.lane.count)*self.lane.count+1)
        if not self.audition.is_playing():self.lane.update()
        if self.audition.is_playing() and self.audition.loop.isChecked():
            bounds=self.section.currentData()
            if bounds and self._ends and ms/1000>=self._ends[bounds[1]-1]+self._audio_offset:
                self.audition.seek_ms(round((self._starts[bounds[0]-1]+self._audio_offset)*1000),play=True)

    def _loop_changed(self,enabled):
        if enabled and not self.section.currentData():
            self.audition.loop.setChecked(False);self.status.emit("Select a saved section before enabling loop.")

    def _follow_changed(self,enabled):
        if enabled:self._audio_position(self._audio_ms)

    def _seek_grid(self,grid):
        self.audition.seek_ms(round((grid+self._audio_offset)*1000))

    def _play_from_bar(self):
        if self._starts:
            self.audition.seek_ms(round((self._starts[self.first.value()-1]+self._audio_offset)*1000),play=True)

    def _edit_mode(self,*_):
        active=bool(self.session and self._current() and self.worker is None and self.session.result is None and not self.audition.is_playing())
        self.lane.edit_code=self.edit_tool.currentData() if active else None
        self.lane.edit_grid=self.edit_grid.currentData();self.lane.hover=None;self.lane.update()
        self.edit_grid.setEnabled(active and self.edit_tool.currentData() is not None)

    def _edit_note(self,time):
        current=self._current();code=self.edit_tool.currentData()
        if not current or code is None or self.worker or self.session.result is not None or self.audition.is_playing():return
        self.audition.pause()
        try:
            target=snap_position(current,time,self.edit_grid.currentData())
            if target is None:return
            index,fraction=target
            if not self.session.edit(current.difficulty,index,fraction,code):return
        except ValueError as exc:
            self.state.setText(str(exc));self.status.emit(str(exc));return
        self._show_current();self._refresh_buttons()
        self.status.emit(f"Edited {current.difficulty.upper()} bar {index+1} · {fraction} · session only.")

    def _history(self,redo):
        if not self.session or self.worker:return
        self.audition.pause()
        try:changed=self.session.redo() if redo else self.session.undo()
        except ValueError as exc:self.status.emit(str(exc));return
        if changed:
            self._show_current();self._refresh_buttons()
            self.status.emit("Session chart redone." if redo else "Session chart undone.")

    def _refresh_buttons(self,*_):
        ready=bool(self.session and self._current() and self.worker is None)
        self.generate.setEnabled(ready);self.print_button.setEnabled(ready and self.source_data is not None);self.section.setEnabled(ready);self.accept_button.setEnabled(bool(ready and self.session.result))
        self.discard_button.setEnabled(bool(ready and self.pending))
        editing=bool(ready and self.session.result is None and not self.audition.is_playing())
        self.edit_tool.setEnabled(editing)
        self.undo_button.setEnabled(bool(editing and self.session.can_undo))
        self.redo_button.setEnabled(bool(editing and self.session.can_redo))
        self.reject_button.setEnabled(bool(ready and self.session.result is not None))
        self._edit_mode()
        self.course.setEnabled(ready and not self.audition.is_playing());self.keep.setEnabled(ready);self.fidelity.setEnabled(ready)
        for w in self.sliders.values():w.setEnabled(ready)

    def eventFilter(self,obj,event):
        if event.type()!=QEvent.Type.KeyPress or not self.isVisible() or not self.isEnabled() or self.worker:
            return False
        app=QApplication.instance();focus=app.focusWidget()
        if app.activeModalWidget() or not focus or not (focus is self or self.isAncestorOf(focus)):return False
        if isinstance(focus,(QLineEdit,QAbstractSpinBox,QTextEdit,QPlainTextEdit,QComboBox)):return False
        key=event.key();mods=event.modifiers()
        ctrl=bool(mods&Qt.KeyboardModifier.ControlModifier);shift=bool(mods&Qt.KeyboardModifier.ShiftModifier)
        if mods&(Qt.KeyboardModifier.AltModifier|Qt.KeyboardModifier.MetaModifier):return False
        K=Qt.Key
        if ctrl:
            if key==K.Key_S:self.saveRequested.emit();return True
            if key==K.Key_Z and (self.redo_button if shift else self.undo_button).isEnabled():self._history(shift);return True
            if key==K.Key_Y and self.redo_button.isEnabled():self._history(True);return True
            return False
        if key==K.Key_Space:
            if self.audition.play.isEnabled():self.audition._play_pause()
            return True
        if key in (K.Key_Left,K.Key_Right,K.Key_Home,K.Key_End) and self.audition.loaded and not isinstance(focus,QSlider):
            player=self.audition.player;pos=player.position()
            value=0 if key==K.Key_Home else player.duration() if key==K.Key_End else pos+(1000 if shift else 100)*(1 if key==K.Key_Right else -1)
            self.audition.seek_ms(value);return True
        if key in (K.Key_F8,K.Key_F9):
            if key==K.Key_F8:self.highway.toggle_debug()
            else:self.highway.smooth_btn.toggle()
            return True
        if key in (K.Key_Plus,K.Key_Equal,K.Key_Minus):
            combo=self.highway.zoom if self.audition.is_playing() else self.window
            delta=(1 if key==K.Key_Minus else -1) if combo is self.window else (-1 if key==K.Key_Minus else 1)
            combo.setCurrentIndex(max(0,min(combo.count()-1,combo.currentIndex()+delta)));return True
        if self.edit_tool.isEnabled():
            code={K.Key_A:None,K.Key_D:3 if shift else 1,K.Key_K:4 if shift else 2,K.Key_E:0}
            if key in code:self.edit_tool.setCurrentIndex(self.edit_tool.findData(code[key]));return True
            if key in (K.Key_1,K.Key_2):
                self.edit_tool.setCurrentIndex((self.edit_tool.currentIndex()+(1 if key==K.Key_2 else -1))%self.edit_tool.count());return True
        return False

    def _generate(self):
        if self.worker or not self.session:return
        try:
            settings=self.source_settings()
            tuning=CourseTuning(fidelity=self.fidelity.currentData(),**{k:w.value() for k,w in self.sliders.items()})
            self.session.context.check()
        except ValueError as exc:QMessageBox.warning(self,"Cannot preview",str(exc));return
        if not self.keep.isChecked() and QMessageBox.question(self,"Replace manual edits in preview",
            "The selected course's manual edits will be replaced in the candidate only. Continue?",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        self.audition.pause();self.session.invalidate();self._show_current()
        self.worker=PreviewThread(self.session,settings,self.course.currentData(),tuning,self.keep.isChecked(),self)
        self.worker.completed.connect(self._completed);self.worker.failed.connect(self._failed);self.worker.finished.connect(self._finished)
        self.busyChanged.emit(True);self._refresh_buttons();self.status.emit("Generating on the locked grid…");self.worker.start()

    @Slot(object)
    def _completed(self,result):
        self.session.result=result
        before=next(c for c in result.before.courses if c.difficulty==result.course)
        after=next(c for c in result.candidate.courses if c.difficulty==result.course)
        self.lane.set_courses(before,after);self._update_highway(before,after)
        a,b=result.before_stats,result.after_stats
        self.metrics.setText(f"Notes {a['total_notes']:,} → {b['total_notes']:,}     Average NPS {a['avg_nps']:.2f} → {b['avg_nps']:.2f}     Peak NPS {a['peak_nps']:.2f} → {b['peak_nps']:.2f}")
        direct=result.report.get("rhythm_print")
        if direct is not None:
            self.lane.selection=tuple(direct["range"]);self.lane.update()
            warning=direct["playability"]
            self.details.setText(f"Print: {direct['attacks']} source attacks → {direct['printed_cells']} printed cells.\n"
                f"Added {direct['inserted']} · Removed {direct['removed']} · Recolored {direct['recolored']}\n"
                f"Same-cell collisions {direct['same_cell_collisions']} (distinct onsets {direct['distinct_onset_collisions']}) · Existing hits {direct['existing_hit_collisions']} · Boundary rejects {direct['boundary_rejections']}\n"
                f"Maximum snap error {direct['max_snap_error_ms']:.1f} ms\n"
                f"New spacing warnings {warning['new_hits_below_course_gap']} · NPS warnings {warning['new_hits_in_overfull_nps_window']}")
            if warning["new_hits_below_course_gap"] or warning["new_hits_in_overfull_nps_window"]:
                self.details.setStyleSheet("color:#f5c45e;")
            self.state.setText("Direct print candidate ready. Review quantization and spacing before accepting.")
            self.status.emit("MIDI print preview ready.");return
        routing=result.report.get("midi_routing") or {}
        generation=routing.get("instrument_development") or {}
        families=generation.get("families",{})
        family_text=" · ".join(f"{name}: {stats.get('retained',0)}" for name,stats in families.items())
        self.details.setText(f"Generated source anchors: {routing.get('retained_source_anchors',0):,} · Additions retained: {generation.get('retained',0):,}"+(f"\nPattern additions — {family_text}" if family_text else ""))
        self.state.setText("Preview ready. Accept in session to keep this candidate; no files have been written.")
        self.status.emit("Locked preview ready.")

    @Slot(str)
    def _failed(self,message):
        self.status.emit("Preview failed; original chart retained.")
        QMessageBox.warning(self,"Chart preview failed",message)

    @Slot()
    def _finished(self):
        worker=self.worker;self.worker=None
        if worker:worker.deleteLater()
        self.busyChanged.emit(False);self._refresh_buttons()

    def _accept(self):
        if not self.session or self.session.result is None:return
        direct="rhythm_print" in self.session.result.report
        if direct:
            warnings=self.session.result.report["rhythm_print"]["playability"]
            if warnings["new_hits_below_course_gap"] or warnings["new_hits_in_overfull_nps_window"]:
                if QMessageBox.question(self,"Playability warnings","This direct print introduces spacing or NPS warnings. Accept in memory anyway?",
                    QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        try:self.session.accept(self.session.result)
        except ValueError as exc:QMessageBox.warning(self,"Cannot accept preview",str(exc));self.invalidate();return
        if not direct:self.accepted.emit(self.session.overrides.source_arrangement)
        self._show_current()
        self.state.setText("Candidate accepted in memory. Published workspace is unchanged.")
        self.status.emit("Accepted session chart. No files written.");self._refresh_buttons()

    def _discard(self):
        if not self.pending:return
        if QMessageBox.question(self,"Discard session chart","Restore the published chart? Your source draft and saved session file remain available.",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        self.session.discard();self._selection_changed();self.status.emit("Published chart restored in memory.")
