@echo off
setlocal
set "FACEKEY_ROOT=%~dp0"
set "PYTHONPATH=%FACEKEY_ROOT%src;%PYTHONPATH%"
set "FACEKEY_PYTHON=python"
if exist "%FACEKEY_ROOT%.venv\Scripts\python.exe" set "FACEKEY_PYTHON=%FACEKEY_ROOT%.venv\Scripts\python.exe"
if not defined FACEKEY_INSPECTOR_ENDPOINT set "FACEKEY_INSPECTOR_ENDPOINT=facekey-lab"
set "AVATAR=%FACEKEY_ROOT%experiments\avaturn_expression_v2\avaturn_lip_candidate_strict.glb"
set "REFERENCE=%FACEKEY_ROOT%experiments\video_references\oxfam_i_hear_you.mp4"
set "ANALYSIS=%FACEKEY_ROOT%experiments\video_references\oxfam_expression.jsonl"
if not exist "%AVATAR%" goto sample
if not exist "%REFERENCE%" goto sample
if not exist "%ANALYSIS%" goto sample
"%FACEKEY_PYTHON%" -m facekey.model_viewer.app --model "%AVATAR%" --video "%REFERENCE%" --analysis "%ANALYSIS%" --start-seconds 36 --loop-tracked
goto finished
:sample
"%FACEKEY_PYTHON%" -m facekey.model_viewer.app --model "%FACEKEY_ROOT%experiments\original_face\facekey_original.glb"
:finished
if errorlevel 1 pause
endlocal
