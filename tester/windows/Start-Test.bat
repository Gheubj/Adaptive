@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
echo Adaptive GPU Tester - external validation package
echo No drivers, system settings, or unrelated processes will be changed.
echo Results remain local in Adaptive-Results.zip.
if not exist "payload\python-embedded-windows-x86_64\python.exe" (
  echo ERROR: reviewed portable Python payload is missing.
  exit /b 2
)
if not exist "payload\llama-cpp-cuda-windows-x86_64\llama-server.exe" (
  echo ERROR: reviewed CUDA runtime payload is missing.
  exit /b 2
)
echo Read windows\README_RU.md before continuing.
"payload\python-embedded-windows-x86_64\python.exe" -m adaptive_local.tester_launcher
endlocal
