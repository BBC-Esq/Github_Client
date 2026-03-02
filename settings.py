# settings.py
from __future__ import annotations
from PySide6.QtCore import QSettings, QByteArray

class AppSettings:
    def __init__(self) -> None:
        self._qs = QSettings("LocalTools", "RepoPublisher")

    def get_repo_root(self) -> str:
        return self._qs.value("repo_root", "", str)

    def set_repo_root(self, path: str) -> None:
        self._qs.setValue("repo_root", path)

    def get_window_geometry(self) -> QByteArray | None:
        value = self._qs.value("window_geometry")
        if isinstance(value, QByteArray):
            return value
        return None

    def set_window_geometry(self, geometry: QByteArray) -> None:
        self._qs.setValue("window_geometry", geometry)

    def get_window_state(self) -> QByteArray | None:
        value = self._qs.value("window_state")
        if isinstance(value, QByteArray):
            return value
        return None

    def set_window_state(self, state: QByteArray) -> None:
        self._qs.setValue("window_state", state)