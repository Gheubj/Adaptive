@echo off
setlocal EnableExtensions
set PYTHONUTF8=1
chcp 65001 >nul
cd /d "%~dp0.."
echo Adaptive GPU Tester - external validation package
echo No drivers, system settings, or unrelated processes will be changed.
echo Results remain local in Adaptive-Results.zip.
if not exist "runtime\python\python.exe" (
  echo ERROR: reviewed portable Python payload is missing.
  exit /b 2
)
if not exist "runtime\cuda13" (
  echo ERROR: reviewed CUDA runtime payload is missing.
  exit /b 2
)
echo Read windows\README_RU.md before continuing.
"runtime\python\python.exe" "windows\launcher.py"
set "TESTER_EXIT=%ERRORLEVEL%"
endlocal & exit /b %TESTER_EXIT%
