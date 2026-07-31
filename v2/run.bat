@echo off
REM SPDX-FileCopyrightText: 2026 Hanbai Han
REM SPDX-License-Identifier: GPL-3.0-or-later
rem [Open App] launch pywebview app via project .venv (pythonw = no console)
cd /d "%~dp0"
start "" "..\.venv\Scripts\pythonw.exe" app.py
