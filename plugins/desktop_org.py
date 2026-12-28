import shutil
import streamlit as st
from datetime import datetime
from pathlib import Path
from core.memory import get_connection

# Clean category buckets by file extension
CATEGORIES = {
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".pptx", ".ppt", ".rtf"},
    "Spreadsheets_Data": {".csv", ".xlsx", ".xls", ".json", ".parquet", ".sql", ".db"},
    "Images": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp"},
    "Videos_Audio": {".mp4", ".mkv", ".avi", ".mov", ".mp3", ".wav", ".m4a"},
    "Code": {".py", ".js", ".ts", ".tsx", ".html", ".css", ".java", ".c", ".cpp", ".ipynb"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Installers": {".exe", ".msi", ".iso"},
}


def _classify(file_path: Path) -> str:
    ext = file_path.suffix.lower()
    for folder, exts in CATEGORIES.items():
        if ext in exts:
            return folder
    return "Other"


def _unique_dest(dest_dir: Path, filename: str) -> Path:
    """Prevents overwriting if a file with the same name already exists."""
    candidate = dest_dir / filename
    if not candidate.exists():
        return candidate
    stem, suffix = Path(filename).stem, Path(filename).suffix
    counter = 1
    while True:
        alt = dest_dir / f"{stem}_{counter}{suffix}"
        if not alt.exists():
            return alt
        counter += 1


def _scan_folder(target_dir: Path):
    """Returns a list of (src_path, category, dst_path) for top-level files only."""
    plan = []
    if not target_dir.exists() or not target_dir.is_dir():
        return plan
    for item in target_dir.iterdir():
        if item.is_file() and not item.name.startswith("."):
            cat = _classify(item)
            dst_dir = target_dir / cat
            plan.append((item, cat, dst_dir / item.name))
    return plan


def render_desktop_organizer():
    st.subheader("🗂️ Offline Desktop & Downloads Organizer")
    st.caption("Safely sort top-level files into folders with a Dry-Run Preview and full Undo.")

    default_downloads = str(Path.home() / "Downloads")
    default_desktop = str(Path.home() / "Desktop")

    preset = st.radio(
        "Quick Folder Select",
        ["Downloads", "Desktop", "Custom Path"],
        horizontal=True,
        key="org_preset",
    )
    if preset == "Downloads":
        folder_str = default_downloads
    elif preset == "Desktop":
        folder_str = default_desktop
    else:
        folder_str = st.text_input("Enter full folder path", value=default_downloads, key="org_custom")

    target_dir = Path(folder_str.strip())

    # -------- 1. Dry-Run Preview --------
    if st.button("🔍 Scan & Preview Plan (Safe Dry-Run)", key="org_scan"):
        if not target_dir.exists():
            st.error(f"Folder not found: `{target_dir}`")
        else:
            plan = _scan_folder(target_dir)
            st.session_state["org_plan"] = [(str(s), c, str(d)) for s, c, d in plan]
            st.session_state["org_target"] = str(target_dir)

    plan = st.session_state.get("org_plan")
    if plan is not None and st.session_state.get("org_target") == str(target_dir):
        if not plan:
            st.success("✨ This folder is already spotless—no loose files to move!")
        else:
            st.info(f"Found **{len(plan)}** loose files ready to organize:")
            counts = {}
            for _, cat, _ in plan:
                counts[cat] = counts.get(cat, 0) + 1
            st.markdown(" • ".join(f"**{k}:** `{v}`" for k, v in sorted(counts.items())))

            with st.expander("Preview every file move"):
                for src, cat, _ in plan:
                    st.markdown(f"- `{Path(src).name}` → **{cat}/**")

            if st.button("🚀 Apply Organization (Reversible)", key="org_apply"):
                batch_id = datetime.now().strftime("%Y%m%d_%H%M%S")
                moved = 0
                with get_connection() as conn:
                    for src_str, cat, _ in plan:
                        src = Path(src_str)
                        if not src.exists():
                            continue
                        dst_dir = target_dir / cat
                        dst_dir.mkdir(parents=True, exist_ok=True)
                        dst = _unique_dest(dst_dir, src.name)
                        shutil.move(str(src), str(dst))
                        conn.execute(
                            "INSERT INTO org_logs (batch_id, src_path, dst_path, moved_at) VALUES (?, ?, ?, ?)",
                            (batch_id, str(src), str(dst), datetime.now().isoformat()),
                        )
                        moved += 1
                st.session_state.pop("org_plan", None)
                st.success(f"✅ Organized **{moved}** files! Batch ID: `{batch_id}`")
                st.rerun()

    # -------- 2. One-Click Undo Last Batch --------
    st.divider()
    with get_connection() as conn:
        last = conn.execute(
            "SELECT batch_id, COUNT(*) AS cnt, MAX(moved_at) AS ts FROM org_logs GROUP BY batch_id ORDER BY batch_id DESC LIMIT 1"
        ).fetchone()

    if last:
        st.markdown(f"**Last Move Batch:** `{last['batch_id']}` ({last['cnt']} files)")
        if st.button("↩️ Undo Last Organization", key="org_undo"):
            restored = 0
            with get_connection() as conn:
                rows = conn.execute(
                    "SELECT id, src_path, dst_path FROM org_logs WHERE batch_id = ?",
                    (last["batch_id"],),
                ).fetchall()
                for r in rows:
                    dst = Path(r["dst_path"])
                    src = Path(r["src_path"])
                    if dst.exists():
                        src.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(dst), str(src))
                        restored += 1
                    conn.execute("DELETE FROM org_logs WHERE id = ?", (r["id"],))
            st.success(f"↩️ Restored **{restored}** files back to their original locations!")
            st.rerun()
    else:
        st.caption("No organization history yet.")