"""Native arrangement preview and selected-course tuning panel."""
from PySide6.QtCore import Qt,QThread,Signal,Slot,QRectF
from PySide6.QtGui import QPainter,QColor,QPen
from PySide6.QtWidgets import (
    QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QGroupBox,QLabel,QComboBox,
    QCheckBox,QPushButton,QSlider,QSpinBox,QMessageBox,QSplitter,QSizePolicy,
)
from .preview_model import CourseTuning, PreviewSession, build_preview, PATTERN_FIELDS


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
    """Bounded, static note preview; no chart writing or audio playback."""
    def __init__(self,parent=None):
        super().__init__(parent);self.before=None;self.after=None;self.first=0;self.count=8
        self.setMinimumHeight(190);self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.setToolTip("Notes at their actual measure positions. Red = Don, blue = Ka, larger circles = big notes. Yellow markers = rolls/balloons.")
    def set_courses(self,before,after=None):
        self.before=before;self.after=after;self.update()
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),QColor("#0b0d10"))
        if self.before is None or not self.before.measures:
            p.setPen(QColor("#8e99a6"));p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,"Open an aligned workspace to compare charts.")
            return
        measures=self.before.measures[self.first:self.first+self.count]
        if not measures:return
        start=measures[0].start_sec;duration=max(.001,measures[-1].end_sec-start)
        left=93;right=max(left+1,self.width()-14);width=right-left
        def x(time):return left+(time-start)/duration*width
        lane_y=[int(self.height()*.38),int(self.height()*.73)]
        for course,y,name in ((self.before,lane_y[0],"Before"),(self.after,lane_y[1],"Candidate")):
            p.setPen(QColor("#b6c4d3"));p.drawText(8,y+4,name)
            p.fillRect(QRectF(left,y-19,width,38),QColor("#171b20"))
            p.setPen(QColor("#363d46"));p.drawLine(left,y,right,y)
            if course is None:continue
            for m in course.measures[self.first:self.first+self.count]:
                dur=m.end_sec-m.start_sec
                spacing=dur/duration*width/max(1,len(m.notes))
                radius=max(1.3,min(5.0,spacing*.44))
                for j,code in enumerate(m.notes):
                    if not code:continue
                    px=x(m.start_sec+dur*j/len(m.notes))
                    if code in (1,2,3,4):
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(QColor("#f16b50" if code in (1,3) else "#55aaf0"))
                        r=radius*(1.55 if code in (3,4) else 1)
                        p.drawEllipse(QRectF(px-r,y-r,2*r,2*r))
                    else:
                        p.fillRect(QRectF(px-2,y-8,4,16),QColor("#e5b34d"))
        for m in measures:
            px=x(m.start_sec)
            p.setPen(QPen(QColor("#3b4551"),1))
            p.drawLine(int(px),26,int(px),self.height()-22)
            if x(m.end_sec)-px>35:
                p.setPen(QColor("#aeb9c7"));p.drawText(QRectF(px+3,5,x(m.end_sec)-px-3,20),
                    Qt.AlignmentFlag.AlignLeft,f"{m.measure_idx+1} · {m.numerator}/{m.denominator}")
        p.setPen(QColor("#9ba6b4"));p.drawText(QRectF(left,self.height()-22,width,18),
            Qt.AlignmentFlag.AlignLeft,f"{start:.2f}s")
        p.drawText(QRectF(left,self.height()-22,width,18),Qt.AlignmentFlag.AlignRight,f"{measures[-1].end_sec:.2f}s")


class PreviewThread(QThread):
    completed=Signal(object)
    failed=Signal(str)
    def __init__(self,session,settings,course,tuning,keep,parent=None):
        super().__init__(parent)
        self.inputs=(session.context,session.chart,session.overrides,settings,course,tuning,keep)
    def run(self):
        try:self.completed.emit(build_preview(*self.inputs))
        except Exception as exc:self.failed.emit(str(exc))


class PreviewPanel(QWidget):
    busyChanged=Signal(bool)
    accepted=Signal(object)
    status=Signal(str)
    def __init__(self,source_settings,parent=None):
        super().__init__(parent);self.source_settings=source_settings;self.session=None;self.worker=None;self._syncing=False;self._context_error=""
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
        nav.addWidget(_label("Window"));self.window=QComboBox();self.window.addItems(["4","8","16"]);self.window.setCurrentText("8")
        self.window.setToolTip("Number of measures shown in the static comparison.");nav.addWidget(self.window);nav.addStretch();cl.addLayout(nav)
        self.lane=LaneComparison();cl.addWidget(self.lane,1);ll.addWidget(comparison,2)
        stats=QGroupBox("Preview results");st=QVBoxLayout(stats)
        self.metrics=_label("Build a preview to compare actual note counts and pacing.","summary");st.addWidget(self.metrics)
        self.details=_label("");st.addWidget(self.details);st.addStretch();ll.addWidget(stats,1)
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
        rl.addWidget(note);rl.addStretch()
        split.addWidget(left);split.addWidget(right);split.setStretchFactor(0,3);split.setStretchFactor(1,2);split.setSizes([850,520])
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
        self._syncing=False
        self.first.setValue(1);self.invalidate()

    def _current(self):
        if not self.session:return None
        return next((c for c in self.session.chart.courses if c.difficulty==self.course.currentData()),None)

    def _show_current(self):
        current=self._current()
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

    def _refresh_buttons(self):
        ready=bool(self.session and self._current() and self.worker is None)
        self.generate.setEnabled(ready);self.accept_button.setEnabled(bool(ready and self.session.result))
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
        self.session.invalidate();self._show_current()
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
        try:self.session.accept(self.session.result)
        except ValueError as exc:QMessageBox.warning(self,"Cannot accept preview",str(exc));self.invalidate();return
        self.accepted.emit(self.session.overrides.source_arrangement)
        self.state.setText("Candidate accepted in memory. Published workspace is unchanged.")
        self.status.emit("Accepted session chart. No files written.");self._refresh_buttons()

    def _discard(self):
        if not self.pending:return
        if QMessageBox.question(self,"Discard session chart","Restore the published chart? Your source draft remains available.",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        self.session.discard();self._selection_changed();self.status.emit("Published chart restored in memory.")
