# OpenCode Session Manager

A small PySide6 app for managing OpenCode sessions per project folder.

## Why this exists

OpenCode has no way to un-archive a session from the UI — once a session is archived there is no list of archived sessions to pick from, and no button to bring one back. This app reads the OpenCode database (`~/.local/share/opencode/opencode.db`) directly and gives you a list of your sessions per project folder with archive / unarchive buttons, so a session can be brought back without hand-editing the database.

## Sub-sessions follow their main session

Story-kit runs sub-agents (datawriter, resolve, record, reviewer and similar), and each of those shows up as its own session in the database — but they are not separate work items. A session is a **sub-session** when it has a `parent_id` set; these are hidden from the list and archived/unarchived together with their main session. Archiving or unarchiving a main session cascades to every direct child of that session, so nothing is left half-archived.

## Usage

```powershell
python main.py        # or double-click run.bat
```

Requires Python 3.12 with PySide6 (`pip install PySide6`).

- The left panel lists the registered project folders — add or remove them there (sessions are matched by folder path; removing a folder never deletes sessions).
- The table shows each session's title, message count and last update time, plus its archived state (greyed out).
- Tick the checkboxes to select sessions, then Archive / Unarchive selected. Double-clicking is not needed — selection is via checkboxes.
- The detail panel under the table shows the full text of the selected session's last message.
- The ☀ button switches between day and night mode (same palettes as DAZ Package Manager).

## Layout

```
main.py        the app
theme.py       day/night palettes (shared with DAZ Package Manager)
run.bat        double-click launcher
projects.json  your registered folders (created on first run, not committed)
```
