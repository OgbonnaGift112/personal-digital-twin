import os
import json
import random
import threading
import time
import streamlit as st
from datetime import datetime
from pathlib import Path
from google import genai
from google.genai import types
from core.memory import get_connection
from core.router import GEMINI_API_KEY, GEMINI_HEAVY_MODEL, GEMINI_FAST_MODEL, ask_llm

IMG_DIR = Path(__file__).resolve().parent.parent / "data" / "comic_images"
IMG_DIR.mkdir(parents=True, exist_ok=True)

# Background scan state (persists across Streamlit reruns and tab switches)
_SCAN_LOCK = threading.Lock()
_SCAN_STATE = {
    "running": False,
    "done": 0,
    "total": 0,
    "current": "",
    "added": [],
    "errors": [],
}


def _analyze_comic_image(image_bytes: bytes, mime_type: str) -> list[dict]:
    """Uses Gemini Vision to extract ALL comic titles, types, genres, and synopses from a screenshot."""
    if not GEMINI_API_KEY:
        return [{"title": "Unknown Title", "media_type": "manga", "genres": "", "synopsis": "No Gemini API key set."}]

    client = genai.Client(api_key=GEMINI_API_KEY)
    prompt = (
        "Extract EVERY comic, manhwa, manhua, manga, or series title visible in this image. "
        "Do NOT return just one title—return ALL of them. "
        'Return ONLY valid JSON as a list of objects, where each object has keys: '
        '"title" (string), "media_type" ("manga", "manhua", "manhwa", or "comic"), '
        '"genres" (comma-separated lowercase tags, max 4), '
        '"synopsis" (1 sentence if known or visible, otherwise empty string).'
    )

    for model in (GEMINI_FAST_MODEL, GEMINI_HEAVY_MODEL):
        try:
            resp = client.models.generate_content(
                model=model,
                contents=[
                    types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                    prompt,
                ],
            )
            raw = (resp.text or "").strip().strip("`").replace("json\n", "", 1).strip()
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return [parsed]
            if isinstance(parsed, list) and parsed:
                return parsed
        except Exception:
            continue

    return [{"title": "Untitled Comic", "media_type": "manga", "genres": "action", "synopsis": "Could not auto-parse image."}]


def _enrich_metadata(title: str, existing_genres: str, existing_synopsis: str) -> dict:
    """Asks the LLM to fill in or clean up genres and a crisp synopsis."""
    res = ask_llm(
        prompt=(
            f"Give concise metadata for the comic/manga/manhua titled '{title}'. "
            f"Current genres: {existing_genres}. Current synopsis: {existing_synopsis}. "
            'Return ONLY valid JSON with keys: "genres" (comma-separated lowercase tags, max 4), '
            '"synopsis" (1-2 sentences).'
        ),
        task="light",
    )
    try:
        raw = res["text"].strip().strip("`").replace("json\n", "", 1).strip()
        return json.loads(raw)
    except Exception:
        return {"genres": existing_genres, "synopsis": existing_synopsis}


def _update_tag_scores(genres_str: str, delta: int):
    if not genres_str:
        return
    with get_connection() as conn:
        for raw_tag in genres_str.split(","):
            tag = raw_tag.strip().lower()
            if not tag:
                continue
            row = conn.execute("SELECT score FROM comic_tag_scores WHERE tag = ?", (tag,)).fetchone()
            if row:
                conn.execute("UPDATE comic_tag_scores SET score = ? WHERE tag = ?", (row["score"] + delta, tag))
            else:
                conn.execute("INSERT INTO comic_tag_scores (tag, score) VALUES (?, ?)", (tag, delta))


def _get_disliked_tags(threshold: int = -2) -> set:
    with get_connection() as conn:
        rows = conn.execute("SELECT tag FROM comic_tag_scores WHERE score <= ?", (threshold,)).fetchall()
        return {r["tag"] for r in rows}


def _background_scan_worker(items: list[tuple[str, bytes, str]]):
    """Scans multiple images in a background thread so switching tabs/apps never interrupts the work."""
    with _SCAN_LOCK:
        _SCAN_STATE["running"] = True
        _SCAN_STATE["done"] = 0
        _SCAN_STATE["total"] = len(items)
        _SCAN_STATE["current"] = ""
        _SCAN_STATE["added"] = []
        _SCAN_STATE["errors"] = []

    for filename, img_bytes, mime_type in items:
        with _SCAN_LOCK:
            _SCAN_STATE["current"] = filename
        try:
            save_path = IMG_DIR / f"{int(datetime.now().timestamp())}_{filename}"
            save_path.write_bytes(img_bytes)

            extracted_list = _analyze_comic_image(img_bytes, mime_type)
            for info in extracted_list:
                title = (info.get("title") or "Untitled").strip()
                if not title:
                    continue
                with get_connection() as conn:
                    conn.execute(
                        """INSERT INTO comic_catalogue
                           (title, media_type, genres, synopsis, image_path, created_at)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (
                            title,
                            info.get("media_type", "manga"),
                            info.get("genres", ""),
                            info.get("synopsis", ""),
                            str(save_path),
                            datetime.now().isoformat(),
                        ),
                    )
                with _SCAN_LOCK:
                    _SCAN_STATE["added"].append(title)
        except Exception as e:
            with _SCAN_LOCK:
                _SCAN_STATE["errors"].append(f"{filename}: {e}")
        finally:
            with _SCAN_LOCK:
                _SCAN_STATE["done"] += 1

    with _SCAN_LOCK:
        _SCAN_STATE["running"] = False
        _SCAN_STATE["current"] = ""


def render_comic_vault():
    st.subheader("📚 Manga / Manhua / Comic Visual Vault & Lottery Box")

    # Background scan status banner (survives tab switches)
    with _SCAN_LOCK:
        running = _SCAN_STATE["running"]
        done = _SCAN_STATE["done"]
        total = _SCAN_STATE["total"]
        current = _SCAN_STATE["current"]
        added = list(_SCAN_STATE["added"])
        errors = list(_SCAN_STATE["errors"])

    if running:
        st.info(
            f"⏳ Scanning in background: **{done}/{total}** image(s) done — reading `{current}`. "
            "You can switch tabs or apps safely!"
        )
        if total > 0:
            st.progress(done / total)
        if st.button("🔄 Refresh Progress", key="btn_refresh_scan"):
            st.rerun()
    elif total > 0:
        st.success(f"✅ Last background scan finished: added **{len(added)}** comic(s) from **{total}** image(s).")
        if added:
            with st.expander(f"Added titles ({len(added)})"):
                for t in added:
                    st.markdown(f"- {t}")
        if errors:
            with st.expander(f"⚠️ Errors ({len(errors)})"):
                for err in errors:
                    st.error(err)

    # -------- 1. Add by Screenshot (Multi-Image Background Vision) or Manual Entry --------
    with st.expander("➕ Add Comic via Screenshot or Title", expanded=True):
        uploaded_files = st.file_uploader(
            "Upload one or more comic pages or recommendation screenshots",
            type=["png", "jpg", "jpeg", "webp"],
            accept_multiple_files=True,
            key="comic_upload",
        )
        if uploaded_files:
            cols_preview = st.columns(min(len(uploaded_files), 4))
            for idx, f in enumerate(uploaded_files):
                with cols_preview[idx % len(cols_preview)]:
                    st.image(f, width=180, caption=f.name)

            if not running and st.button(
                f"🔍 Scan {len(uploaded_files)} Image(s) & Save to Vault",
                key="btn_scan_comic",
            ):
                payload = [(f.name, f.getvalue(), f.type or "image/png") for f in uploaded_files]
                t = threading.Thread(target=_background_scan_worker, args=(payload,), daemon=True)
                t.start()
                st.toast("Background scan started! You can switch tabs freely.")
                time.sleep(0.2)
                st.rerun()

        with st.form("manual_comic", clear_on_submit=True):
            c1, c2 = st.columns([2, 1])
            m_title = c1.text_input("Or add by title directly", placeholder="e.g., Solo Leveling")
            m_type = c2.selectbox("Type", ["manga", "manhua", "manhwa", "comic"])
            m_genres = st.text_input("Genres (comma-separated)", placeholder="action, fantasy, system")
            if st.form_submit_button("Add to Vault") and m_title.strip():
                with st.spinner("Fetching synopsis..."):
                    enriched = _enrich_metadata(m_title.strip(), m_genres, "")
                with get_connection() as conn:
                    conn.execute(
                        """INSERT INTO comic_catalogue
                           (title, media_type, genres, synopsis, image_path, created_at)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (
                            m_title.strip(),
                            m_type,
                            enriched.get("genres", m_genres),
                            enriched.get("synopsis", ""),
                            "",
                            datetime.now().isoformat(),
                        ),
                    )
                st.success(f"Added **{m_title.strip()}**!")
                st.rerun()

    # -------- 2. Lottery Box Picker (Auto-filters Disliked Tags) --------
    st.divider()
    st.markdown("### 🎲 Comic Lottery Box")
    disliked_tags = _get_disliked_tags(threshold=-2)
    if disliked_tags:
        st.caption(f"Auto-hiding tags you dislike: `{', '.join(sorted(disliked_tags))}`")

    with get_connection() as conn:
        pool = conn.execute(
            "SELECT * FROM comic_catalogue WHERE status IN ('unread', 'reading') ORDER BY id DESC"
        ).fetchall()

    # Filter out titles dominated by disliked tags
    eligible = []
    for row in pool:
        row_tags = {t.strip().lower() for t in (row["genres"] or "").split(",") if t.strip()}
        if not (row_tags and row_tags.issubset(disliked_tags)):
            eligible.append(row)

    if st.button("🎲 Pull a Random Comic from the Box", key="btn_lottery"):
        if not eligible:
            st.warning("Your lottery box is empty! Add a comic above.")
        else:
            st.session_state["lottery_pick_id"] = random.choice(eligible)["id"]

    pick_id = st.session_state.get("lottery_pick_id")
    if pick_id:
        picked = next((r for r in eligible if r["id"] == pick_id), None)
        if picked:
            st.success(f"**Tonight's Pick:** {picked['title']} (`{picked['media_type']}`)")
            if picked["genres"]:
                st.markdown(f"**Genres:** `{picked['genres']}`")
            if picked["synopsis"]:
                st.markdown(picked["synopsis"])
            if picked["image_path"] and os.path.exists(picked["image_path"]):
                st.image(picked["image_path"], width=220)

    # -------- 3. Full Catalogue with Comments & Like/Dislike Pruning --------
    st.divider()
    st.markdown("### 🗂️ Your Catalogue & Taste Feedback")
    with get_connection() as conn:
        all_comics = conn.execute("SELECT * FROM comic_catalogue ORDER BY id DESC").fetchall()

    if not all_comics:
        st.info("No comics in your vault yet. Upload a screenshot above to start!")
        return

    for c in all_comics:
        badge = {
            "unread": "🟡 Unread",
            "reading": "🔵 Reading",
            "liked": "💚 Liked",
            "disliked": "🔴 Disliked",
            "archived": "⚫ Archived",
        }.get(c["status"], c["status"])
        with st.expander(f"{c['title']}  —  {badge}  ({c['media_type']})"):
            cols = st.columns([1, 3])
            with cols[0]:
                if c["image_path"] and os.path.exists(c["image_path"]):
                    st.image(c["image_path"], use_container_width=True)
                else:
                    st.caption("No image saved")
            with cols[1]:
                st.markdown(f"**Genres:** `{c['genres'] or 'none'}`")
                st.markdown(c["synopsis"] or "_No synopsis yet._")
                comment = st.text_input("Your comment", value=c["comment"] or "", key=f"cmt_{c['id']}")
                b1, b2, b3 = st.columns(3)
                if b1.button("👍 Like", key=f"like_{c['id']}"):
                    with get_connection() as conn:
                        conn.execute(
                            "UPDATE comic_catalogue SET status='liked', rating=1, comment=? WHERE id=?",
                            (comment, c["id"]),
                        )
                    _update_tag_scores(c["genres"], +1)
                    st.rerun()
                if b2.button("👎 Dislike", key=f"dis_{c['id']}"):
                    with get_connection() as conn:
                        conn.execute(
                            "UPDATE comic_catalogue SET status='disliked', rating=-1, comment=? WHERE id=?",
                            (comment, c["id"]),
                        )
                    _update_tag_scores(c["genres"], -1)
                    st.rerun()
                if b3.button("🗑️ Remove", key=f"rm_{c['id']}"):
                    with get_connection() as conn:
                        conn.execute("DELETE FROM comic_catalogue WHERE id=?", (c["id"],))
                    st.rerun()