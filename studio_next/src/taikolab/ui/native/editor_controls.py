"""Compact checkable button strips and active editor shortcut reference."""
from PySide6.QtCore import Signal,Qt
from PySide6.QtWidgets import QWidget,QHBoxLayout,QPushButton,QButtonGroup,QDialog,QVBoxLayout,QLineEdit,QListWidget


class ChoiceStrip(QWidget):
    currentIndexChanged=Signal(int)
    def __init__(self,parent=None):
        super().__init__(parent);self.items=[];self.index=-1
        self.row=QHBoxLayout(self);self.row.setContentsMargins(0,0,0,0);self.row.setSpacing(3)
        self.group=QButtonGroup(self);self.group.setExclusive(True)
    def addItem(self,text,data,color="#909090",tip=""):
        b=QPushButton(text);b.setCheckable(True);b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setProperty("toolColor",color);b.setStyleSheet(f"QPushButton {{ color:{color}; }} QPushButton:checked {{ border:2px solid {color}; background:#262626; font-weight:bold; }}")
        b.setToolTip(tip or text);i=len(self.items);self.items.append((b,data));self.row.addWidget(b);self.group.addButton(b,i)
        b.clicked.connect(lambda checked=False,index=i:self.setCurrentIndex(index))
        if self.index<0:self.setCurrentIndex(0)
    def clear(self):
        for b,_ in self.items:self.group.removeButton(b);self.row.removeWidget(b);b.deleteLater()
        self.items=[];self.index=-1
    def currentData(self):return self.items[self.index][1] if self.index>=0 else None
    def currentIndex(self):return self.index
    def count(self):return len(self.items)
    def findData(self,data):return next((i for i,(_,d) in enumerate(self.items) if d==data),-1)
    def setCurrentIndex(self,index):
        if not 0<=index<len(self.items):return
        self.items[index][0].setChecked(True)
        if index!=self.index:self.index=index;self.currentIndexChanged.emit(index)


SHORTCUTS=(
    ("Space","Play / pause"),("Left / Right","Seek 0.1 seconds"),("Shift + Left / Right","Seek 1 second"),
    ("Home / End","Start / end of audio"),("1 / 2","Previous / next placement tool"),
    ("A","Seek tool (selection tools arrive next)"),("D / K","Don / Ka"),("Shift + D / K","Big Don / Big Ka"),
    ("E","Erase"),("Ctrl + Z","Undo"),("Ctrl + Y / Ctrl + Shift + Z","Redo"),("Ctrl + S","Save native session"),
    ("+ / -","Zoom in / out"),("F8","Toggle paint FPS display"),("F9","Toggle visual smoothing"),
)


def show_shortcuts(parent):
    dialog=QDialog(parent);dialog.setWindowTitle("Keyboard shortcuts");dialog.resize(560,480)
    layout=QVBoxLayout(dialog);search=QLineEdit();search.setPlaceholderText("Search active shortcuts…");search.setToolTip("Filter by action or key.")
    layout.addWidget(search);rows=QListWidget();layout.addWidget(rows)
    def update(text):
        rows.clear()
        for key,action in SHORTCUTS:
            if text.casefold() in (key+" "+action).casefold():rows.addItem(f"{key:<30}  {action}")
    search.textChanged.connect(update);update("");dialog.exec()
