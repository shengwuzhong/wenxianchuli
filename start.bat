@echo off
cd /d %~dp0
rem 2026-12-03: pythonw 启动, 避免常驻黑色控制台
start "" pythonw webapp.py
if errorlevel 1 pause
