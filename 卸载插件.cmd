@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
if not exist "%~dp0launcher.py" (
  echo 接力已卸载，本机项目保留。
  pause
  exit /b 0
)
set "PY=%MF_WECHAT_PYTHON%"
if not exist "%PY%" set "PY=%LOCALAPPDATA%\Programs\DeepSeek Harness\resources\runtime\primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" set "PY=%ProgramFiles%\DeepSeek Harness\resources\runtime\primary-runtime\dependencies\python\python.exe"
if exist "%PY%" goto run
where.exe py.exe >nul 2>nul
if errorlevel 1 goto plain
py.exe -3 -B -X utf8 "%~dp0launcher.py" uninstall
goto finish
:plain
python.exe -B -X utf8 "%~dp0launcher.py" uninstall
goto finish
:run
"%PY%" -B -X utf8 "%~dp0launcher.py" uninstall
:finish
set "RC=%errorlevel%"
if "%RC%"=="9009" echo 请检查 DSH 内置 Python 或安装 Python 3.11 及以上版本 https://www.python.org/downloads/windows/
if "%RC%"=="0" if "uninstall"=="open" exit /b 0
pause
exit /b %RC%
