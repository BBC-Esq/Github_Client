# ui/pending_changes.py
from __future__ import annotations
from PySide6.QtWidgets import QWidget, QVBoxLayout, QPlainTextEdit, QLabel

class PendingChangesWidget(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._label = QLabel("Pending Changes (git status)")
        self._text = QPlainTextEdit()
        self._text.setReadOnly(True)
        layout = QVBoxLayout()
        layout.addWidget(self._label)
        layout.addWidget(self._text)
        self.setLayout(layout)

    def set_text(self, text: str) -> None:
        self._text.setPlainText(text)
