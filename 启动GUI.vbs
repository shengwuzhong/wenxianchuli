' KCI 解析工作台 (Tk 桌面版) 的无黑框启动器
'
' 为什么不是 .bat: 双击 .bat 时 Windows 一定先给 cmd.exe 开一个控制台窗口,
' 即使里面只写 `start "" pyw -3.11 gui.py`, 那个黑框也会闪约 0.5 秒(实测 70ms 出现、569ms 消失)。
' .vbs 由 wscript.exe(GUI 子系统)执行, 再用 pyw 起 pythonw.exe, 整条链上没有 console 子系统进程,
' 所以一个窗口都不会出现。
'
' 2026-12-03 新增。原 启动GUI.bat 未改动, 仍可用。
Option Explicit

Dim sh, fso, here, cmd
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

' 以脚本所在目录为工作目录(等价于 .bat 里的 cd /d %~dp0)
here = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = here

cmd = "pyw -3.11 gui.py"

On Error Resume Next
sh.Run cmd, 0, False          ' 0 = 隐藏窗口; False = 不等待
If Err.Number <> 0 Then
    MsgBox "启动失败: " & Err.Description & vbCrLf & vbCrLf & _
           "请确认 Python 3.11 的 pyw 启动器在 PATH 中。", 16, "KCI 解析工作台"
End If
