' run-hidden.vbs — launch a script fully hidden (window style 0), no console.
' Usage: wscript //nologo run-hidden.vbs "C:\path\to\start-pdstz.bat"
' Used by start-pdstz.bat when double-clicked, so the console window never appears.
Option Explicit
Dim ws, target, cmd
If WScript.Arguments.Count < 1 Then WScript.Quit 1
target = WScript.Arguments(0)
Set ws = CreateObject("WScript.Shell")
cmd = "cmd /c """ & target & """"
ws.Run cmd, 0, False
