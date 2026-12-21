@echo off
setlocal
python -X utf8 "%~dp0python\aow4.py" %*
exit /b %errorlevel%
