"""Native animated audition highway, sharing the existing audio transport."""
from time import perf_counter
from PySide6.QtCore import Qt,QTimer,QRectF
from PySide6.QtGui import QColor,QPainter,QPen,QFont
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QCheckBox,QSlider,QSpinBox
from .highway_model import HighwayTrack,PlaybackClock,AudioClock,HitCursor
from .editor_canvas import EditorCanvas
from .hit_audio import HitAudio


class HighwayPanel(QWidget):
    def __init__(self,audition,parent=None):
        super().__init__(parent);self.audition=audition;self.tracks={};self.cursor=None;self.sound=None;self._course_key=None;self._mute_until=0.
        self.clock=PlaybackClock();self.hit_clock=AudioClock();self.smoothing=True;self.clock.reset(0.,perf_counter());self.hit_clock.reset(0.,perf_counter())
        root=QVBoxLayout(self);root.setContentsMargins(5,5,5,4)
        row=QHBoxLayout()
        self.source=QComboBox();self.source.addItem("Current chart","current")
        self.source.setToolTip("Choose which chart to hear and see. Candidate is available only after a preview.")
        row.addWidget(self.source)
        self.compare=QCheckBox("Compare");self.compare.setChecked(True);self.compare.setToolTip("Show candidate below the current chart when paused.");row.addWidget(self.compare)
        row.addWidget(QLabel("Zoom"));self.zoom=QComboBox()
        for label,value in (("Wide",.65),("Normal",1.),("Close",1.5),("Very close",2.)):
            self.zoom.addItem(label,value)
        self.zoom.setCurrentIndex(1);self.zoom.setToolTip("Visual spacing only; does not change export highway speed.");row.addWidget(self.zoom)
        self.click=QCheckBox("Hitsounds");self.click.setToolTip("Audition synthesized Don/Ka clicks at ordinary chart hits.");audition.transport_row.addWidget(self.click)
        self.volume=QSlider(Qt.Orientation.Horizontal);self.volume.setRange(0,500);self.volume.setValue(200);self.volume.setMaximumWidth(105)
        self.volume.setToolTip("Hitsound gain independent of music volume, with soft limiting.");audition.transport_row.addWidget(QLabel("Hits"));audition.transport_row.addWidget(self.volume)
        self.vol_label=QLabel("200%");audition.transport_row.addWidget(self.vol_label)
        row.addWidget(QLabel("Click offset"));self.offset=QSpinBox();self.offset.setRange(-250,250);self.offset.setSuffix(" ms")
        self.offset.setToolTip("Compensate local audio latency. Negative triggers earlier; positive later.");row.addWidget(self.offset);row.addStretch()
        root.addLayout(row)
        self.canvas=EditorCanvas();root.addWidget(self.canvas,1)
        self.compare.toggled.connect(self._compare)
        self.smooth_btn=QCheckBox("Smooth (F9)");self.smooth_btn.setChecked(True);self.smooth_btn.setToolTip("Toggle visual phase correction without changing hit timing.");row.insertWidget(row.count()-1,self.smooth_btn);self.smooth_btn.toggled.connect(self._smooth)
        self.info=QLabel("Audition highway · click sound off");self.info.setObjectName("muted");root.addWidget(self.info)
        self.timer=QTimer(self);self.timer.setTimerType(Qt.TimerType.PreciseTimer);self.timer.setInterval(7);self.timer.timeout.connect(self._tick)
        self.source.currentIndexChanged.connect(self._source_changed)
        self.zoom.currentIndexChanged.connect(self._zoom)
        self.click.toggled.connect(self._click_changed);self.volume.valueChanged.connect(self._volume)
        self.offset.valueChanged.connect(self._reset)
        audition.positionChanged.connect(self._position)
        audition.playbackChanged.connect(self._playback)
        audition.transportReset.connect(self._transport_reset)
        self._click_changed(False)

    def set_courses(self,current,candidate,offset,target,normalize):
        key=self._course_key
        if key and current is key[0] and candidate is key[1] and (offset,target,normalize)==key[2:]:return
        self._course_key=(current,candidate,offset,target,normalize)
        self.tracks={}
        if current:self.tracks["current"]=HighwayTrack(current,offset,target,normalize)
        if candidate:self.tracks["candidate"]=HighwayTrack(candidate,offset,target,normalize)
        self.source.blockSignals(True);self.source.clear();self.source.addItem("Current chart","current")
        if candidate:self.source.addItem("Candidate","candidate");self.source.setCurrentIndex(1)
        self.source.blockSignals(False);self.canvas.current_track=self.tracks.get("current");self.canvas.candidate_track=self.tracks.get("candidate");self.compare.setEnabled(candidate is not None);self._source_changed()

    def _raw(self):
        return self.audition.player.position()/1000 if self.audition.available and self.audition.loaded else 0.

    def _source_changed(self,*_):
        self.canvas.track=self.tracks.get(self.source.currentData())
        self.cursor=HitCursor(self.canvas.track) if self.canvas.track else None
        self._reset();self._playback()

    def _compare(self,checked):
        self.canvas.compare=checked;self.canvas.update()

    def _smooth(self,checked):
        self.smoothing=checked;self.clock.reset(self._raw(),perf_counter());self.canvas.update()

    def toggle_debug(self):
        self.canvas.debug=not self.canvas.debug;self.canvas.paint_times=[];self.canvas.last_paint=None;self.canvas.update()

    def _zoom(self,*_):
        self.canvas.zoom=self.zoom.currentData();self.canvas.update()

    def _volume(self,value):
        self.vol_label.setText(f"{value}%")
        if self.sound:self.sound.set_volume(value/100)

    def _click_changed(self,enabled):
        if enabled and not self.sound:
            try:self.sound=HitAudio(self);self._volume(self.volume.value())
            except (ImportError,OSError,RuntimeError) as exc:
                self.click.blockSignals(True);self.click.setChecked(False);self.click.blockSignals(False)
                self.info.setText(f"Hitsounds unavailable: {exc}");return
        self.info.setText("Hitsounds enabled · adjust click offset if needed" if enabled else "Hitsounds off · original audio only")
        self._reset()

    def _transport_reset(self):
        self._mute_until=perf_counter()+.18;self._reset()

    def _reset(self,*_):
        now=perf_counter();t=self.clock.reset(self._raw(),now);self.hit_clock.reset(t,now);self.canvas.time=t
        if self.cursor:self.cursor.reset(t-self.offset.value()/1000)
        if self.sound:self.sound.stop()
        if self.isVisible():self.canvas.update()

    def _position(self,ms):
        if self.isVisible() and not self.timer.isActive():
            self.canvas.time=ms/1000;self.canvas.update()

    def _playback(self,*_):
        self.canvas.playing=bool(self.isVisible() and self.audition.is_playing() and self.canvas.track)
        self.canvas.last_paint=None
        if self.canvas.playing:
            self._reset();self.timer.start()
        else:
            self.timer.stop();self._reset()

    def _tick(self):
        if not self.audition.is_playing() or not self.isVisible():
            self._playback();return
        now=perf_counter()
        player=self.audition.player
        if player.mediaStatus()==player.MediaStatus.StalledMedia:
            self._reset();return
        raw=self._raw();rate=player.playbackRate()
        self.canvas.time=self.clock.sample(raw,now,rate) if self.smoothing else raw
        audio_time=self.hit_clock.sample(raw,now,rate)
        if self.cursor:
            hits=self.cursor.advance(audio_time-self.offset.value()/1000)
            if now>=self._mute_until and self.click.isChecked() and self.sound:
                for _,_,code in hits:self.sound.play(code)
        self.canvas.update()

    def showEvent(self,event):
        super().showEvent(event);self._playback()

    def hideEvent(self,event):
        self.timer.stop();self.canvas.playing=False;self.canvas.last_paint=None
        if self.sound:self.sound.stop()
        super().hideEvent(event)
