@echo off
rem Stable entry point for Git on this machine.
rem 2026-12-04: restored with official MinGit 2.56.1 via winget (no admin).
rem Usage: coordination\git.cmd status
setlocal
set "GIT_BIN="
if defined GIT_EXE if exist "%GIT_EXE%" set "GIT_BIN=%GIT_EXE%"
if not defined GIT_BIN set "GIT_BIN=%LOCALAPPDATA%\Microsoft\WinGet\Packages\Git.MinGit_Microsoft.Winget.Source_8wekyb3d8bbwe\cmd\git.exe"
if not exist "%GIT_BIN%" for /f "delims=" %%i in ('where git 2^>nul') do set "GIT_BIN=%%i"
if not defined GIT_BIN (
  echo [git.cmd] Git not found. Install with: winget install --id Git.MinGit -e
  exit /b 9009
)
"%GIT_BIN%" %*
endlocal
