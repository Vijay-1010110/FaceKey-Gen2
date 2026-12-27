@echo off
setlocal
set "FACEKEY_ROOT=%~dp0"
set "PYTHONPATH=%FACEKEY_ROOT%src;%PYTHONPATH%"
if not defined FACEKEY_INSPECTOR_ENDPOINT set "FACEKEY_INSPECTOR_ENDPOINT=facekey-lab"
set "FACEKEY_PYTHON=python"
if exist "%FACEKEY_ROOT%.venv\Scripts\python.exe" set "FACEKEY_PYTHON=%FACEKEY_ROOT%.venv\Scripts\python.exe"
"%FACEKEY_PYTHON%" -m facekey.model_viewer.cli %*
exit /b %ERRORLEVEL%
