@echo off
echo Stopping Digital Twin background processes...

:: Stop Streamlit server running on port 8501
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8501 ^| findstr LISTENING') do (
    taskkill /F /PID %%a >nul 2>&1
)

:: Stop the Screen-Time Tracker watcher
wmic process where "commandline like '%%watchers\\tracker.py%%'" delete >nul 2>&1
wmic process where "commandline like '%%watchers\\screenshot_watcher.py%%'" delete >nul 2>&1
wmic process where "commandline like '%%watchers\\hotkey_launcher.py%%'" delete >nul 2>&1

echo Done! All Digital Twin background processes have been stopped.
pause