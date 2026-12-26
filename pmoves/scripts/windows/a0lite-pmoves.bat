@echo off
rem a0lite-pmoves - Windows shim; delegates to the canonical bash script
rem (launches Agent Zero Lite as its PMOVES node identity; see the script header)
rem Repo root baked at install time; Git Bash probed before PATH (WSL stub shadows it).
setlocal
rem REPO ROOT -- baked at install time, the launcher-root variable wins over it.
rem The installed shim in ~/.local/bin is a DELEGATE that sets that env and
rem calls THIS file, so the tracked template is what actually runs (see
rem UNIX_DELEGATE in pmoves/tools/install_tools.py for why a copy cannot be fixed).
rem
rem TWO PLAIN `set`s, NOT an if/else block: cmd.exe expands %VAR% while PARSING
rem a parenthesised block, so a root containing `)` -- C:\Program Files (x86) --
rem would close the block early.
set "REPO_ROOT=__PMOVES_REPO_ROOT__"
if defined PMOVES_LAUNCHER_ROOT set "REPO_ROOT=%PMOVES_LAUNCHER_ROOT%"
set "BASH="
if exist "%ProgramFiles%\Git\bin\bash.exe" set "BASH=%ProgramFiles%\Git\bin\bash.exe"
if not defined BASH if exist "%ProgramFiles(x86)%\Git\bin\bash.exe" set "BASH=%ProgramFiles(x86)%\Git\bin\bash.exe"
if not defined BASH set "BASH=bash"
pushd "%REPO_ROOT%"
"%BASH%" pmoves/scripts/a0lite-pmoves.sh %*
set "EC=%ERRORLEVEL%"
popd
exit /b %EC%
