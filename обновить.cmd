@echo off
chcp 65001 >nul
rem Обновить скиллы генератора идей до последней версии.
cd /d "%~dp0"
git pull --ff-only
if errorlevel 1 (echo Не получилось обновить. Покажите это окно разработчику.) else (echo Готово: скиллы обновлены.)
pause
