"""PySide6 native Source Inspector — independent, opt-in development shell."""
from __future__ import annotations

import json
import re
import math
import os
from pathlib import Path
import tempfile

from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, QSortFilterProxyModel, QThread, Signal, Slot, QSettings, QRectF
from PySide6.QtGui import QColor, QPainter, QPalette, QFont
from PySide6.QtWidgets import (
    QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QSplitter,QLabel,QPushButton,
    QTableView,QHeaderView,QLineEdit,QComboBox,QCheckBox,QSpinBox,QStyledItemDelegate,
    QGroupBox,QFormLayout,QProgressBar,QMessageBox,QFileDialog,QStatusBar,QSizePolicy,QTabWidget,QCompleter,
)

from .source_model import SourceDraft, load_source, ROLES, LABELS, BINS
from .preview_model import load_workspace_context, workspace_stamp
from .preview_panel import PreviewPanel
from .session_store import workspace_root,list_workspaces,save_session,read_session,DRAFT_NAME
from taikolab.source_arrangement import SourceArrangementSettings

D=Qt.ItemDataRole
F=Qt.ItemFlag
C=Qt.CheckState
COLORS={"drums":"#f26c52","bass":"#55aaf0","guitar":"#efaa61","keys":"#7bc9c6",
        "vocals":"#c396e8","percussion":"#a2bd76","other":"#a7aeb6"}

STYLE="""
QWidget { background:#080808;color:#e5e7eb;selection-background-color:#23638b;selection-color:white; }
QMainWindow,QStatusBar { background:#080808; }
QGroupBox { border:1px solid #313131; margin-top:10px; padding:5px; }
QGroupBox::title { subcontrol-origin:margin; left:8px; padding:0 5px; color:#c6d0db; }
QLabel#heading { color:#ffffff; font-weight:bold; }
QLabel#muted { color:#a9b1bd; }
QLabel#summary { color:#7dc6f7; font-weight:bold; }
QPushButton,QComboBox,QLineEdit,QSpinBox { border:1px solid #383838; padding:3px 7px; background:#171717; }
QPushButton:hover,QComboBox:hover { border-color:#72baf1;background:#252525; }
QPushButton:disabled,QComboBox:disabled,QSpinBox:disabled { color:#777e89;background:#101010;border-color:#242424; }
QPushButton#primary { color:#e8f5ff;background:#174a68;border:1px solid #56a8df;font-weight:bold; }
QPushButton#primary:hover { background:#205d80; }
QPushButton#primary:disabled { background:#171b20;color:#747b86;border-color:#303641; }
QTableView { background:#101010; alternate-background-color:#151515; gridline-color:#292929; border:1px solid #303030; }
QTableView::item { padding:3px; }
QHeaderView::section { background:#1c1c1c; color:#b9c4d1; border:0; border-right:1px solid #333333; padding:6px; }
QTabWidget::pane { border:1px solid #313131; }
QTabBar::tab { background:#151515; padding:6px 12px; border:1px solid #313131; }
QTabBar::tab:selected { border-bottom:2px solid #55aaf0; color:#ffffff; }
QSplitter::handle { background:#272727;width:5px; }
QCheckBox::indicator { width:15px;height:15px;border:1px solid #616b77;background:#141414; }
QCheckBox::indicator:checked { background:#4998cd;border:1px solid #80c7f7; }
QCheckBox::indicator:indeterminate { background:#414f60;border:1px solid #80c7f7; }
QProgressBar { border:1px solid #3c4653;background:#111111;text-align:center; min-height:24px; }
QProgressBar::chunk { background:#ee674f; }
QToolTip { color:#f0f2f4;background:#191919;border:1px solid #657488;padding:5px; }
"""


class ScanThread(QThread):
    loaded=Signal(object)
    failed=Signal(str)
    workspace_loaded=Signal(object)
    workspace_failed=Signal(str)
    def __init__(self,path,workspace,parent=None):
        super().__init__(parent);self.path=path;self.workspace=workspace
    def run(self):
        try:
            stamp=workspace_stamp(Path(self.path)) if self.workspace else None
            data=load_source(self.path,self.workspace)
            self.loaded.emit(data)
            if self.workspace:
                try:
                    context=load_workspace_context(data)
                    if context.stamp!=stamp:raise ValueError("Workspace changed during scan; reopen it.")
                    self.workspace_loaded.emit(context)
                except Exception as exc:self.workspace_failed.emit(str(exc))
        except Exception as exc:self.failed.emit(str(exc))


class WeightDelegate(QStyledItemDelegate):
    def createEditor(self,parent,option,index):
        editor=QSpinBox(parent);editor.setRange(0,100);editor.setSuffix("%")
        editor.setToolTip("Inclusion preference. Zero disables this source; it is not an audio volume control.")
        return editor


class TableModel(QAbstractTableModel):
    edited=Signal()
    def __init__(self,family=False,parent=None):
        super().__init__(parent);self.family=family;self.draft=None
        self.headers=("Use","Source","Attacks","Weight %","Primary") if family else ("Use","Track","Family","Ch","Attacks","Weight %","ID")
    def reset(self,draft):
        self.beginResetModel();self.draft=draft;self.endResetModel()
    def refresh(self):
        if self.rowCount():self.dataChanged.emit(self.index(0,0),self.index(self.rowCount()-1,self.columnCount()-1),[])
    def rowCount(self,parent=QModelIndex()):
        if parent.isValid() or self.draft is None:return 0
        return len(ROLES) if self.family else len(self.draft.data.tracks)
    def columnCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.headers)
    def headerData(self,section,orientation,role=D.DisplayRole):
        if orientation==Qt.Orientation.Horizontal:
            if role==D.DisplayRole:return self.headers[section]
            if role==D.ToolTipRole:
                if self.family and section==4:return "Primary sources are tried before other authorized sources."
                if section==0:return "Authorize this source for chart generation."
                if "Weight" in self.headers[section]:return "Rhythmic inclusion preference (0–100), not volume."
        return super().headerData(section,orientation,role)
    def _item(self,i):
        return ROLES[i] if self.family else self.draft.data.tracks[i]
    def data(self,index,role=D.DisplayRole):
        if not index.isValid() or self.draft is None:return None
        item=self._item(index.row());col=index.column();d=self.draft
        if self.family:
            tracks=[t for t in d.data.tracks if t.role==item]
            selected=sum(t.id in d.selected for t in tracks)
            if role==D.CheckStateRole:
                if col==0:return C.Checked if tracks and selected==len(tracks) else C.PartiallyChecked if selected else C.Unchecked
                if col==4:return C.Checked if item in d.primary else C.Unchecked
            if role in (D.DisplayRole,D.EditRole):
                return ("",LABELS[item],sum(t.note_count for t in tracks),d.role_weights[item],"")[col]
            if role==D.ForegroundRole and col==1:return QColor(COLORS[item])
            if role==D.ToolTipRole:return f"{LABELS[item]}: {selected} of {len(tracks)} tracks selected."
        else:
            if role==D.CheckStateRole and col==0:return C.Checked if item.id in d.selected else C.Unchecked
            if role in (D.DisplayRole,D.EditRole):
                return ("",item.name,LABELS[item.role],item.channel,item.note_count,d.track_weights[item.id],item.id)[col]
            if role==D.ForegroundRole and col==2:return QColor(COLORS[item.role])
            if role==D.ToolTipRole:return f"{item.name} · {item.id} · {LABELS[item.role]} · {item.note_count} raw MIDI attacks"
        return None
    def flags(self,index):
        if not index.isValid() or self.draft is None:return F.NoItemFlags
        item=self._item(index.row());col=index.column()
        flags=F.ItemIsEnabled|F.ItemIsSelectable
        if self.family:
            exists=any(t.role==item for t in self.draft.data.tracks)
            if not exists:return F.NoItemFlags
            if col==0 or (col==4 and item in self.draft.selected_roles):flags|=F.ItemIsUserCheckable
            if col==3:flags|=F.ItemIsEditable
        else:
            if col==0:flags|=F.ItemIsUserCheckable
            if col==5:flags|=F.ItemIsEditable
        return flags
    def setData(self,index,value,role=D.EditRole):
        if not index.isValid() or self.draft is None:return False
        item=self._item(index.row());col=index.column();d=self.draft
        if role==D.CheckStateRole:
            checked=C(value)==C.Checked
            if self.family and col==0:d.set_family(item,checked)
            elif self.family and col==4 and item in d.selected_roles:
                if checked:d.primary.add(item)
                else:d.primary.discard(item)
                d._normalize()
            elif not self.family and col==0:d.set_selected(item.id,checked)
            else:return False
        elif role==D.EditRole:
            try:v=int(value)
            except (TypeError,ValueError):return False
            if not 0<=v<=100:return False
            if self.family and col==3:d.role_weights[item]=v
            elif not self.family and col==5:d.track_weights[item.id]=v
            else:return False
        else:return False
        self.edited.emit();return True


class ActivityPlot(QWidget):
    """Cached histogram painting; no per-note widgets or animation loop."""
    def __init__(self,parent=None):
        super().__init__(parent);self.rows={};self.domain="";self.extent=0
        self.setMinimumHeight(180);self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.setToolTip("MIDI attack-count histograms, scaled independently per family. Colored activity is selected evidence, not final chart density.")
    def set_draft(self,draft):
        self.rows={r:([0]*BINS,[0]*BINS) for r in ROLES}
        self.domain="";self.extent=0
        if draft:
            self.domain=draft.data.domain;self.extent=draft.data.extent
            for t in draft.data.tracks:
                all_bins,selected=self.rows[t.role]
                active=t.id in draft.selected and draft.track_weights[t.id]>0 and draft.role_weights[t.role]>0
                for i,n in enumerate(t.activity):
                    all_bins[i]+=n
                    if active:selected[i]+=n
        self.update()
    def paintEvent(self,event):
        p=QPainter(self)
        p.fillRect(self.rect(),QColor("#0c0e11"))
        if not self.domain:
            p.setPen(QColor("#8e99a6"));p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,"Open a MIDI file or workspace to view source activity.")
            return
        left=max(112,p.fontMetrics().horizontalAdvance("Keys / synth")+20);right=max(left+1,self.width()-12)
        top=8;bottom=self.height()-24;lane=max(1,(bottom-top)/len(ROLES));dx=(right-left)/BINS
        for i,role in enumerate(ROLES):
            y=top+i*lane
            p.setPen(QColor(COLORS[role]));p.drawText(QRectF(9,y,left-13,lane),Qt.AlignmentFlag.AlignVCenter,LABELS[role])
            all_bins,sel=self.rows[role];scale=math.sqrt(max(1,max(all_bins)))
            base=y+lane-3
            p.setPen(QColor("#252b32"));p.drawLine(int(left),int(base),int(right),int(base))
            for j,(a,b) in enumerate(zip(all_bins,sel)):
                x=left+j*dx
                if a:
                    h=math.sqrt(a)/scale*max(1,lane-7)
                    p.fillRect(QRectF(x,base-h,max(1,dx-.7),h),QColor("#3a414b"))
                if b:
                    h=math.sqrt(b)/scale*max(1,lane-7)
                    p.fillRect(QRectF(x,base-h,max(1,dx-.7),h),QColor(COLORS[role]))
        p.setPen(QColor("#9ba6b4"))
        p.drawText(QRectF(left,bottom,right-left,22),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,"0")
        end=f"{self.extent:.1f}s" if self.domain=="Aligned audio time" else "100%"
        p.drawText(QRectF(left,bottom,right-left,22),Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter,end)


def button(text,tooltip,slot,primary=False):
    b=QPushButton(text);b.setToolTip(tooltip);b.clicked.connect(slot)
    if primary:b.setObjectName("primary")
    return b


def label(text,kind="muted"):
    l=QLabel(text);l.setObjectName(kind);return l


class StudioWindow(QMainWindow):
    def __init__(self):
        super().__init__();self.draft=None;self.worker=None;self.dirty=False;self._syncing=False
        self.settings=QSettings("TaikoLabStudio","NativeStudio")
        self.setWindowTitle("TaikoLab — Native Studio")
        self.resize(1440,880);self.setMinimumSize(1050,680)
        self.base_font=QFont(QApplication.font())
        root=QWidget();self.setCentralWidget(root);layout=QVBoxLayout(root);layout.setContentsMargins(14,12,14,10);layout.setSpacing(8)
        header=QHBoxLayout();heading=label("TAIKOLAB  /  NATIVE STUDIO","heading");self.heading=heading
        font=heading.font();font.setBold(True);font.setPointSizeF(font.pointSizeF()+3);heading.setFont(font)
        header.addWidget(heading);header.addStretch()
        header.addWidget(label("UI scale"))
        self.zoom=QComboBox();self.zoom.addItems(["90%","100%","110%","125%","150%","175%","200%"]);self.zoom.setToolTip("Scale text and native controls. Saved for this workspace.")
        zoom=str(self.settings.value("zoom","125%"));self.zoom.setCurrentText(zoom if self.zoom.findText(zoom)>=0 else "125%")
        self.zoom.currentTextChanged.connect(self._zoom);header.addWidget(self.zoom);layout.addLayout(header)
        self.open_midi=button("Open MIDI…","Scan a local MIDI file without audio analysis.",self._open_midi)
        self.open_workspace=button("Open workspace…","Inspect staged MIDI and verified alignment in an existing song workspace.",self._open_workspace)
        self.load_button=button("Load draft…","Load an existing source-intent draft for this exact MIDI.",self._load_draft)
        self.migrate_button=button("Convert saved routing","Create an explicit draft from the saved MIDI track routing; the old settings remain unchanged.",self._migrate)
        self.save_button=button("Save source draft…","Save a non-destructive source arrangement JSON draft. Does not build or overwrite the project.",self._save,True)
        toolbar=QHBoxLayout()
        for b in (self.open_midi,self.open_workspace,self.load_button,self.migrate_button):toolbar.addWidget(b)
        toolbar.addStretch();toolbar.addWidget(self.save_button);layout.addLayout(toolbar)
        catalog=QHBoxLayout();catalog.addWidget(label("Workspace"))
        self.workspace_picker=QComboBox();self.workspace_picker.setEditable(True)
        self.workspace_picker.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.workspace_picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.workspace_picker.setMinimumContentsLength(24)
        self.workspace_picker.lineEdit().setPlaceholderText("Search workspace folders…")
        self.workspace_picker.setToolTip("Search existing song workspaces by folder name. Select one and press Open.")
        completer=self.workspace_picker.completer();completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains);completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        catalog.addWidget(self.workspace_picker,1)
        self.open_selected=button("Open","Open the selected workspace. Does not build or change the song.",self._open_selected)
        self.refresh_workspaces=button("Refresh","Refresh the configured workspace folder list.",self._refresh_workspaces)
        self.load_session_button=button("Load session","Restore the saved native chart and source settings for the current workspace.",self._load_session)
        self.save_session_button=button("Save session","Save accepted edits and source draft separately from the published chart.",self._save_session,True)
        for b in (self.open_selected,self.refresh_workspaces,self.load_session_button,self.save_session_button):catalog.addWidget(b)
        layout.addLayout(catalog)
        self.source_label=label("No MIDI opened");self.source_label.setWordWrap(True);layout.addWidget(self.source_label)
        self.progress=QProgressBar();self.progress.setRange(0,0);self.progress.setTextVisible(False);self.progress.hide();layout.addWidget(self.progress)
        self.tabs=QTabWidget();layout.addWidget(self.tabs,1)
        self.splitter=QSplitter(Qt.Orientation.Horizontal);self.tabs.addTab(self.splitter,"Source Inspector")
        left=QWidget();ll=QVBoxLayout(left);ll.setContentsMargins(0,0,5,0)
        graph=QGroupBox("MIDI activity");gl=QVBoxLayout(graph)
        self.graph_label=label("Source activity — selected tracks colored, all attacks shown in gray.")
        self.graph_label.setWordWrap(True);gl.addWidget(self.graph_label);self.plot=ActivityPlot();gl.addWidget(self.plot,1)
        ll.addWidget(graph,1)
        tracks=QGroupBox("MIDI track / channel selection");tl=QVBoxLayout(tracks)
        tools=QHBoxLayout();self.search=QLineEdit();self.search.setPlaceholderText("Filter tracks by name, family or channel");self.search.setToolTip("Filter the displayed rows without changing the selected sources.")
        tools.addWidget(self.search,1)
        self.all_button=button("All","Authorize all playable MIDI tracks.",lambda:self._all(True))
        self.none_button=button("None","Clear all selected MIDI tracks.",lambda:self._all(False))
        tools.addWidget(self.all_button);tools.addWidget(self.none_button);tl.addLayout(tools)
        self.track_model=TableModel(parent=self);self.track_proxy=QSortFilterProxyModel(self)
        self.track_proxy.setSourceModel(self.track_model);self.track_proxy.setFilterKeyColumn(-1);self.track_proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.search.textChanged.connect(self.track_proxy.setFilterFixedString)
        self.track_table=self._table(self.track_proxy,1,5);self.track_table.setSortingEnabled(True);tl.addWidget(self.track_table,1);ll.addWidget(tracks,2)
        right=QWidget();rl=QVBoxLayout(right);rl.setContentsMargins(5,0,0,0)
        sources=QGroupBox("Instrument families");sl=QVBoxLayout(sources)
        self.family_model=TableModel(family=True,parent=self);self.family_table=self._table(self.family_model,1,3)
        self.family_table.setMinimumHeight(205);sl.addWidget(self.family_table,1)
        tip=label("Weight = rhythmic inclusion, not volume. Primary sources are tried first; unselected tracks are never used.")
        tip.setWordWrap(True);sl.addWidget(tip);rl.addWidget(sources,2)
        rules=QGroupBox("Source behavior");form=QFormLayout(rules)
        self.blend=QComboBox();self.blend.addItem("Layer selected sources","simultaneous");self.blend.addItem("Automatic phrase focus","phrase_focus")
        self.blend.setToolTip("Layer eligible tracks or emphasize the best-supported family within each phrase.")
        form.addRow("Blend",self.blend)
        self.fallback=QCheckBox("Use other selected sources when primary is absent");self.fallback.setToolTip("Requires both a primary family and another authorized family. Otherwise, only primary evidence is used.")
        form.addRow(self.fallback)
        self.fidelity=QComboBox()
        for name,value in (("Preserve source rhythm","preserve"),("Revoice existing hits","revoice"),("Develop source-anchored patterns","develop")):self.fidelity.addItem(name,value)
        self.fidelity.setToolTip("Preserve uses source mapping and safety only. Revoice changes flexible colors. Develop permits additional source-anchored patterns.")
        form.addRow("Rhythm fidelity",self.fidelity)
        self.strength=QSpinBox();self.strength.setRange(0,100);self.strength.setSuffix("%");self.strength.setToolTip("Optional pattern development strength. Only effective for Develop fidelity; difficulty and pattern rules still apply.")
        form.addRow("Development",self.strength)
        rl.addWidget(rules,1)
        self.summary=label("Select a MIDI source to begin.","summary");self.summary.setWordWrap(True);rl.addWidget(self.summary)
        self.scope_label=label("");self.scope_label.setWordWrap(True);rl.addWidget(self.scope_label)
        self.splitter.addWidget(left);self.splitter.addWidget(right);self.splitter.setStretchFactor(0,3);self.splitter.setStretchFactor(1,2);self.splitter.setSizes([860,510])
        self.setStatusBar(QStatusBar());self.statusBar().showMessage("Draft only. No chart or workspace files are changed.")
        self.preview_panel=PreviewPanel(self._source_settings,self,source_data=lambda:self.draft.data if self.draft else None)
        self.tabs.addTab(self.preview_panel,"Chart Preview")
        self.tabs.currentChanged.connect(self._tab_changed)
        self.preview_panel.busyChanged.connect(self._preview_busy)
        self.preview_panel.accepted.connect(self._preview_accepted)
        self.preview_panel.saveRequested.connect(self._save_session)
        self.preview_panel.status.connect(self.statusBar().showMessage)
        self.track_model.edited.connect(self._edited);self.family_model.edited.connect(self._edited)
        for widget,signal in ((self.blend,self.blend.currentIndexChanged),(self.fidelity,self.fidelity.currentIndexChanged),
                              (self.fallback,self.fallback.toggled),(self.strength,self.strength.valueChanged)):
            signal.connect(self._rules_changed)
        self._zoom(self.zoom.currentText())
        geometry=self.settings.value("geometry")
        if geometry:self.restoreGeometry(geometry)
        self._refresh_workspaces();self._refresh()

    def _tab_changed(self,index):
        if index==1:self.preview_panel.lane.setFocus()
        else:self.preview_panel.audition.pause()

    def _table(self,model,stretch,weight):
        view=QTableView();view.setModel(model);view.setAlternatingRowColors(True);view.setShowGrid(False)
        view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        view.verticalHeader().setVisible(False);view.setWordWrap(False)
        header=view.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(stretch,QHeaderView.ResizeMode.Stretch)
        view.setItemDelegateForColumn(weight,WeightDelegate(view))
        return view

    def _zoom(self,text):
        try:factor=int(text.rstrip("%"))/100
        except ValueError:return
        font=QFont(self.base_font);font.setPointSizeF(max(8,self.base_font.pointSizeF()*factor))
        app=QApplication.instance();app.setFont(font);self.setFont(font)
        scaled=re.sub(r"(\d+(?:\.\d+)?)px",lambda m:f"{max(1,round(float(m.group(1))*factor))}px",STYLE)
        app.setStyleSheet(scaled+f"\nQWidget {{ font-size:{font.pointSizeF():.2f}pt; }}")
        self.heading.setStyleSheet(f"font-size:{font.pointSizeF()+3:.2f}pt;font-weight:bold;")
        if hasattr(self,"preview_panel"):
            self.preview_panel.audition.volume.setMaximumWidth(round(108*factor))
            self.preview_panel.highway.volume.setMaximumWidth(round(108*factor))
        self.settings.setValue("zoom",text)

    def _confirm_discard(self,include_chart=True):
        chart_pending=include_chart and self.preview_panel.unsaved
        if not self.dirty and not chart_pending:return True
        message="Discard unsaved source draft and/or session chart changes?" if chart_pending else "Discard unsaved source draft changes?"
        return QMessageBox.question(self,"Unsaved changes",message,
            QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel,QMessageBox.StandardButton.Cancel)==QMessageBox.StandardButton.Discard

    def _refresh_workspaces(self):
        current=self.workspace_picker.currentData()
        self.workspace_picker.clear()
        try:
            root=workspace_root();paths=list_workspaces(root)
            self.workspace_picker.setToolTip(f"{len(paths)} workspace folders in {root}. Search and select, then Open.")
        except (ValueError,OSError) as exc:
            paths=[];self.workspace_picker.setToolTip(f"Workspace list unavailable: {exc}. Use Open workspace to browse manually.")
        for path in paths:self.workspace_picker.addItem(path.name,str(path))
        index=self.workspace_picker.findData(current) if current else -1
        self.workspace_picker.setCurrentIndex(index)
        if index<0:self.workspace_picker.lineEdit().clear()
        self.open_selected.setEnabled(bool(paths))

    def _open_selected(self):
        name=self.workspace_picker.currentText().strip()
        index=self.workspace_picker.findText(name,Qt.MatchFlag.MatchFixedString)
        if index<0:
            self.statusBar().showMessage("Select a workspace folder from the dropdown first.");return
        path=self.workspace_picker.itemData(index)
        if path and self._confirm_discard():self._scan(path,True)

    def _save_session(self):
        session=self.preview_panel.session
        if not session or not self.draft:return
        self.preview_panel.audition.pause()
        path=session.context.folder/DRAFT_NAME
        if path.exists() and QMessageBox.question(self,"Replace session draft",
            "Update the saved native session? The published chart will not change.",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        try:path=save_session(session,self.draft)
        except (ValueError,OSError) as exc:QMessageBox.warning(self,"Session not saved",str(exc));return
        self.dirty=False;self.preview_panel.invalidate();self._refresh()
        self.statusBar().showMessage(f"Saved native session: {path.name}")

    def _load_session(self):
        session=self.preview_panel.session
        if not session or not self.draft:return
        if not self._confirm_discard():return
        self.preview_panel.audition.pause()
        try:
            payload,draft=read_session(session.context,self.draft.data)
            session.restore_saved(payload.chart,payload.overrides)
        except (ValueError,OSError) as exc:QMessageBox.warning(self,"Session not loaded",str(exc));return
        self.draft=draft;self.dirty=False
        self.track_model.reset(draft);self.family_model.reset(draft);self._sync_rules()
        self.preview_panel._selection_changed();self._refresh()
        self.statusBar().showMessage("Native session restored. Published chart is unchanged.")

    def _open_midi(self):
        if not self._confirm_discard():return
        path,_=QFileDialog.getOpenFileName(self,"Open MIDI","","MIDI (*.mid *.midi)")
        if path:self._scan(path,False)

    def _open_workspace(self):
        if not self._confirm_discard():return
        path=QFileDialog.getExistingDirectory(self,"Open song workspace",str(self.workspace_picker.currentData() or ""))
        if path:self._scan(path,True)

    def _scan(self,path,workspace):
        if workspace and not Path(path).resolve().is_relative_to(workspace_root().resolve()):
            self.statusBar().showMessage("Copy the workspace into Studio using the Customizer first.")
            return
        self.preview_panel.audition.pause()
        self.centralWidget().setEnabled(False);self.progress.show()
        self.progress.setEnabled(True);self.statusBar().showMessage("Scanning MIDI and verifying available alignment…")
        self.worker=ScanThread(path,workspace,self)
        self.worker.loaded.connect(self._loaded);self.worker.failed.connect(self._failed)
        self.worker.workspace_loaded.connect(self._workspace_loaded);self.worker.workspace_failed.connect(self._workspace_failed)
        self.worker.finished.connect(self._scan_finished);self.worker.start()

    @Slot(object)
    def _loaded(self,data):
        self.preview_panel.set_context(None)
        self.draft=SourceDraft(data);self.dirty=False
        warning=""
        if data.overrides and data.overrides.source_arrangement is not None:
            try:self.draft.load(data.overrides.source_arrangement)
            except ValueError as exc:warning=f"Saved source intent not loaded: {exc}"
        self.track_model.reset(self.draft);self.family_model.reset(self.draft)
        self._sync_rules();self._refresh()
        self.source_label.setText(f"{data.path.parent.name} / {data.path.name}   ·   {len(data.tracks)} tracks/channels   ·   {sum(t.note_count for t in data.tracks):,} attacks   ·   {data.domain}")
        self.source_label.setToolTip(str(data.path)+"\n"+"\n".join(data.warnings)+(f"\n{warning}" if warning else ""))
        self.statusBar().showMessage(warning or (data.warnings[0] if data.warnings else "MIDI scan complete. Draft only; no project changes."))

    @Slot(object)
    def _workspace_loaded(self,context):
        self.preview_panel.set_context(context)
        index=self.workspace_picker.findData(str(context.folder.resolve()))
        if index>=0:self.workspace_picker.setCurrentIndex(index)
        self._refresh()

    @Slot(str)
    def _workspace_failed(self,error):
        self.preview_panel.context_error(error)

    def _source_settings(self):
        if not self.draft:raise ValueError("Open a source first.")
        return self.draft.build()

    @Slot(bool)
    def _preview_busy(self,busy):
        self.centralWidget().setEnabled(not busy)
        self.progress.setVisible(busy)

    @Slot(object)
    def _preview_accepted(self,settings):
        self.draft.base=settings
        self.dirty=True;self._refresh()

    @Slot(str)
    def _failed(self,error):
        self.statusBar().showMessage("MIDI scan failed.")
        QMessageBox.warning(self,"Source scan failed",error)

    @Slot()
    def _scan_finished(self):
        self.centralWidget().setEnabled(True);self.progress.hide()
        worker=self.worker;self.worker=None
        if worker:worker.deleteLater()
        self._refresh()

    def _all(self,enabled):
        if not self.draft:return
        self.draft.selected={t.id for t in self.draft.data.tracks} if enabled else set()
        self.draft._normalize();self._edited()

    def _rules_changed(self,*_):
        if self._syncing or not self.draft:return
        self.draft.blend=self.blend.currentData();self.draft.fidelity=self.fidelity.currentData()
        self.draft.fallback=self.fallback.isChecked();self.draft.strength=self.strength.value()
        self.draft._normalize();self._edited()

    def _sync_rules(self):
        if not self.draft:return
        self._syncing=True
        self.blend.setCurrentIndex(self.blend.findData(self.draft.blend))
        self.fidelity.setCurrentIndex(self.fidelity.findData(self.draft.fidelity))
        self.fallback.setChecked(self.draft.fallback);self.strength.setValue(self.draft.strength)
        self._syncing=False

    def _edited(self):
        self.dirty=True;self._sync_rules();self._refresh();self.preview_panel.invalidate()

    def _refresh(self):
        d=self.draft
        for widget in (self.load_button,self.search,self.all_button,self.none_button,self.track_table,self.family_table,
                       self.blend,self.fidelity):widget.setEnabled(d is not None)
        session=self.preview_panel.session
        self.save_session_button.setEnabled(bool(session and d))
        self.load_session_button.setEnabled(bool(session and (session.context.folder/DRAFT_NAME).is_file()))
        self.migrate_button.setEnabled(bool(d and d.data.overrides and d.data.overrides.midi_routing))
        self.save_button.setEnabled(bool(d and d.selected and d.data.midi_type!=2))
        self.fallback.setEnabled(bool(d and d.primary and d.selected_roles-d.primary))
        self.strength.setEnabled(bool(d and d.fidelity=="develop"))
        self.track_model.refresh();self.family_model.refresh();self.plot.set_draft(d)
        if not d:return
        self.graph_label.setText(f"{d.data.domain} · selected evidence in color · per-family activity scale")
        self.summary.setText(f"{len(d.selected)} / {len(d.data.tracks)} tracks authorized  ·  {len(d.selected_roles)} families")
        scopes=d.base
        self.scope_label.setText("Song-level draft. Course/section overrides retained. Course rhythm controls are in Chart Preview." if scopes and (scopes.sections or scopes.course_rules or scopes.strength_by_course or scopes.honor_section_sources) else
                                 "Song-level draft. Open an aligned workspace to compare chart candidates.")

    def _load_draft(self):
        if not self.draft or not self._confirm_discard(False):return
        name,_=QFileDialog.getOpenFileName(self,"Load source draft","","Source intent JSON (*.json)")
        if not name:return
        try:
            payload=json.loads(Path(name).read_text(encoding="utf-8"))
            self.draft.load(SourceArrangementSettings.model_validate(payload.get("source_arrangement",payload)))
            self.dirty=False;self._sync_rules();self._refresh();self.preview_panel.invalidate();self.statusBar().showMessage("Draft loaded.")
        except (ValueError,OSError) as exc:QMessageBox.warning(self,"Could not load source draft",str(exc))

    def _migrate(self):
        if not self._confirm_discard(False):return
        try:
            self.draft.migrate()
        except ValueError as exc:
            if "Adaptive handoff" not in str(exc):
                QMessageBox.warning(self,"Cannot convert routing",str(exc));return
            if QMessageBox.question(self,"Choose new blend",
                f"Saved adaptive handoff is not supported by the new engine. Convert using {self.blend.currentText()} instead?",
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
            try:self.draft.migrate(self.blend.currentData())
            except ValueError as error:QMessageBox.warning(self,"Cannot convert routing",str(error));return
        self._edited();self.statusBar().showMessage("Conversion draft created. Legacy settings remain unchanged; review before saving.")

    def _save(self):
        try:settings=self.draft.build()
        except ValueError as exc:QMessageBox.warning(self,"Invalid source draft",str(exc));return
        name,_=QFileDialog.getSaveFileName(self,"Save source arrangement draft",str(self.draft.data.path.with_suffix(".source-intent.json")),
                                           "Source intent (*.source-intent.json)")
        if not name:return
        path=Path(name)
        if not path.name.endswith(".source-intent.json"):
            path=path.with_name(path.name+".source-intent.json")
            if path.exists() and QMessageBox.question(self,"Replace draft",f"Replace {path.name}?",
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        tmp=None
        try:
            fd,tmp=tempfile.mkstemp(prefix=".source-draft-",dir=path.parent)
            with os.fdopen(fd,"w",encoding="utf-8") as f:f.write(settings.model_dump_json(indent=2))
            os.replace(tmp,path);self.dirty=False;self.statusBar().showMessage(f"Saved draft: {path.name}")
        except OSError as exc:QMessageBox.warning(self,"Could not save draft",str(exc))
        finally:
            if tmp and os.path.exists(tmp):os.unlink(tmp)

    def closeEvent(self,event):
        if self.worker is not None or self.preview_panel.worker is not None:
            self.statusBar().showMessage("Please wait for the current operation to finish.");event.ignore();return
        if not self._confirm_discard():event.ignore();return
        self.preview_panel.audition.pause()
        self.settings.setValue("geometry",self.saveGeometry());event.accept()
