@echo off
rem Start SurveyorCalibration. First run sets up Python 3.12 and the packages
rem inside this folder (.uv\python and .venv), so nothing depends on AppData.
cd /d "%~dp0"
set "UV_PYTHON_INSTALL_DIR=%~dp0.uv\python"

set "UV=uv"
where uv >nul 2>nul || set "UV=%USERPROFILE%\.local\bin\uv.exe"

if not exist ".venv\Scripts\python.exe" (
    echo First run: setting up Python 3.12 and packages. This takes a few minutes...
    "%UV%" venv --python 3.12 || goto :fail
    "%UV%" pip install -r requirements.txt || goto :fail
)

".venv\Scripts\python.exe" main.py %*
if errorlevel 1 (
    echo.
    echo SurveyorCalibration stopped with an error. See the message above.
    pause
)
exit /b

:fail
echo.
echo Setup failed. Check that uv is installed: https://docs.astral.sh/uv/
pause
exit /b 1
