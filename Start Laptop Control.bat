@echo off
cd /d "%~dp0"
set "PYW=C:\Users\Smart-tech\AppData\Local\Programs\Python\Python312\pythonw.exe"
if not exist "%PYW%" set "PYW=pythonw.exe"
start "" "%PYW%" "%~dp0laptop_control.py"
