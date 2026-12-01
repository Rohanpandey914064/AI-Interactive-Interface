Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
appDir = "e:\Work project\ai-interactive-interface"
WshShell.CurrentDirectory = appDir
WshShell.Run "pythonw.exe """ & appDir & "\laptop_control.py""", 0, False
