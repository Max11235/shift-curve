@echo off
rem One-command start (Windows): double-click or run start.bat
setlocal
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY ( where python >nul 2>nul && python -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul && set "PY=python" )
if not defined PY ( where python3 >nul 2>nul && set "PY=python3" )
if not defined PY (
  echo.
  echo Python 3.10 or newer was not found.
  echo Install it from https://www.python.org/downloads/windows/
  echo and tick "Add python.exe to PATH" on the first installer screen,
  echo then close this window and run start.bat again.
  echo.
  pause
  exit /b 1
)
echo Using: %PY%
if not exist .venv\Scripts\python.exe ( %PY% -m venv .venv || ( echo Could not create the virtual environment. & pause & exit /b 1 ) )
call .venv\Scripts\activate.bat
python -m pip install -q -r requirements.txt || ( echo Package install failed. & pause & exit /b 1 )
python seed.py
python app.py %*
pause
