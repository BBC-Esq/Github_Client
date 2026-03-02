# main_window.py
from __future__ import annotations
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QMessageBox,
    QInputDialog,
    QComboBox,
    QLineEdit,
    QGroupBox,
    QDialog,
    QDialogButtonBox,
    QCheckBox,
    QFormLayout,
)

from settings import AppSettings
from ui.panes import FilePane, PaneConfig
from ui.pending_changes import PendingChangesWidget
from git_backend.git_status import format_status_for_display
from git_backend.git_publish import publish_changes, CONVENTIONAL_COMMIT_TYPES, get_git_user_config
from git_backend.git_runner import is_git_repo, GitError
from git_backend.git_sync import fetch, get_remote_state, is_dirty, safe_sync
from git_backend.git_branches import get_branches, switch_branch
from git_backend.git_clone import clone_repo


def get_repos_folder() -> Path:
    if getattr(sys, 'frozen', False):
        base = Path(sys.executable).parent
    else:
        base = Path(__file__).parent.parent
    return base / "REPOS"


class PublishDialog(QDialog):
    def __init__(self, git_user_name: str = "", git_user_email: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Publish Changes")
        self.setMinimumWidth(500)

        layout = QVBoxLayout()
        self.setLayout(layout)

        form_layout = QFormLayout()

        self._message_input = QLineEdit()
        self._message_input.setPlaceholderText("Brief description of changes (required)")
        form_layout.addRow("Description:", self._message_input)

        layout.addLayout(form_layout)

        conv_group = QGroupBox("Conventional Commits (optional)")
        conv_layout = QHBoxLayout()
        conv_group.setLayout(conv_layout)

        self._use_conventional = QCheckBox("Use conventional commit format")
        conv_layout.addWidget(self._use_conventional)

        self._type_combo = QComboBox()
        self._type_combo.addItem("-- Select type --", None)
        for commit_type in CONVENTIONAL_COMMIT_TYPES:
            self._type_combo.addItem(commit_type, commit_type)
        self._type_combo.setEnabled(False)
        conv_layout.addWidget(self._type_combo)

        layout.addWidget(conv_group)

        dco_group = QGroupBox("DCO Sign-off (optional)")
        dco_layout = QVBoxLayout()
        dco_group.setLayout(dco_layout)

        self._use_dco = QCheckBox("Add DCO sign-off (required by some projects)")
        dco_layout.addWidget(self._use_dco)

        dco_form = QFormLayout()
        self._dco_name = QLineEdit()
        self._dco_name.setPlaceholderText("Your Name")
        self._dco_name.setText(git_user_name)
        self._dco_name.setEnabled(False)
        dco_form.addRow("Name:", self._dco_name)

        self._dco_email = QLineEdit()
        self._dco_email.setPlaceholderText("your.email@example.com")
        self._dco_email.setText(git_user_email)
        self._dco_email.setEnabled(False)
        dco_form.addRow("Email:", self._dco_email)

        dco_layout.addLayout(dco_form)
        layout.addWidget(dco_group)

        preview_group = QGroupBox("Commit Message Preview")
        preview_layout = QVBoxLayout()
        preview_group.setLayout(preview_layout)

        self._preview_label = QLabel("")
        self._preview_label.setWordWrap(True)
        self._preview_label.setStyleSheet("QLabel { background-color: #2d2d2d; padding: 10px; font-family: monospace; }")
        preview_layout.addWidget(self._preview_label)

        layout.addWidget(preview_group)

        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(self._validate_and_accept)
        button_box.rejected.connect(self.reject)
        layout.addWidget(button_box)

        self._use_conventional.toggled.connect(self._type_combo.setEnabled)
        self._use_dco.toggled.connect(self._dco_name.setEnabled)
        self._use_dco.toggled.connect(self._dco_email.setEnabled)

        self._message_input.textChanged.connect(self._update_preview)
        self._use_conventional.toggled.connect(self._update_preview)
        self._type_combo.currentIndexChanged.connect(self._update_preview)
        self._use_dco.toggled.connect(self._update_preview)
        self._dco_name.textChanged.connect(self._update_preview)
        self._dco_email.textChanged.connect(self._update_preview)

        self._update_preview()

    def _update_preview(self) -> None:
        message = self._message_input.text().strip()
        if not message:
            message = "(enter description above)"

        if self._use_conventional.isChecked():
            commit_type = self._type_combo.currentData()
            if commit_type:
                message = f"{commit_type}: {message}"
            else:
                message = f"<type>: {message}"

        if self._use_dco.isChecked():
            name = self._dco_name.text().strip() or "<name>"
            email = self._dco_email.text().strip() or "<email>"
            message = f"{message}\n\nSigned-off-by: {name} <{email}>"

        self._preview_label.setText(message)

    def _validate_and_accept(self) -> None:
        if not self._message_input.text().strip():
            QMessageBox.warning(self, "Validation Error", "Please enter a commit description.")
            return

        if self._use_conventional.isChecked() and not self._type_combo.currentData():
            QMessageBox.warning(self, "Validation Error", "Please select a conventional commit type.")
            return

        if self._use_dco.isChecked():
            if not self._dco_name.text().strip():
                QMessageBox.warning(self, "Validation Error", "Please enter your name for DCO sign-off.")
                return
            if not self._dco_email.text().strip():
                QMessageBox.warning(self, "Validation Error", "Please enter your email for DCO sign-off.")
                return

        self.accept()

    def get_commit_details(self) -> dict:
        result = {
            "message": self._message_input.text().strip(),
            "conventional_type": None,
            "dco_sign_off": None,
        }

        if self._use_conventional.isChecked():
            result["conventional_type"] = self._type_combo.currentData()

        if self._use_dco.isChecked():
            result["dco_sign_off"] = (
                self._dco_name.text().strip(),
                self._dco_email.text().strip(),
            )

        return result


class RepoComboBox(QComboBox):

    def __init__(self, repos_folder: Path, parent=None) -> None:
        super().__init__(parent)
        self._repos_folder = repos_folder
        self.setPlaceholderText("Select a repository...")
        self._refresh_items()

    def showPopup(self) -> None:
        self._refresh_items()
        super().showPopup()

    def _refresh_items(self) -> None:
        current_text = self.currentText()
        self.clear()

        if not self._repos_folder.exists():
            return

        folders = sorted(
            [f.name for f in self._repos_folder.iterdir() if f.is_dir()],
            key=lambda s: s.lower()
        )

        for folder in folders:
            self.addItem(folder)

        if current_text:
            idx = self.findText(current_text)
            if idx >= 0:
                self.setCurrentIndex(idx)
            else:
                self.setCurrentIndex(-1)
        else:
            self.setCurrentIndex(-1)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Repo Publisher (Local)")
        self._settings = AppSettings()

        self._repos_folder = get_repos_folder()

        saved_repo = self._settings.get_repo_root()
        if saved_repo:
            self._repo_root = Path(saved_repo)
        else:
            self._repo_root = None

        self._root = QWidget()
        self.setCentralWidget(self._root)
        self._layout = QVBoxLayout()
        self._root.setLayout(self._layout)

        clone_group = QGroupBox("Clone / Select Repository")
        clone_layout = QHBoxLayout()
        clone_group.setLayout(clone_layout)

        self._clone_url_input = QLineEdit()
        self._clone_url_input.setPlaceholderText("Paste GitHub repository URL here (e.g., https://github.com/owner/repo)")
        self._btn_clone = QPushButton("Clone")
        self._clone_status_label = QLabel("")

        clone_layout.addWidget(self._clone_url_input, 3)
        clone_layout.addWidget(self._btn_clone)
        clone_layout.addWidget(self._clone_status_label, 1)

        clone_layout.addWidget(QLabel("Open:"))
        self._repo_combo = RepoComboBox(self._repos_folder)
        self._repo_combo.setMinimumWidth(200)
        clone_layout.addWidget(self._repo_combo, 2)

        self._layout.addWidget(clone_group)

        top = QHBoxLayout()
        self._layout.addLayout(top)

        self._repo_label = QLabel("Repo Working Copy: (not set)")
        self._branch_label = QLabel("Branch: (unknown)")
        self._sync_label = QLabel("Remote: (unknown)")
        top.addWidget(self._repo_label, 3)
        top.addWidget(self._branch_label, 1)
        top.addWidget(self._sync_label, 2)

        branch_row = QHBoxLayout()
        self._layout.addLayout(branch_row)

        self._branch_combo = QComboBox()
        self._branch_combo.setEditable(False)
        self._btn_switch_branch = QPushButton("Switch Branch")
        branch_row.addWidget(QLabel("Branch:"))
        branch_row.addWidget(self._branch_combo, 1)
        branch_row.addWidget(self._btn_switch_branch)
        self._btn_open_folder = QPushButton("Open Folder")
        branch_row.addWidget(self._btn_open_folder)

        btns = QHBoxLayout()
        self._layout.addLayout(btns)

        self._btn_refresh = QPushButton("Refresh Status")
        self._btn_check_remote = QPushButton("Check Remote")
        self._btn_sync = QPushButton("Sync...")
        self._btn_publish = QPushButton("Publish Changes (Commit + Push)")
        btns.addWidget(self._btn_refresh)
        btns.addWidget(self._btn_check_remote)
        btns.addWidget(self._btn_sync)
        btns.addWidget(self._btn_publish)

        self._right_pane: FilePane | None = None
        self._layout.addWidget(QLabel("Repo Working Copy (drag files/folders here from Explorer):"))
        self._repo_container = QWidget()
        self._repo_container_layout = QVBoxLayout()
        self._repo_container.setLayout(self._repo_container_layout)
        self._layout.addWidget(self._repo_container, 4)

        self._pending = PendingChangesWidget()
        self._layout.addWidget(self._pending, 2)

        self._btn_refresh.clicked.connect(self.refresh_status)
        self._btn_check_remote.clicked.connect(self.check_remote)
        self._btn_sync.clicked.connect(self.sync_remote)
        self._btn_publish.clicked.connect(self.publish)
        self._btn_switch_branch.clicked.connect(self.on_switch_branch)
        self._btn_open_folder.clicked.connect(self._on_open_folder)
        self._btn_clone.clicked.connect(self._clone_repo)
        self._clone_url_input.returnPressed.connect(self._clone_repo)
        self._repo_combo.currentTextChanged.connect(self._on_repo_selected)

        self._init_repo_combo_selection()

        self._rebuild_repo_pane()
        self._update_label()
        self._load_branches()
        self.refresh_status()
        self._update_publish_enabled()
        self._restore_window_geometry()

    def _restore_window_geometry(self) -> None:
        geometry = self._settings.get_window_geometry()
        state = self._settings.get_window_state()

        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            self.resize(1000, 1200)

        if state is not None:
            self.restoreState(state)

    def closeEvent(self, event) -> None:
        self._settings.set_window_geometry(self.saveGeometry())
        self._settings.set_window_state(self.saveState())
        super().closeEvent(event)

    def _init_repo_combo_selection(self) -> None:
        if self._repo_root and self._repos_folder.exists():
            try:
                relative = self._repo_root.relative_to(self._repos_folder)
                if len(relative.parts) == 1:
                    repo_name = relative.parts[0]
                    idx = self._repo_combo.findText(repo_name)
                    if idx >= 0:
                        self._repo_combo.setCurrentIndex(idx)
            except ValueError:
                pass

    def _on_repo_selected(self, repo_name: str) -> None:
        if not repo_name:
            return

        repo_path = self._repos_folder / repo_name

        if not repo_path.exists():
            QMessageBox.warning(
                self,
                "Folder not found",
                f"The folder '{repo_name}' no longer exists in REPOS.",
            )
            self._repo_combo._refresh_items()
            return

        if not is_git_repo(repo_path):
            QMessageBox.warning(
                self,
                "Not a Git repo",
                f"'{repo_name}' does not appear to be a Git repository.",
            )
            return

        self._repo_root = repo_path
        self._settings.set_repo_root(str(self._repo_root))
        self._rebuild_repo_pane()
        self._update_label()
        self._sync_label.setText("Remote: (unknown)")
        self._load_branches()
        self.refresh_status()
        self._update_publish_enabled()

    def _clone_repo(self) -> None:
        url = self._clone_url_input.text().strip()
        if not url:
            QMessageBox.warning(self, "Clone", "Please enter a repository URL.")
            return

        self._clone_status_label.setText("Cloning...")
        self._btn_clone.setEnabled(False)
        self._clone_url_input.setEnabled(False)

        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()

        try:
            cloned_path = clone_repo(url, self._repos_folder)
        except GitError as e:
            self._clone_status_label.setText("Failed")
            QMessageBox.critical(self, "Clone failed", str(e))
            return
        except Exception as e:
            self._clone_status_label.setText("Failed")
            QMessageBox.critical(self, "Clone failed", str(e))
            return
        finally:
            self._btn_clone.setEnabled(True)
            self._clone_url_input.setEnabled(True)

        self._clone_status_label.setText("Done!")
        self._clone_url_input.clear()

        self._repo_combo._refresh_items()
        repo_name = cloned_path.name
        idx = self._repo_combo.findText(repo_name)
        if idx >= 0:
            self._repo_combo.setCurrentIndex(idx)

        QMessageBox.information(
            self,
            "Clone successful",
            f"Repository cloned to:\n{cloned_path}",
        )

    def _update_label(self) -> None:
        self._repo_label.setText(f"Repo Working Copy: {str(self._repo_root) if self._repo_root else '(not set)'}")

    def _clear_repo_container(self) -> None:
        while self._repo_container_layout.count():
            item = self._repo_container_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                if isinstance(w, FilePane):
                    w.cleanup()
                w.deleteLater()

    def _rebuild_repo_pane(self) -> None:
        self._clear_repo_container()
        self._right_pane = None

        if self._repo_root and self._repo_root.exists():
            self._right_pane = FilePane(PaneConfig(self._repo_root, allow_writes=True))
            self._right_pane.request_refresh.connect(self._on_repo_changed)
            self._repo_container_layout.addWidget(self._right_pane)
        else:
            placeholder = QLabel("Select a repository from the dropdown or clone a new one to get started.")
            placeholder.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self._repo_container_layout.addWidget(placeholder)

    def _on_repo_changed(self) -> None:
        self.refresh_status()
        self._update_publish_enabled()

    def _load_branches(self) -> None:
        self._branch_combo.clear()
        self._branch_label.setText("Branch: (unknown)")
        if not self._repo_root:
            self._branch_combo.setEnabled(False)
            self._btn_switch_branch.setEnabled(False)
            return

        try:
            b = get_branches(self._repo_root)
        except Exception:
            self._branch_combo.setEnabled(False)
            self._btn_switch_branch.setEnabled(False)
            return

        self._branch_combo.setEnabled(True)
        self._btn_switch_branch.setEnabled(True)

        local_set = set(b.local)
        remote_simple = []
        for r in b.remote:
            if r.startswith("origin/"):
                name = r.split("/", 1)[1]
                if name not in local_set:
                    remote_simple.append(name)

        items = b.local + [f"{name} (remote)" for name in remote_simple]
        for it in items:
            self._branch_combo.addItem(it)

        self._branch_label.setText(f"Branch: {b.current}")

        idx = -1
        for i in range(self._branch_combo.count()):
            if self._branch_combo.itemText(i) == b.current:
                idx = i
                break
        if idx >= 0:
            self._branch_combo.setCurrentIndex(idx)

    def refresh_status(self) -> None:
        if not self._repo_root:
            self._pending.set_text("Select a repository first.")
            return
        try:
            text = format_status_for_display(self._repo_root)
        except Exception as e:
            self._pending.set_text(str(e))
            return
        self._pending.set_text(text)

    def check_remote(self) -> None:
        if not self._repo_root:
            QMessageBox.warning(self, "Missing repo", "Select a repository first.")
            return
        try:
            fetch(self._repo_root)
            state = get_remote_state(self._repo_root)
            dirty = is_dirty(self._repo_root)
        except Exception as e:
            QMessageBox.critical(self, "Remote check failed", str(e))
            return

        if not state.has_upstream:
            self._sync_label.setText("Remote: no upstream")
        else:
            if state.diverged:
                self._sync_label.setText(f"Remote: diverged (ahead {state.ahead}, behind {state.behind})")
            else:
                self._sync_label.setText(f"Remote: ahead {state.ahead}, behind {state.behind}")

        if dirty:
            self._sync_label.setText(self._sync_label.text() + " | local edits")

        self._update_publish_enabled()

    def _update_publish_enabled(self) -> None:
        if not self._repo_root:
            self._btn_publish.setEnabled(False)
            return
        try:
            state = get_remote_state(self._repo_root)
        except Exception:
            self._btn_publish.setEnabled(True)
            return
        if state.has_upstream and (state.behind > 0 or state.diverged):
            self._btn_publish.setEnabled(False)
        else:
            self._btn_publish.setEnabled(True)

    def _on_open_folder(self) -> None:
        if self._repo_root and self._repo_root.is_dir():
            os.startfile(self._repo_root)

    def on_switch_branch(self) -> None:
        if not self._repo_root:
            QMessageBox.warning(self, "Missing repo", "Select a repository first.")
            return

        selection = (self._branch_combo.currentText() or "").strip()
        if not selection:
            return

        target = selection
        is_remote = False
        if selection.endswith("(remote)"):
            is_remote = True
            target = selection[:-8].strip()

        try:
            current = get_branches(self._repo_root).current
        except Exception:
            current = ""

        if target == current:
            return

        dirty = False
        try:
            dirty = is_dirty(self._repo_root)
        except Exception:
            dirty = False

        allow_stash = False
        if dirty:
            resp = QMessageBox.question(
                self,
                "Switch Branch",
                "You have local uncommitted edits.\n\n"
                "Switching branches safely requires stashing those edits first.\n\n"
                "Proceed with stash → switch → re-apply?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if resp != QMessageBox.Yes:
                return
            allow_stash = True

        if is_remote:
            try:
                fetch(self._repo_root)
            except Exception:
                pass

        try:
            new_branch = switch_branch(self._repo_root, target, allow_stash=allow_stash)
        except GitError as e:
            QMessageBox.critical(self, "Switch failed", str(e))
            self.refresh_status()
            self.check_remote()
            self._load_branches()
            return
        except Exception as e:
            QMessageBox.critical(self, "Switch failed", str(e))
            self.refresh_status()
            self.check_remote()
            self._load_branches()
            return

        self._branch_label.setText(f"Branch: {new_branch}")
        self._sync_label.setText("Remote: (unknown)")
        self._rebuild_repo_pane()
        self._load_branches()
        self.refresh_status()
        self._update_publish_enabled()

    def sync_remote(self) -> None:
        if not self._repo_root:
            QMessageBox.warning(self, "Missing repo", "Select a repository first.")
            return

        try:
            fetch(self._repo_root)
            state = get_remote_state(self._repo_root)
            dirty = is_dirty(self._repo_root)
        except Exception as e:
            QMessageBox.critical(self, "Sync check failed", str(e))
            return

        if not state.has_upstream:
            QMessageBox.information(self, "Sync", "No upstream tracking branch is configured; nothing to sync automatically.")
            return

        if state.behind == 0 and not state.diverged:
            QMessageBox.information(self, "Sync", "Already up to date with remote.")
            self.check_remote()
            return

        if state.diverged:
            msg = (
                f"Local and remote have diverged.\n\n"
                f"Local commits ahead: {state.ahead}\n"
                f"Remote commits behind: {state.behind}\n\n"
                f"Recommended: Sync allowing a merge.\n"
                f"Your local uncommitted edits will be preserved."
            )
            buttons = QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes
            resp = QMessageBox.question(self, "Sync (Diverged)", msg + "\n\nProceed with Sync (Allow Merge)?", buttons, QMessageBox.StandardButton.Cancel)
            if resp != QMessageBox.StandardButton.Yes:
                return
            allow_merge = True
        else:
            if dirty:
                msg = (
                    f"Remote has updates (behind: {state.behind}).\n\n"
                    f"You also have local uncommitted edits.\n\n"
                    f"The safest sync will temporarily stash your local edits, pull updates, then re-apply your edits."
                )
                resp = QMessageBox.question(self, "Sync", msg + "\n\nProceed?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if resp != QMessageBox.Yes:
                    return
            allow_merge = False

        try:
            result = safe_sync(self._repo_root, allow_merge=allow_merge)
        except GitError as e:
            QMessageBox.critical(self, "Sync failed", str(e))
            self.refresh_status()
            self.check_remote()
            self._load_branches()
            return
        except Exception as e:
            QMessageBox.critical(self, "Sync failed", str(e))
            self.refresh_status()
            self.check_remote()
            self._load_branches()
            return

        QMessageBox.information(self, "Sync", result)
        self.refresh_status()
        self.check_remote()
        self._load_branches()
        self._update_publish_enabled()

    def publish(self) -> None:
        if not self._repo_root:
            QMessageBox.warning(self, "Missing repo", "Select a repository first.")
            return

        try:
            fetch(self._repo_root)
            state = get_remote_state(self._repo_root)
        except Exception as e:
            QMessageBox.critical(self, "Publish pre-check failed", str(e))
            return

        if state.has_upstream and (state.behind > 0 or state.diverged):
            QMessageBox.warning(
                self,
                "Sync required",
                "Remote has new commits (or has diverged). Sync before publishing to avoid push rejection and conflicts.",
            )
            self.check_remote()
            return

        git_user_name, git_user_email = get_git_user_config(self._repo_root)

        dialog = PublishDialog(git_user_name, git_user_email, self)
        if dialog.exec() != QDialog.Accepted:
            return

        details = dialog.get_commit_details()

        try:
            publish_changes(
                self._repo_root,
                details["message"],
                dco_sign_off=details["dco_sign_off"],
                conventional_type=details["conventional_type"],
            )
        except Exception as e:
            QMessageBox.critical(self, "Publish failed", str(e))
            self.refresh_status()
            self.check_remote()
            self._load_branches()
            return

        QMessageBox.information(self, "Published", "Commit + push completed successfully.")
        self.refresh_status()
        self.check_remote()
        self._load_branches()
        self._update_publish_enabled()