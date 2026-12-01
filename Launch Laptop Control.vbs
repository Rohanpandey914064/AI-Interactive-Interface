Set WshShell = CreateObject("WScript.Shell")
appDir = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = appDir
pyw = "C:\Users\Smart-tech\AppData\Local\Programs\Python\Python312\pythonw.exe"
If Not CreateObject("Scripting.FileSystemObject").FileExists(pyw) Then pyw = "pythonw.exe"
WshShell.Run """" & pyw & """ """ & appDir & "\laptop_control.py""", 0, False
