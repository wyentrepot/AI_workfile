@echo off
setlocal
set "BASE=%~dp0"
set "PYTHONPATH=%BASE%src;%PYTHONPATH%"
py -3 -m mclt_analyzer serve %*
if errorlevel 1 python -m mclt_analyzer serve %*
