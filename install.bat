@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title Трафик-сторож — установка

rem «where python» здесь не годится: без Python Windows подставляет заглушку,
rem которая открывает Microsoft Store. Проверяем, что интерпретатор действительно работает.
python -c "import sys" >nul 2>nul
if errorlevel 1 goto nopython

echo Ставлю библиотеки для Трафик-сторожа: PyQt6 и psutil.
echo.
python -m pip install -r requirements.txt
if errorlevel 1 goto failed

echo.
echo Готово. Запускайте программу двойным щелчком по TrafficSentry.pyw
pause
exit /b 0

:nopython
echo Python не найден.
echo.
echo Установите его с https://www.python.org/downloads/ — при установке
echo отметьте «Add python.exe to PATH» — и запустите install.bat ещё раз.
echo.
echo Если Python уже установлен: откройте Параметры — Приложения — Дополнительные
echo параметры приложений — Псевдонимы выполнения приложений и выключите пункты
echo python.exe и python3.exe.
pause
exit /b 1

:failed
echo.
echo Не получилось установить библиотеки. Проверьте подключение к интернету
echo и сообщения выше, затем запустите install.bat ещё раз.
pause
exit /b 1
