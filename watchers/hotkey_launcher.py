import subprocess
import webbrowser
import keyboard

APP_URL = "http://localhost:8501"
HOTKEY = "ctrl+alt+space"


def open_twin():
    try:
        # Opens in clean Chrome/Edge app mode if available, else default browser
        subprocess.Popen(
            f'start "" msedge --app={APP_URL}',
            shell=True,
        )
    except Exception:
        webbrowser.open(APP_URL)


if __name__ == "__main__":
    print(f"[Hotkey Launcher] Listening for {HOTKEY.upper()}...")
    keyboard.add_hotkey(HOTKEY, open_twin)
    keyboard.wait()