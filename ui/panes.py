from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QDir, QModelIndex, QMimeData, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QTreeView,
    QFileSystemModel,
    QMenu,
    QMessageBox,
)

from fs_ops.file_ops import copy_anything, move_anything, delete_anything, ensure_within

@dataclass(frozen=True)
class PaneConfig:
    root_path: Path
    allow_writes: bool

class FilePane(QTreeView):
    request_refresh = Signal()

    def __init__(self, config: PaneConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self._model = QFileSystemModel(self)
        self._model.setRootPath(str(self.config.root_path))
        self._model.setFilter(QDir.AllDirs | QDir.Files | QDir.NoDotAndDotDot)
        self.setModel(self._model)
        self.setRootIndex(self._model.index(str(self.config.root_path)))
        self.setSortingEnabled(True)
        self.sortByColumn(0, Qt.AscendingOrder)
        self.setAnimated(True)
        self.setHeaderHidden(False)

        self.setSelectionMode(QTreeView.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDefaultDropAction(Qt.CopyAction)

        if self.config.allow_writes:
            self.setEditTriggers(QTreeView.EditKeyPressed | QTreeView.SelectedClicked)
        else:
            self.setEditTriggers(QTreeView.NoEditTriggers)

        self._install_actions()

    def cleanup(self) -> None:
        self.setModel(None)
        if self._model is not None:
            self._model.setParent(None)
            self._model.deleteLater()
            self._model = None

    def _install_actions(self) -> None:
        if not self.config.allow_writes:
            return
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)

    def _on_context_menu(self, pos) -> None:
        menu = QMenu(self)
        act_rename = QAction("Rename", self)
        act_delete = QAction("Delete", self)
        menu.addAction(act_rename)
        menu.addAction(act_delete)
        act_rename.triggered.connect(self._rename_selected)
        act_delete.triggered.connect(self._delete_selected)
        menu.exec(self.viewport().mapToGlobal(pos))

    def _rename_selected(self) -> None:
        idx = self.currentIndex()
        if not idx.isValid():
            return
        self.edit(idx)

    def _delete_selected(self) -> None:
        indexes = self.selectedIndexes()
        if not indexes:
            return
        paths = self._selected_unique_paths(indexes)
        if not paths:
            return
        reply = QMessageBox.question(
            self,
            "Delete",
            f"Delete {len(paths)} item(s) from the repo working copy?\n\nPublishing will remove them from GitHub.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        for p in paths:
            ensure_within(self.config.root_path, p)
            delete_anything(p)

        self.request_refresh.emit()

    def keyPressEvent(self, event) -> None:
        if self.config.allow_writes and event.key() == Qt.Key_Delete:
            self._delete_selected()
            return
        super().keyPressEvent(event)

    def _selected_unique_paths(self, indexes: list[QModelIndex]) -> list[Path]:
        paths = []
        seen = set()
        for idx in indexes:
            if idx.column() != 0:
                continue
            p = Path(self._model.filePath(idx))
            if str(p) in seen:
                continue
            seen.add(str(p))
            paths.append(p)
        return paths

    def dragEnterEvent(self, event) -> None:
        if not self.config.allow_writes:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event) -> None:
        if not self.config.allow_writes:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        event.ignore()

    def dropEvent(self, event) -> None:
        if not self.config.allow_writes:
            event.ignore()
            return
        md: QMimeData = event.mimeData()
        if not md.hasUrls():
            event.ignore()
            return

        target_dir = self._drop_target_dir(event.position().toPoint())
        if target_dir is None:
            target_dir = self.config.root_path

        src_paths = []
        for u in md.urls():
            if u.isLocalFile():
                src_paths.append(Path(u.toLocalFile()))

        if not src_paths:
            event.ignore()
            return

        action = event.proposedAction()

        try:
            for src in src_paths:
                dest = target_dir / src.name
                ensure_within(self.config.root_path, dest)
                is_internal = self._is_within_root(src)
                if is_internal and action == Qt.MoveAction:
                    move_anything(src, dest)
                else:
                    copy_anything(src, dest)
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))
            event.ignore()
            return

        event.acceptProposedAction()
        self.request_refresh.emit()

    def _is_within_root(self, p: Path) -> bool:
        try:
            p.resolve().relative_to(self.config.root_path.resolve())
            return True
        except Exception:
            return False

    def _drop_target_dir(self, pos) -> Optional[Path]:
        idx = self.indexAt(pos)
        if not idx.isValid():
            return None
        path = Path(self._model.filePath(idx))
        if path.is_dir():
            return path
        return path.parent