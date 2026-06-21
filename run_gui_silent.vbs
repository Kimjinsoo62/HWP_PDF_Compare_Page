' HWP-PDF 비교 뷰어 — 커맨드(콘솔) 창 없이 실행하는 런처
' 더블클릭하면 검은 명령창 없이 GUI만 바로 뜬다(pythonw.exe 사용).
Option Explicit

Dim sh, fso, root, pyw, app, cmd
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

root = fso.GetParentFolderName(WScript.ScriptFullName)
pyw = root & "\.venv\Scripts\pythonw.exe"
app = root & "\gui_app.py"

If Not fso.FileExists(pyw) Then
    MsgBox "가상환경이 없습니다. 먼저 setup.bat 을 실행하세요.", vbCritical, "HWP-PDF 비교 뷰어"
    WScript.Quit 1
End If

sh.CurrentDirectory = root
' 0 = 창 숨김(콘솔 안 보임), False = 종료를 기다리지 않음
cmd = """" & pyw & """ """ & app & """"
sh.Run cmd, 0, False
