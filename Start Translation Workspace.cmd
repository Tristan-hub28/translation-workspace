@echo off
setlocal
where pythonw.exe >nul 2>nul
if not errorlevel 1 (
  python -c "import tkinter; import sys; sys.exit(sys.version_info < (3,10))" >nul 2>nul
  if not errorlevel 1 (
    start "" pythonw.exe "%~dp0launch.py"
    exit /b
  )
)
where pyw.exe >nul 2>nul
if not errorlevel 1 (
  py -3 -c "import tkinter; import sys; sys.exit(sys.version_info < (3,10))" >nul 2>nul
  if not errorlevel 1 (
    start "" pyw.exe -3 "%~dp0launch.py"
    exit /b
  )
)
echo Python 3.10 or later with Tkinter is required. See README.md.
pause
exit /b 1
