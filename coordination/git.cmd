@echo off
rem Stable entry point for Git on this machine (Git is not on PATH).
rem Usage: coordination\git.cmd status
setlocal
set "GIT_BIN=D:\wb\WorkBuddy\resources\vendor\PortableGit\cmd\git.exe"
if defined GIT_EXE set "GIT_BIN=%GIT_EXE%"
if not exist "%GIT_BIN%" for /f "delims=" %%i in ('where git 2^>nul') do set "GIT_BIN=%%i"
"%GIT_BIN%" %*
endlocal
