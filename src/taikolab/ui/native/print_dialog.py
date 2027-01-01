"""Independent, explicit track selection for direct rhythm printing."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,QVBoxLayout,QFormLayout,QHBoxLayout,QLabel,QListWidget,QListWidgetItem,
    QSpinBox,QComboBox,QDialogButtonBox,QMessageBox,QPushButton,
)
from .print_model import make_request


class PrintDialog(QDialog):
    def __init__(self,course,data,first,last,parent=None):
        super().__init__(parent);self.course=course;self.data=data;self.request=None
        self.setWindowTitle("Print selected MIDI rhythm");self.resize(660,560)
        root=QVBoxLayout(self)
        tip=QLabel("Direct print uses aligned attacks, not the arrangement weights or pattern engine. Select exact tracks and bars.");tip.setWordWrap(True);root.addWidget(tip)
        form=QFormLayout()
        bars=QHBoxLayout();self.first=QSpinBox();self.last=QSpinBox()
        for w,value in ((self.first,first),(self.last,last)):
            w.setRange(1,len(course.measures));w.setValue(value);w.setToolTip("Inclusive bar number on the locked course grid.");bars.addWidget(w)
        form.addRow("Bars (first / last)",bars)
        self.mode=QComboBox()
        for label,value in (("Merge — keep existing hits","merge"),("Replace ordinary hits in range","replace")):self.mode.addItem(label,value)
        self.mode.setToolTip("Merge fills empty cells. Replace clears ordinary hits only in the selected bars; rolls block printing.")
        form.addRow("Operation",self.mode)
        self.color=QComboBox()
        for label,value in (("Source mapping","source"),("All Don","don"),("All Ka","ka"),("Alternate Don / Ka","alternate")):self.color.addItem(label,value)
        self.color.setToolTip("Choose how each quantized MIDI attack is colored.");form.addRow("Color",self.color)
        self.grid=QComboBox()
        for label,value in (("Existing grid",None),("8th notes",2),("8th triplets",3),("16th notes",4),("16th triplets",6),("32nd notes",8),("32nd triplets",12),("64th notes",16)):
            self.grid.addItem(label,value)
        self.grid.setToolTip("Optional quantization resolution per quarter note. Incompatible meters are rejected; existing positions are preserved.")
        form.addRow("Subdivision",self.grid);root.addLayout(form)
        root.addWidget(QLabel("MIDI tracks / channels"))
        self.tracks=QListWidget();self.tracks.setToolTip("Check only the tracks to print. This does not modify the Source Inspector draft.")
        for t in data.tracks:
            item=QListWidgetItem(f"{t.name}  ·  {t.role}  ·  {t.id}  ·  {t.note_count:,} attacks")
            item.setData(Qt.ItemDataRole.UserRole,t.id);item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked);self.tracks.addItem(item)
        root.addWidget(self.tracks,1)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.go=buttons.addButton("Build print preview",QDialogButtonBox.ButtonRole.AcceptRole);self.go.setToolTip("Generate a read-only candidate for comparison before accepting.")
        buttons.accepted.connect(self._submit);buttons.rejected.connect(self.reject);root.addWidget(buttons)

    def _submit(self):
        ids=[item.data(Qt.ItemDataRole.UserRole) for i in range(self.tracks.count())
             if (item:=self.tracks.item(i)).checkState()==Qt.CheckState.Checked]
        try:
            self.request=make_request(self.course,self.data,ids,self.first.value(),self.last.value(),
                                      self.mode.currentData(),self.color.currentData(),self.grid.currentData())
        except ValueError as exc:QMessageBox.warning(self,"Invalid print selection",str(exc));return
        self.accept()
