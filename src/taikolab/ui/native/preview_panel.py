"""Native arrangement preview and selected-course tuning panel."""
from PySide6.QtCore import Qt,QThread,Signal,Slot,QRectF
from PySide6.QtGui import QPainter,QColor,QPen
from PySide6.QtWidgets import (
    QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QGroupBox,QLabel,QComboBox,
    QCheckBox,QPushButton,QSlider,QSpinBox,QMessageBox,QSplitter,QSizePolicy,
)
from .preview_model import CourseTuning, PreviewSession, build_preview, PATTERN_FIELDS
from .audition import Audition
from .audition_model import audio_offset, bar_at, grid_at_fraction
from .print_model import section_bars, build_print_preview
from .print_dialog import PrintDialog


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


class LaneComparison(QWidget):
    """Bounded chart comparison with a shared audio playhead."""
    seekRequested=Signal(float)
    def __init__(self,parent=None):
        super().__init__(parent);self.before=None;self.after=None;self.first=0;self.count=8;self.playhead=None;self.offset=0.;self.selection=None
        self.setMinimumHeight(280);self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.setToolTip("Notes at their actual measure positions. Red = Don, blue = Ka, larger circles = big notes. Yellow markers = rolls/balloons. Click either lane to seek the audio.")
    def set_courses(self,before,after=None):
        self.before=before;self.after=after;self.update()
    def _lane_left(self):return max(93,self.fontMetrics().horizontalAdvance("CANDIDATE")+16)

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.before and self.before.measures:
            measures=self.before.measures[self.first:self.first+self.count]
            left=self._lane_left()
            if measures and left <= event.position().x() <= self.width()-14:
                fraction=(event.position().x()-left)/max(1,self.width()-14-left)
                self.seekRequested.emit(grid_at_fraction(measures[0].start_sec,measures[-1].end_sec,fraction))
        super().mousePressEvent(event)

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),QColor("#0b0d10"))
        if self.before is None or not self.before.measures:
            p.setPen(QColor("#8e99a6"));p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,"Open an aligned workspace to compare charts.")
            return
        measures=self.before.measures[self.first:self.first+self.count]
        if not measures:return
        start=measures[0].start_sec;duration=max(.001,measures[-1].end_sec-start)
        left=self._lane_left();right=max(left+1,self.width()-14);width=right-left
        def x(time):return left+(time-start)/duration*width
        lane_y=[int(self.height()*.34),int(self.height()*.70)]
        half=max(27,min(56,self.height()*.12))
        for y in lane_y:
            p.fillRect(QRectF(left,y-half,width,2*half),QColor("#1b2026"))
            p.setPen(QPen(QColor("#3c4651"),1));p.drawRect(QRectF(left,y-half,width,2*half))
            p.setPen(QColor("#495160"));p.drawLine(left,y,right,y)
        if self.selection:
            a,b=self.selection
            lo,hi=max(left,x(a)),min(right,x(b))
            if hi>lo:p.fillRect(QRectF(lo,26,hi-lo,self.height()-48),QColor(49,115,167,55))
        for m in measures:
            px=x(m.start_sec);end=x(m.end_sec)
            p.setPen(QPen(QColor("#535e6b"),1.5))
            p.drawLine(int(px),26,int(px),self.height()-22)
            if end-px>44:
                p.setPen(QColor("#d1d9e2"));p.drawText(QRectF(px+4,5,end-px-4,20),
                    Qt.AlignmentFlag.AlignLeft,f"{m.measure_idx+1} · {m.numerator}/{m.denominator}")
            if (end-px)/m.numerator>=8:
                for beat in range(1,m.numerator):
                    bx=int(px+(end-px)*beat/m.numerator)
                    p.setPen(QColor("#333d47"))
                    for y in lane_y:p.drawLine(bx,int(y-half),bx,int(y+half))
        for course,y,name in ((self.before,lane_y[0],"CURRENT"),(self.after,lane_y[1],"CANDIDATE")):
            p.setPen(QColor("#dce6ef"));p.drawText(6,y+4,name)
            if course is None:
                p.setPen(QColor("#9ba6b4"));p.drawText(QRectF(left,y-half,width,2*half),Qt.AlignmentFlag.AlignCenter,"Build or print a preview to compare")
                continue
            visible=[]
            for m in course.measures[self.first:self.first+self.count]:
                for j,code in enumerate(m.notes):
                    if code:visible.append((x(m.start_sec+(m.end_sec-m.start_sec)*j/len(m.notes)),code))
            for i,(px,code) in enumerate(visible):
                near=min(px-visible[i-1][0] if i else 100.,visible[i+1][0]-px if i+1<len(visible) else 100.)
                radius=max(4.,min(14.,near*.43))
                if code in (1,2,3,4):
                    r=radius*(1.35 if code in (3,4) else 1)
                    p.setPen(QPen(QColor("#f6e9df" if code in (1,3) else "#e1f1ff"),1.3))
                    p.setBrush(QColor("#e84737" if code in (1,3) else "#258fe0"))
                    p.drawEllipse(QRectF(px-r,y-r,2*r,2*r))
                else:
                    p.fillRect(QRectF(px-3,y-14,6,28),QColor("#f4bd4b"))
        if self.playhead is not None and start<=self.playhead<=measures[-1].end_sec:
            px=int(x(self.playhead));p.setPen(QPen(QColor("#ffd267"),2));p.drawLine(px,24,px,self.height()-22)
        p.setPen(QColor("#9ba6b4"));p.drawText(QRectF(left,self.height()-22,width,18),
            Qt.AlignmentFlag.AlignLeft,f"{start+self.offset:.2f}s")
        p.drawText(QRectF(left,self.height()-22,width,18),Qt.AlignmentFlag.AlignRight,f"{measures[-1].end_sec+self.offset:.2f}s")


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
    def __init__(self,source_settings,parent=None,source_data=None):
        super().__init__(parent);self.source_settings=source_settings;self.source_data=source_data;self.session=None;self.worker=None;self._syncing=False;self._context_error="";self._starts=[];self._ends=[];self._audio_offset=0.;self._audio_ms=0
        root=QVBoxLayout(self);root.setContentsMargins(0,8,0,0);root.setSpacing(8)
        toolbar=QHBoxLayout();toolbar.addWidget(_label("Course"))
        self.course=QComboBox();self.course.setToolTip("Choose an existing difficulty to regenerate. Other courses stay unchanged.");toolbar.addWidget(self.course)
        self.keep=QCheckBox("Keep manual edits");self.keep.setChecked(True)
        self.keep.setToolTip("Preserve saved fractional manual edits. Off explicitly replaces edits for the selected course in the preview.")
        toolbar.addWidget(self.keep);toolbar.addStretch()
        self.generate=QPushButton("Build locked preview");self.generate.setObjectName("primary")
        self.generate.setToolTip("Generate only the chosen course on the current locked chart grid, using the source inspector draft.")
        self.accept_button=QPushButton("Accept in session");self.accept_button.setToolTip("Adopt the candidate into the native session only. Does not save, publish or export.")
        self.discard_button=QPushButton("Discard session chart");self.discard_button.setToolTip("Restore the published baseline in the native session; the source draft is retained.")
        for b in (self.generate,self.accept_button,self.discard_button):toolbar.addWidget(b)
        root.addLayout(toolbar)
        self.state=_label("Open a verified aligned workspace to begin.");root.addWidget(self.state)
        split=QSplitter(Qt.Orientation.Horizontal);root.addWidget(split,1)
        left=QWidget();ll=QVBoxLayout(left);ll.setContentsMargins(0,0,5,0)
        comparison=QGroupBox("Locked chart comparison");cl=QVBoxLayout(comparison)
        nav=QHBoxLayout();nav.addWidget(_label("From bar"))
        self.first=QSpinBox();self.first.setRange(1,1);self.first.setToolTip("Scroll the chart preview to this one-based measure.");nav.addWidget(self.first)
        nav.addWidget(_label("Window"));self.window=QComboBox();self.window.addItems(["2","4","8","16"]);self.window.setCurrentText("4")
        self.window.setToolTip("Number of measures visible. Use 2 or 4 bars for detailed note editing.");nav.addWidget(self.window)
        for text,step in (("◀",-1),("▶",1)):
            b=QPushButton(text);b.setToolTip("Previous or next visible measure window.");b.clicked.connect(lambda checked=False,n=step:self.first.setValue(self.first.value()+n*int(self.window.currentText())));nav.addWidget(b)
        nav.addStretch();cl.addLayout(nav)
        section_row=QHBoxLayout();section_row.addWidget(_label("Section"))
        self.section=QComboBox();self.section.setToolTip("Jump to saved section bars (whole-bar midpoint ownership). Does not change section rules.")
        self.section.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon);self.section.setMinimumContentsLength(18)
        section_row.addWidget(self.section,1);cl.addLayout(section_row)
        self.section.currentIndexChanged.connect(self._section_selected)
        self.lane=LaneComparison();cl.addWidget(self.lane,1)
        self.audition=Audition(self);cl.addWidget(self.audition);ll.addWidget(comparison,2)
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
        split.addWidget(left);split.addWidget(right);split.setStretchFactor(0,4);split.setStretchFactor(1,1);split.setSizes([1050,340])
        self.course.currentIndexChanged.connect(self._selection_changed)
        self.keep.toggled.connect(self._changed);self.fidelity.currentIndexChanged.connect(self._changed)
        self.first.valueChanged.connect(self._navigate);self.window.currentTextChanged.connect(self._navigate)
        self.generate.clicked.connect(self._generate);self.accept_button.clicked.connect(self._accept);self.discard_button.clicked.connect(self._discard)
        self._refresh_buttons()

    @property
    def pending(self):return bool(self.session and self.session.pending)
    def set_context(self,context):
        self._context_error=""
        self.session=PreviewSession(context) if context else None
        self._syncing=True;self.course.clear()
        if self.session:
            for c in self.session.chart.courses:self.course.addItem(c.difficulty.upper(),c.difficulty)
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
        self._syncing=False
        self.first.setValue(1);self.invalidate()

    def _section_selected(self,*_):
        bounds=self.section.currentData()
        if bounds:self.first.setValue(bounds[0])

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
            self.state.setText("Accepted chart draft in memory; original workspace unchanged." if self.pending else "Published chart loaded. Preview changes are not saved.")
        else:
            self.lane.set_courses(None);self.metrics.setText("Build a preview to compare actual note counts and pacing.")
            self.details.setText("");self.state.setText(self._context_error or "Open a verified aligned workspace to begin.")
        self._navigate()

    def _navigate(self,*_):
        self.lane.first=self.first.value()-1;self.lane.count=int(self.window.currentText());self.lane.update()

    @Slot(int)
    def _audio_position(self,ms):
        self._audio_ms=ms
        grid=ms/1000-self._audio_offset
        self.lane.playhead=grid if self.audition.loaded else None
        if self.audition.follow.isChecked() and self._starts:
            index=bar_at(self._starts,self._ends,grid)
            if index is not None and not self.lane.first<=index<self.lane.first+self.lane.count:
                self.first.setValue((index//self.lane.count)*self.lane.count+1)
        self.lane.update()

    def _follow_changed(self,enabled):
        if enabled:self._audio_position(self._audio_ms)

    def _seek_grid(self,grid):
        self.audition.seek_ms(round((grid+self._audio_offset)*1000))

    def _play_from_bar(self):
        if self._starts:
            self.audition.seek_ms(round((self._starts[self.first.value()-1]+self._audio_offset)*1000),play=True)

    def _refresh_buttons(self):
        ready=bool(self.session and self._current() and self.worker is None)
        self.generate.setEnabled(ready);self.print_button.setEnabled(ready and self.source_data is not None);self.section.setEnabled(ready);self.accept_button.setEnabled(bool(ready and self.session.result))
        self.discard_button.setEnabled(bool(ready and self.pending))
        self.course.setEnabled(ready);self.keep.setEnabled(ready);self.fidelity.setEnabled(ready)
        for w in self.sliders.values():w.setEnabled(ready)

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
        self.lane.set_courses(before,after)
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
        self.state.setText("Candidate accepted in memory. Published workspace is unchanged.")
        self.status.emit("Accepted session chart. No files written.");self._refresh_buttons()

    def _discard(self):
        if not self.pending:return
        if QMessageBox.question(self,"Discard session chart","Restore the published chart? Your source draft remains available.",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        self.session.discard();self._selection_changed();self.status.emit("Published chart restored in memory.")
