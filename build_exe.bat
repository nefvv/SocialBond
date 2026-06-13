@echo off
REM ============================================================
REM  Build SocialBond into a single standalone Windows .exe.
REM  Requires Python 3.10+ installed. Run from the project root:
REM      build_exe.bat
REM  Output: dist\SocialBond.exe  (no Python needed to run it)
REM ============================================================
setlocal

python -m pip install --upgrade pyinstaller || goto :err

python -m PyInstaller --noconfirm --onefile --console --name SocialBond ^
  --add-data "web;web" ^
  --add-data "server\schema.sql;server" ^
  run.py || goto :err

echo.
echo ============================================================
echo  Done. Your app is at:  dist\SocialBond.exe
echo  Double-click it to launch the dashboard.
echo ============================================================
pause
exit /b 0

:err
echo.
echo Build failed. Make sure Python 3.10+ is installed and on PATH.
pause
exit /b 1
