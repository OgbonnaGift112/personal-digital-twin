import re
import streamlit as st
from pathlib import Path
from google import genai
from google.genai import types
from core.router import GEMINI_API_KEY, GEMINI_FAST_MODEL, GEMINI_HEAVY_MODEL

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _sanitize_filename(name: str, ext: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_\- ]+", "", name).strip().lower()
    clean = re.sub(r"\s+", "_", clean)
    clean = clean[:55] or "screenshot_renamed"
    return f"{clean}{ext}"


def _suggest_name(img_path: Path) -> str:
    if not GEMINI_API_KEY:
        return img_path.name

    client = genai.Client(api_key=GEMINI_API_KEY)
    img_bytes = img_path.read_bytes()
    mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
    prompt = (
        "Look at this screenshot and give a short, descriptive filename (3 to 6 words, "
        "lowercase letters and underscores only, no file extension, no extra text). "
        "Example: streamlit_sidebar_css_error"
    )

    for model in (GEMINI_FAST_MODEL, GEMINI_HEAVY_MODEL):
        try:
            resp = client.models.generate_content(
                model=model,
                contents=[types.Part.from_bytes(data=img_bytes, mime_type=mime), prompt],
            )
            raw = (resp.text or "").strip().splitlines()[0]
            return _sanitize_filename(raw, img_path.suffix.lower())
        except Exception:
            continue

    return img_path.name


def _unique_path(folder: Path, filename: str) -> Path:
    candidate = folder / filename
    if not candidate.exists():
        return candidate
    stem, suffix = Path(filename).stem, Path(filename).suffix
    i = 1
    while True:
        alt = folder / f"{stem}_{i}{suffix}"
        if not alt.exists():
            return alt
        i += 1


def render_screenshot_renamer():
    st.subheader("📸 Screenshot Vision Renamer")
    st.caption("Scans messy screenshots with Gemini Vision and renames them based on what's inside.")

    default_dir = str(Path.home() / "Pictures" / "Screenshots")
    if not Path(default_dir).exists():
        default_dir = str(Path.home() / "Desktop")

    folder_str = st.text_input("Screenshots Folder Path", value=default_dir, key="ss_folder")
    limit = st.slider("Max screenshots to scan at once", 1, 15, 5, key="ss_limit")
    target_dir = Path(folder_str.strip())

    if st.button("🔍 Scan & Suggest Smart Names", key="ss_scan"):
        if not target_dir.exists():
            st.error(f"Folder not found: `{target_dir}`")
        else:
            files = sorted(
                [p for p in target_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )[:limit]

            if not files:
                st.info("No image files found in this folder.")
            else:
                suggestions = []
                with st.spinner(f"Reading {len(files)} screenshot(s) with Gemini Vision..."):
                    for f in files:
                        suggested = _suggest_name(f)
                        suggestions.append({"old_path": str(f), "old_name": f.name, "new_name": suggested})
                st.session_state["ss_suggestions"] = suggestions
                st.session_state["ss_target"] = str(target_dir)

    suggestions = st.session_state.get("ss_suggestions")
    if suggestions and st.session_state.get("ss_target") == str(target_dir):
        st.markdown("### Preview & Edit Names")
        updated = []
        for idx, item in enumerate(suggestions):
            c1, c2 = st.columns([1, 2])
            with c1:
                if Path(item["old_path"]).exists():
                    st.image(item["old_path"], width=150)
            with c2:
                st.caption(f"Current: `{item['old_name']}`")
                new_val = st.text_input("New name", value=item["new_name"], key=f"ss_new_{idx}", label_visibility="collapsed")
                updated.append((item["old_path"], new_val.strip()))

        if st.button("🚀 Apply All Renames", key="ss_apply"):
            renamed_count = 0
            for old_path_str, new_name in updated:
                old_path = Path(old_path_str)
                if not old_path.exists() or not new_name or new_name == old_path.name:
                    continue
                if not new_name.lower().endswith(old_path.suffix.lower()):
                    new_name = f"{new_name}{old_path.suffix.lower()}"
                dest = _unique_path(old_path.parent, new_name)
                old_path.rename(dest)
                renamed_count += 1
            st.session_state.pop("ss_suggestions", None)
            st.success(f"✅ Renamed **{renamed_count}** screenshot(s)!")
            st.rerun()