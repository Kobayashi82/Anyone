Dim shell, scriptPath
Set shell = CreateObject("WScript.Shell")
scriptPath = Left(WScript.ScriptFullName, InStrRev(WScript.ScriptFullName, "\"))
shell.Run "powershell -ExecutionPolicy Bypass -File """ & scriptPath & "Anyone Worker - Close.ps1""", 0, True
