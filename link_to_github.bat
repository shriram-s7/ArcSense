@echo off
cd /d "%~dp0"
if exist .git (echo Already linked to git. & git status -sb & pause & exit /b)
git init -b main
git remote add origin https://github.com/shriram-s7/arcsense
git fetch origin
git reset origin/main
git branch -u origin/main
echo.
echo Linked to https://github.com/shriram-s7/arcsense
git status -sb
pause
