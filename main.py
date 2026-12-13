#!/usr/bin/env python3
"""The window: mark, day and night, project folders and the session table."""
import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QVBoxLayout, QHBoxLayout, QListWidget,
    QPushButton, QTableWidget, QTableWidgetItem, QHeaderView, QLabel,
    QFileDialog, QMessageBox, QStatusBar, QWidget, QSizePolicy, QTextEdit, QFrame,
)

import theme

APP_NAME = "OpenCode Session Manager"
APP_ID = "opencode.SessionManager"

APP_DIR = Path(__file__).resolve().parent
PROJECTS_FILE = APP_DIR / "projects.json"
DB_PATH = Path.home() / ".local" / "share" / "opencode" / "opencode.db"

# Seed projects on first run (editable via the app).
DEFAULT_PROJECTS = [
    r"C:\Users\peter\Documents\Obsidian\WildPastures",
    r"X:\github\daz-package-manager",
]

MAX_LAST_MSG = 120


def normalize_path(p):
    return os.path.normcase(os.path.normpath(str(p).replace("/", os.sep)))


def load_projects():
    if PROJECTS_FILE.exists():
        try:
            data = json.loads(PROJECTS_FILE.read_text(encoding="utf-8"))
            return [str(p) for p in data.get("projects", [])]
        except Exception:
            pass
    projects = list(DEFAULT_PROJECTS)
    save_projects(projects)
    return projects


def save_projects(projects):
    PROJECTS_FILE.write_text(json.dumps({"projects": projects}, indent=2), encoding="utf-8")


def open_db():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"OpenCode database not found: {DB_PATH}")
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def fetch_sessions(conn, project_path):
    """Return sessions (dicts) for one project folder, newest first."""
    target = normalize_path(project_path)
    rows = conn.execute(
        "SELECT id, title, directory, time_created, time_updated, time_archived, parent_id FROM session_v2"
    ).fetchall()
    sessions = []
    for sid, title, directory, t_created, t_updated, t_archived, parent_id in rows:
        if parent_id is not None:
            continue  # sub-session (story-kit datawriter/reviewer/record/...) - hidden, archived with its parent
        if normalize_path(directory) != target:
            continue
        sessions.append({
            "id": sid,
            "title": title or "(untitled)",
            "time_created": t_created,
            "time_updated": t_updated,
            "time_archived": t_archived,
        })
    if not sessions:
        return []
    ids = [s["id"] for s in sessions]
    placeholders = ",".join("?" * len(ids))
    counts = {sid: n for sid, n in conn.execute(
        f"SELECT session_id, count(*) FROM message WHERE session_id IN ({placeholders}) GROUP BY session_id",
        ids,
    )}
    last_parts = {}
    try:
        for sid, data in conn.execute(
            f"SELECT session_id, data FROM (SELECT session_id, data, ROW_NUMBER() OVER (PARTITION BY session_id ORDER BY time_created DESC) AS rn FROM part WHERE session_id IN ({placeholders}) AND json_extract(data, '$.type') = 'text') WHERE rn = 1",
            ids,
        ):
            try:
                last_parts[sid] = json.loads(data).get("text", "")
            except Exception:
                pass
    except Exception:
        pass
    for s in sessions:
        s["messages"] = counts.get(s["id"], 0)
        s["last_message"] = last_parts.get(s["id"], "")
    sessions.sort(key=lambda s: s["time_updated"] or 0, reverse=True)
    return sessions


def set_archived(conn, session_id, archived):
    ts = int(time.time() * 1000) if archived else None
    child_ids = [r[0] for r in conn.execute("SELECT id FROM session_v2 WHERE parent_id=?", (session_id,))]
    ids = [session_id] + child_ids
    for table in ("session", "session_v2"):
        for sid in ids:
            conn.execute(f"UPDATE {table} SET time_archived=? WHERE id=?", (ts, sid))
    conn.commit()


def fmt_time(ms):
    if not ms:
        return "-"
    try:
        return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "-"


def clean_last_message(text):
    if not text:
        return "(no messages yet)"
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_LAST_MSG:
        return text[:MAX_LAST_MSG].rstrip() + "…"
    return text


class SessionManager(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1100, 680)
        self.projects = load_projects()
        self.sessions = []
        self.mode = theme.from_os()

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 6)
        root.setSpacing(6)

        # the mark: icon slot + name at the left of the action row
        top = QHBoxLayout()
        top.addWidget(self._mark(), 0, Qt.AlignVCenter)
        top.addStretch()
        self.theme_btn = QPushButton(theme.SUN)
        self.theme_btn.setToolTip(theme.TIPS[self.mode])
        self.theme_btn.setFixedWidth(46)
        self.theme_btn.clicked.connect(self.on_toggle_theme)
        top.addWidget(self.theme_btn, 0, Qt.AlignVCenter)
        root.addLayout(top)

        body = QHBoxLayout()
        body.setSpacing(8)

        # left panel: projects
        left = QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(QLabel("Project folders"))
        self.project_list = QListWidget()
        self.project_list.currentRowChanged.connect(self.on_project_changed)
        left.addWidget(self.project_list, 1)
        btn_row = QHBoxLayout()
        add_btn = QPushButton("Add…")
        add_btn.clicked.connect(self.on_add_project)
        remove_btn = QPushButton("Remove")
        remove_btn.clicked.connect(self.on_remove_project)
        btn_row.addWidget(add_btn)
        btn_row.addWidget(remove_btn)
        left.addLayout(btn_row)
        body.addLayout(left, 0)

        # right panel: sessions
        right = QVBoxLayout()
        right.setSpacing(6)
        self.path_label = QLabel("")
        self.path_label.setWordWrap(True)
        self.path_label.setStyleSheet("color: palette(mid); font-size: 11px;")
        right.addWidget(self.path_label)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["", "Title", "Messages", "Updated", "Archived"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.setColumnWidth(0, 34)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.itemChanged.connect(self.on_checkbox_changed)
        self.table.currentCellChanged.connect(self.on_cell_changed)
        right.addWidget(self.table, 1)

        self.detail_panel = QWidget()
        panel_layout = QVBoxLayout(self.detail_panel)
        panel_layout.setContentsMargins(0, 2, 0, 0)
        panel_layout.setSpacing(3)
        self.detail_caption = QLabel("LAST MESSAGE")
        self.detail_caption.setStyleSheet("color: palette(mid); font-size: 9px; font-weight: 600; letter-spacing: 1px;")
        panel_layout.addWidget(self.detail_caption)
        self.detail_edit = QTextEdit()
        self.detail_edit.setReadOnly(True)
        self.detail_edit.setFrameShape(QFrame.StyledPanel)
        self.detail_edit.setFixedHeight(84)
        self.detail_edit.setLineWrapMode(QTextEdit.WidgetWidth)
        self.detail_edit.setStyleSheet("QTextEdit { border: 1px solid palette(midlight); border-radius: 4px; background: palette(base); padding: 6px; }")
        panel_layout.addWidget(self.detail_edit)
        right.addWidget(self.detail_panel)

        action_row = QHBoxLayout()
        action_row.setSpacing(6)
        self.archive_btn = QPushButton("Archive selected")
        self.archive_btn.clicked.connect(lambda: self.on_toggle_checked(True))
        self.unarchive_btn = QPushButton("Unarchive selected")
        self.unarchive_btn.clicked.connect(lambda: self.on_toggle_checked(False))
        select_all_btn = QPushButton("Select all")
        select_all_btn.clicked.connect(lambda: self.set_all_checkboxes(True))
        clear_btn = QPushButton("Clear selection")
        clear_btn.clicked.connect(lambda: self.set_all_checkboxes(False))
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        for b in (self.archive_btn, self.unarchive_btn, select_all_btn, clear_btn):
            action_row.addWidget(b)
        action_row.addStretch()
        action_row.addWidget(refresh_btn)
        right.addLayout(action_row)
        body.addLayout(right, 1)
        root.addLayout(body, 1)

        self.status = QStatusBar()
        self.setStatusBar(self.status)

        for p in self.projects:
            self.project_list.addItem(p)
        if self.projects:
            self.project_list.setCurrentRow(0)
        else:
            self.path_label.setText("No project folders registered yet — click Add… to register one.")
            self.status.showMessage("Register a project folder to list its sessions.")

        self.theme_btn.setStyleSheet(
            f"QPushButton {{ border: 1px solid {theme.border_colour(self.mode)}; "
            f"border-radius: 4px; padding: 2px 0; }}"
        )

    # ---------- mark ----------
    def _mark(self) -> QWidget:
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(6, 1, 10, 7)
        row.setSpacing(7)
        name = QLabel(APP_NAME)
        name.setStyleSheet("font-weight: 600; font-size: 14pt;")
        name.setToolTip(APP_NAME)
        row.addWidget(name, 0, Qt.AlignVCenter)
        holder.setToolTip(APP_NAME)
        return holder

    def on_toggle_theme(self):
        self.mode = theme.toggle(self.mode)
        theme.apply(self.mode)
        theme.repolish()
        self.theme_btn.setToolTip(theme.TIPS[self.mode])
        self.theme_btn.setStyleSheet(
            f"QPushButton {{ border: 1px solid {theme.border_colour(self.mode)}; "
            f"border-radius: 4px; padding: 2px 0; }}"
        )

    # ---------- projects ----------
    def on_add_project(self):
        folder = QFileDialog.getExistingDirectory(self, "Select a project folder")
        if not folder:
            return
        if normalize_path(folder) in {normalize_path(p) for p in self.projects}:
            QMessageBox.information(self, "Already registered", "That folder is already registered.")
            return
        self.projects.append(folder)
        save_projects(self.projects)
        self.project_list.addItem(folder)
        self.project_list.setCurrentRow(self.project_list.count() - 1)

    def on_remove_project(self):
        row = self.project_list.currentRow()
        if row < 0:
            return
        folder = self.projects[row]
        reply = QMessageBox.question(
            self, "Remove project",
            f"Remove {folder} from the registered folders?\n(Sessions are not deleted.)",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        del self.projects[row]
        save_projects(self.projects)
        self.project_list.takeItem(row)
        if self.project_list.count() > 0:
            self.project_list.setCurrentRow(min(row, self.project_list.count() - 1))
        else:
            self.path_label.setText("No project folders registered yet — click Add… to register one.")
            self.table.setRowCount(0)

    def on_project_changed(self, row):
        if 0 <= row < len(self.projects):
            self.refresh()

    # ---------- sessions ----------
    def refresh(self):
        row = self.project_list.currentRow()
        if row < 0 or row >= len(self.projects):
            return
        folder = self.projects[row]
        self.path_label.setText(folder)
        try:
            conn = open_db()
            self.sessions = fetch_sessions(conn, folder)
            conn.close()
        except Exception as e:
            self.sessions = []
            self.status.showMessage(f"Error: {e}")
            return
        self.table.setRowCount(len(self.sessions))
        for i, s in enumerate(self.sessions):
            archived = bool(s["time_archived"])
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            check.setCheckState(Qt.Unchecked)
            title_item = QTableWidgetItem(s["title"])
            msg_item = QTableWidgetItem(str(s["messages"]))
            msg_item.setTextAlignment(Qt.AlignCenter)
            updated_item = QTableWidgetItem(fmt_time(s["time_updated"]))
            archived_item = QTableWidgetItem("Archived" if archived else "")
            for item in (title_item, msg_item, updated_item, archived_item):
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            if archived:
                for item in (title_item, msg_item, updated_item, archived_item):
                    item.setForeground(Qt.gray)
            self.table.setItem(i, 0, check)
            self.table.setItem(i, 1, title_item)
            self.table.setItem(i, 2, msg_item)
            self.table.setItem(i, 3, updated_item)
            self.table.setItem(i, 4, archived_item)
        self.status.showMessage(f"{len(self.sessions)} sessions · db: {DB_PATH}")
        self.update_buttons()
        self.on_row_selected(-1)

    def on_cell_changed(self, current, previous=None):
        if isinstance(current, int):
            row = current
        elif current is not None and hasattr(current, "row"):
            row = current.row()
        else:
            row = -1
        self.on_row_selected(row)

    def on_row_selected(self, row):
        if 0 <= row < len(self.sessions):
            s = self.sessions[row]
            self.detail_edit.setPlainText((s["last_message"] or "").strip() or "(no messages yet)")
        else:
            self.detail_edit.setPlainText("")

    def checked_rows(self):
        rows = []
        for i in range(self.table.rowCount()):
            item = self.table.item(i, 0)
            if item and item.checkState() == Qt.Checked:
                rows.append(i)
        return rows

    def update_buttons(self):
        n = len(self.checked_rows())
        self.archive_btn.setEnabled(n > 0)
        self.unarchive_btn.setEnabled(n > 0)

    def set_all_checkboxes(self, checked):
        for i in range(self.table.rowCount()):
            item = self.table.item(i, 0)
            if item:
                item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        self.update_buttons()

    def on_checkbox_changed(self, item):
        if item.column() == 0:
            self.update_buttons()

    def on_toggle_checked(self, archived):
        rows = self.checked_rows()
        if not rows:
            return
        try:
            conn = open_db()
            for i in rows:
                set_archived(conn, self.sessions[i]["id"], archived)
            conn.close()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not update sessions: {e}")
            return
        # keep the checked state across the refresh
        checked = set(rows)
        self.refresh()
        for i in checked:
            if i < self.table.rowCount():
                item = self.table.item(i, 0)
                if item:
                    item.setCheckState(Qt.Checked)
        self.update_buttons()


def hide_console() -> None:
    """Put the console away.

    Run from a terminal, Python opens one and leaves it behind the window for
    the whole session.  Nothing is printed there any more -- it all goes to
    the log -- so it is hidden rather than left sitting there. A console that
    was already open and holds other work is left alone: this only hides one
    this process owns.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        window = kernel32.GetConsoleWindow()
        if not window:
            return
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == kernel32.GetCurrentProcessId():
            user32.ShowWindow(window, 0)  # SW_HIDE
    except Exception:
        pass


def main():
    hide_console()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    theme.apply(theme.from_os())
    window = SessionManager()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
