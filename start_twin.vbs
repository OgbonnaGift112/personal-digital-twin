Set WshShell = CreateObject("WScript.Shell")
projDir = "C:\Users\THE ROYAL-PRIESTHOOD\Projects\digital_twin"

' Start Streamlit bound to local Wi-Fi (hidden window, 0)
WshShell.Run "cmd /c cd /d """ & projDir & """ && .\venv\Scripts\streamlit.exe run app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true", 0, False

' Start Screen-Time Tracker silently (hidden window, 0)
WshShell.Run "cmd /c cd /d """ & projDir & """ && .\venv\Scripts\python.exe watchers\tracker.py", 0, False
' Start Automatic Screenshot Renamer silently (hidden window, 0)
WshShell.Run "cmd /c cd /d """ & projDir & """ && .\venv\Scripts\python.exe watchers\screenshot_watcher.py", 0, False
' Start Global Hotkey Pop-up (Ctrl+Alt+Space from any app)
WshShell.Run "cmd /c cd /d """ & projDir & """ && .\venv\Scripts\python.exe watchers\hotkey_launcher.py", 0, False