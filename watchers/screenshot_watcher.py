import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from core.router import GEMINI_API_KEY, GEMINI_FAST_MODEL

POLL_SECONDS = 5
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
LOG_FILE = ROOT_DIR / "data" / "screenshot_watcher.log"

CANDIDATE_DIRS = [
    Path.home() / "Pictures" / "Screenshots",
    Path.home() / "OneDrive" / "Pictures" / "Screenshots",
]


def _log(msg: str):
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _find_screenshot_dir() -> Path | None:
    for d in CANDIDATE_DIRS:
        if d.exists():
            return d
    return None


def _suggest_name(img_path: Path) -> str | None:
    raw_bytes = img_path.read_bytes()
    prompt = (
        "Look at this screenshot and suggest a short, clean filename (3 to 6 words) "
        "describing what it shows. Use only lowercase letters, numbers, and underscores. "
        "Do NOT include the file extension or any extra text."
    )
    mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
    text = ""
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=GEMINI_API_KEY)
        resp = client.models.generate_content(
            model=GEMINI_FAST_MODEL,
            contents=[types.Part.from_bytes(data=raw_bytes, mime_type=mime), prompt],
        )
        text = resp.text or ""
    except ImportError:
        import google.generativeai as legacy_genai

        legacy_genai.configure(api_key=GEMINI_API_KEY)
        model = legacy_genai.GenerativeModel(GEMINI_FAST_MODEL)
        resp = model.generate_content([{"mime_type": mime, "data": raw_bytes}, prompt])
        text = resp.text or ""

    slug = re.sub(r"[^a-z0-9_]+", "_", text.strip().lower()).strip("_")[:50]
    if not slug:
        return None
    return f"{slug}{img_path.suffix.lower()}"


def _unique_path(folder: Path, filename: str) -> Path:
    dest = folder / filename
    if not dest.exists():
        return dest
    stem, suffix = dest.stem, dest.suffix
    i = 2
    while (folder / f"{stem}_{i}{suffix}").exists():
        i += 1
    return folder / f"{stem}_{i}{suffix}"


def run_screenshot_watcher():
    target_dir = _find_screenshot_dir()
    if not target_dir:
        _log(f"ERROR: Could not find Screenshots folder. Checked: {[str(d) for d in CANDIDATE_DIRS]}")
        return

    _log(f"Started watching: {target_dir} (every {POLL_SECONDS}s)")
    seen = {p.name for p in target_dir.iterdir() if p.is_file()}

    while True:
        try:
            for item in target_dir.iterdir():
                if not item.is_file() or item.suffix.lower() not in IMAGE_EXTS:
                    continue
                if item.name in seen:
                    continue

                time.sleep(1.5)  # let Windows finish writing the image
                _log(f"New screenshot detected: {item.name}")
                new_name = _suggest_name(item)
                if new_name and new_name != item.name:
                    dest = _unique_path(item.parent, new_name)
                    item.rename(dest)
                    seen.add(dest.name)
                    _log(f"RENAMED: {item.name} -> {dest.name}")
                else:
                    seen.add(item.name)
                    _log(f"Kept original name for: {item.name}")
        except Exception as e:
            _log(f"ERROR: {e}")

        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    try:
        run_screenshot_watcher()
    except KeyboardInterrupt:
        _log("Stopped cleanly.")