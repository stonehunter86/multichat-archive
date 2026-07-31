@echo off
REM SPDX-FileCopyrightText: 2026 Hanbai Han
REM SPDX-License-Identifier: GPL-3.0-or-later
rem ============================================================
rem [B3 build] MultiChatArchive, onedir flat layout (ruling 2026-07-11)
rem Usage: double-click, or run from any cwd (self-cd below).
rem Prereq: PyInstaller installed in project .venv (by Stone; CC offline).
rem Output: dist\MultiChatArchive\  (NOT in git; dist/build gitignored)
rem Icon: app.ico derived from ..\web\assets\app-icon.svg by make_icon.py
rem       (rerun: ..\..\.venv\Scripts\python.exe make_icon.py)
rem Layout: --contents-directory "." (inside spec) -- web\ and vendor\
rem       land beside the exe, so file:// ../vendor stays reachable (G2).
rem NOTE: ASCII only in .bat files (cmd parses cp936; project convention).
rem ============================================================
cd /d "%~dp0"
"..\..\.venv\Scripts\pyinstaller.exe" --noconfirm --distpath dist --workpath build MultiChatArchive.spec
echo.
echo Done: dist\MultiChatArchive\
