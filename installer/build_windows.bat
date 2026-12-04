@echo off
rem Builds dist\ITVR-Asset-Management-Setup-<version>.exe. Run on Windows with Python and Inno Setup (iscc) installed.
cd /d "%~dp0.."
python -m venv build\venv || exit /b 1
build\venv\Scripts\pip install -q -r requirements.txt cheroot==10.0.1 pyinstaller || exit /b 1
build\venv\Scripts\pyinstaller --noconfirm --distpath dist --workpath build\pyi itvr-assets.spec || exit /b 1
for /f %%v in ('python installer\version.py') do set ITVR_VERSION=%%v
if "%ITVR_VERSION%"=="" (echo Could not read VERSION & exit /b 1)
echo Version: %ITVR_VERSION%
iscc /DAppVer=%ITVR_VERSION% installer\windows\itvr-assets.iss
