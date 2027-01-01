"""Single scroll-aware canvas: locked-grid editing paused, audition playing."""
from PySide6.QtCore import Qt,QRectF,Signal
from PySide6.QtGui import QPainter,QColor,QPen,QFont
from PySide6.QtWidgets import QWidget,QSizePolicy
from .note_edit import snap_grid,snap_position
from time import perf_counter


class EditorCanvas(QWidget):
    seekRequested=Signal(float)
    noteRequested=Signal(float)
    def __init__(self,parent=None):
        super().__init__(parent)
        self.before=None;self.after=None;self.current_track=None;self.candidate_track=None;self.track=None
        self.first=0;self.count=4;self.playhead=None;self.offset=0.;self.selection=None
        self.edit_code=None;self.edit_grid=None;self.hover=None;self.time=0.;self.zoom=1.;self.playing=False
        self.compare=True;self.debug=False;self.paint_times=[];self.last_paint=None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus);self.setMouseTracking(True);self.setMinimumHeight(230);self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.setToolTip("Paused: edit current lane or seek. Playing: follow the animated highway. Candidate is read-only.")

    def set_courses(self,before,after=None):
        self.before=before;self.after=after;self.hover=None;self.update()

    def _view(self):
        track=self.track if self.playing else self.current_track
        if not track or not track.segments:return None
        w=self.width();h=self.height();left=max(82,int(w*.09));right=max(left+1,w-18)
        if self.playing:
            left=max(96,int(w*.14));origin=track.distance_at(self.time);scale=max(10.,(right-left)/3.*self.zoom)
            return track,left,right,origin,scale,[(track,int(h*.53),"CANDIDATE" if track is self.candidate_track else "CURRENT")]
        start=min(self.first,len(track.segments)-1);end=min(start+self.count,len(track.segments))-1
        base=track.segments[start];last=track.segments[end]
        origin=base.distance;span=track.distance_at(last.end)-origin
        scale=(right-left)/max(.000001,span)
        rows=[(track,int(h*.50),"CURRENT")]
        if self.candidate_track and self.compare:
            rows=[(track,int(h*.34),"CURRENT"),(self.candidate_track,int(h*.73),"CANDIDATE")]
        return track,left,right,origin,scale,rows

    def _half(self,rows):return max(32,min(79,int(self.height()*(.16 if len(rows)>1 else .24))))

    def _event_time(self,event,edit=False):
        view=self._view()
        if not view or self.playing:return None
        track,left,right,origin,scale,rows=view;x=event.position().x();y=event.position().y()
        if left<=x<right and (not edit or abs(y-rows[0][1])<=self._half(rows)):
            return track.time_at_distance(origin+(x-left)/scale)-self.offset
        return None

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            t=self._event_time(event,self.edit_code is not None)
            if t is not None:
                if self.edit_code is None:self.seekRequested.emit(t)
                else:self.noteRequested.emit(t)
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        target=None
        if self.before and self.edit_code is not None:
            t=self._event_time(event,True)
            if t is not None:
                try:target=snap_position(self.before,t,self.edit_grid)
                except ValueError:pass
        if target!=self.hover:self.hover=target;self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self,event):
        self.hover=None;self.update();super().leaveEvent(event)

    def paintEvent(self,event):
        now=perf_counter()
        if self.playing and self.debug:
            if self.last_paint is not None:self.paint_times.append(now-self.last_paint);self.paint_times=self.paint_times[-144:]
            self.last_paint=now
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.fillRect(self.rect(),QColor("#080808"))
        view=self._view()
        if not view:
            p.setPen(QColor("#aaa"));p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,"Open an aligned workspace to begin.")
            return
        track,left,right,origin,scale,rows=view
        half=self._half(rows);clip_left=12 if self.playing else left;lo=origin+(clip_left-left)/scale;hi=origin+(right-left)/scale
        def x(d):return left+(d-origin)*scale
        for row,y,title in rows:
            # Candidate and current share locked geometry and scroll settings.
            p.fillRect(QRectF(clip_left,y-half,right-clip_left,half*2),QColor("#151515"))
            if self.selection:
                a,b=(track.distance_at(t+self.offset) for t in self.selection)
                a,b=max(clip_left,x(a)),min(right,x(b))
                if b>a:p.fillRect(QRectF(a,y-half,b-a,2*half),QColor(55,120,180,70))
            p.setPen(QPen(QColor("#393939"),1));p.drawRect(QRectF(clip_left,y-half,right-clip_left,2*half))
            p.setPen(QColor("#b9b9b9"));p.drawText(clip_left+4,y-half-9,title)
            p.save();p.setClipRect(QRectF(clip_left,y-half,right-clip_left,2*half))
            for bar in row.visible_bars(lo,hi):
                bx=int(x(bar.distance));end=bar.distance+(bar.end-bar.start)*bar.speed;span=x(end)-bx
                p.setPen(QPen(QColor("#857342"),1.5));p.drawLine(bx,y-half,bx,y+half)
                p.setPen(QColor("#b5b5b5"))
                if span>48:p.drawText(bx+5,y-half+17,f"{bar.measure.measure_idx+1} · {bar.measure.numerator}/{bar.measure.denominator}")
                grid=bar.measure.numerator
                if not self.playing and self.edit_code is not None and row is self.current_track:
                    try:grid=snap_grid(bar.measure,self.edit_grid)
                    except ValueError:pass
                if span/grid>=7:
                    p.setPen(QColor("#303030"))
                    for j in range(1,grid):
                        xx=int(bx+span*j/grid);p.drawLine(xx,y-half,xx,y+half)
            p.setPen(QColor("#3b3b3b"));p.drawLine(clip_left,y,right,y)
            for a,b,code in row.visible_rolls(lo,hi):
                a=max(clip_left,x(a));b=min(right,x(b))
                if b>a:
                    p.fillRect(QRectF(a,y-13,b-a,26),QColor("#b89033"));p.setPen(QPen(QColor("#f4d177"),1.5));p.drawRect(QRectF(a,y-13,b-a,26))
            notes=row.visible_notes(lo-30/scale,hi+30/scale)
            for i,(_,d,code) in enumerate(notes):
                px=x(d)
                near=min((d-notes[i-1][1])*scale if i else 100.,(notes[i+1][1]-d)*scale if i+1<len(notes) else 100.)
                r=max(5.,min(23.,half*.40,near*.43))
                if code in (3,4):r*=1.35
                p.setBrush(QColor("#e84c3b" if code in (1,3) else "#399beb"));p.setPen(QPen(QColor("#ededed"),1.7))
                p.drawEllipse(QRectF(px-r,y-r,2*r,2*r))
            p.restore()
            if self.playing:
                p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(QPen(QColor("#d7d7d7"),2.5))
                r=min(32,half*.48);p.drawEllipse(QRectF(left-r,y-r,2*r,2*r))
                p.setPen(QColor("#888888"));p.drawLine(left,y-half-5,left,y+half+5)
        if not self.playing:
            if self.playhead is not None:
                px=x(track.distance_at(self.playhead+self.offset))
                if left<=px<=right:
                    p.setPen(QPen(QColor("#f7ca63"),1.5));p.drawLine(int(px),25,int(px),self.height()-22)
            if self.hover and self.edit_code is not None:
                i,f=self.hover
                if self.first<=i<self.first+self.count:
                    m=self.before.measures[i];px=x(track.distance_at(m.start_sec+(m.end_sec-m.start_sec)*float(f)+self.offset));y=rows[0][1]
                    p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(QPen(QColor("#ed5542" if self.edit_code in (1,3) else "#53aaff" if self.edit_code in (2,4) else "#f4c46c"),2))
                    p.drawEllipse(QRectF(px-11,y-11,22,22))
        songtime=self.time if self.playing else self.playhead+self.offset if self.playhead is not None else track.segments[min(self.first,len(track.segments)-1)].start
        seg=track.segment(songtime);m=seg.measure
        p.setPen(QColor("#b9b9b9"));p.drawText(QRectF(12,5,self.width()-24,24),Qt.AlignmentFlag.AlignLeft,
            f"BAR {m.measure_idx+1}   ·   {m.numerator}/{m.denominator}   ·   {m.bpm:g} BPM")
        p.drawText(QRectF(12,5,self.width()-24,24),Qt.AlignmentFlag.AlignRight,f"{songtime:.3f} s")
        if self.debug and self.paint_times:
            times=sorted(self.paint_times);fps=len(times)/sum(times);p95=times[int(.95*(len(times)-1))]*1000
            p.setPen(QColor("#e6bd66"));p.drawText(12,self.height()-12,f"PAINT {fps:.1f} FPS · p95 {p95:.1f} ms")
