import email
import imaplib
import json
import os
from datetime import datetime
from email.header import decode_header
from pathlib import Path

import streamlit as st
from core.memory import get_connection, record_interest, get_learned_interests
from core.router import ask_llm

RESEARCH_DIR = Path(__file__).resolve().parent.parent / "data" / "research_handoffs"
RESEARCH_DIR.mkdir(parents=True, exist_ok=True)


def _ensure_research_tables():
    """Creates persistent SQLite tables so all interests, web discoveries, and briefs survive restarts."""
    with get_connection() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS mobile_llm_imports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_app TEXT DEFAULT 'mobile_llm',
                raw_text TEXT NOT NULL,
                extracted_topics TEXT DEFAULT '',
                imported_at TEXT NOT NULL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS web_discoveries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                interest_topic TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT DEFAULT '',
                snippet TEXT DEFAULT '',
                status TEXT DEFAULT 'new',
                discovered_at TEXT NOT NULL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS research_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                source_url TEXT DEFAULT '',
                brief_md TEXT NOT NULL,
                file_path TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )"""
        )


def _decode_str(val: str) -> str:
    if not val:
        return ""
    parts = decode_header(val)
    out = []
    for text, charset in parts:
        if isinstance(text, bytes):
            out.append(text.decode(charset or "utf-8", errors="replace"))
        else:
            out.append(text)
    return "".join(out).strip()


def _fetch_unread_emails(imap_host: str, user: str, app_password: str, limit: int = 8) -> list[dict]:
    mail = imaplib.IMAP4_SSL(imap_host)
    mail.login(user, app_password)
    mail.select("inbox")

    status, data = mail.search(None, "UNSEEN")
    if status != "OK" or not data[0]:
        mail.logout()
        return []

    ids = data[0].split()[-limit:][::-1]
    results = []
    for msg_id in ids:
        status, msg_data = mail.fetch(msg_id, "(RFC822.HEADER)")
        if status != "OK":
            continue
        msg = email.message_from_bytes(msg_data[0][1])
        results.append(
            {
                "id": msg_id.decode(),
                "subject": _decode_str(msg.get("Subject", "(No Subject)")),
                "from": _decode_str(msg.get("From", "Unknown")),
                "date": _decode_str(msg.get("Date", "")),
            }
        )
    mail.logout()
    return results


def _triage_emails_with_llm(emails: list[dict]) -> list[dict]:
    listing = "\n".join(
        f"{i+1}. From: {e['from']} | Subject: {e['subject']}"
        for i, e in enumerate(emails)
    )
    prompt = (
        "Classify each email below into one category: 'action', 'opportunity', 'newsletter', or 'ignore'. "
        "Also give a short 5-8 word reason.\n"
        'Return ONLY a valid JSON list of objects with keys: "index" (1-based int), "category", "reason".\n\n'
        f"Emails:\n{listing}"
    )
    res = ask_llm(prompt=prompt, task="light")
    try:
        raw = res["text"].strip().strip("`").replace("json\n", "", 1).strip()
        parsed = json.loads(raw)
        by_idx = {item["index"]: item for item in parsed if isinstance(item, dict)}
        for i, e in enumerate(emails, start=1):
            info = by_idx.get(i, {})
            e["category"] = info.get("category", "action")
            e["reason"] = info.get("reason", "")
    except Exception:
        for e in emails:
            e["category"] = "action"
            e["reason"] = "Could not auto-classify"
    return emails


def _search_web_for_topic(topic: str, max_results: int = 5) -> list[dict]:
    """Searches the live web via DuckDuckGo (no API key required)."""
    try:
        from duckduckgo_search import DDGS

        with DDGS() as ddgs:
            hits = list(ddgs.text(topic, max_results=max_results))
        return [
            {
                "title": h.get("title", "Untitled"),
                "url": h.get("href", ""),
                "snippet": h.get("body", ""),
            }
            for h in hits
        ]
    except Exception as e:
        st.error(f"Web search failed for `{topic}`: {e}")
        return []


def _generate_and_save_brief(topic: str, context: str = "", source_url: str = "") -> tuple[str, str]:
    prompt = (
        f"Create a thorough, first-principles Deep Research Brief in Markdown for:\n"
        f"Topic: {topic.strip()}\n"
        f"Source URL: {source_url or 'N/A'}\n"
        f"Context/Goal: {context.strip() or 'General mastery & practical application'}\n\n"
        "Include these exact sections:\n"
        "1. Core Objective & Why It Matters\n"
        "2. 5 Specific Research Questions to Answer\n"
        "3. Key Concepts, Tools & Architecture\n"
        "4. Suggested Follow-up Search Queries (Google / Scholar / GitHub)\n"
        "5. Actionable Next Steps / Checklist"
    )
    res = ask_llm(prompt=prompt, task="heavy")
    brief = res.get("text", "").strip()

    slug = "".join(c if c.isalnum() else "_" for c in topic.lower())[:40].strip("_")
    filename = f"{datetime.now().strftime('%Y%m%d_%H%M')}_{slug}.md"
    out_path = RESEARCH_DIR / filename
    out_path.write_text(f"# {topic.strip()}\n\n{brief}\n", encoding="utf-8")

    with get_connection() as conn:
        conn.execute(
            """INSERT INTO research_history (topic, source_url, brief_md, file_path, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (topic.strip(), source_url, brief, str(out_path), datetime.now().isoformat()),
        )
    return brief, str(out_path)


def render_email_triage_and_research():
    _ensure_research_tables()
    st.subheader("📧 Email Triage, 📱 Mobile Import & 🔬 Deep Research")

    tab_email, tab_import, tab_research = st.tabs(
        ["📧 Email Triage", "📱 Import Mobile LLM Interests", "🔬 Deep Research & History"]
    )

    # ---------------- TAB 1: Email Triage ----------------
    with tab_email:
        st.caption(
            "Checks only your latest unread headers (low data) and lets you push important emails "
            "straight into your Focus & Reminders queue."
        )
        c1, c2, c3 = st.columns(3)
        imap_host = c1.text_input("IMAP Server", value=os.getenv("IMAP_HOST", "imap.gmail.com"), key="et_host")
        imap_user = c2.text_input("Email Address", value=os.getenv("EMAIL_USER", ""), key="et_user")
        imap_pass = c3.text_input(
            "App Password",
            value=os.getenv("EMAIL_APP_PASSWORD", ""),
            type="password",
            help="Use a 16-letter Gmail App Password from myaccount.google.com/security.",
            key="et_pass",
        )
        limit = st.slider("Max unread emails to scan", 3, 20, 8, key="et_limit")

        if st.button("📥 Fetch & Triage Unread Emails", key="btn_triage_email"):
            if not imap_user.strip() or not imap_pass.strip():
                st.warning("Enter your email address and App Password first.")
            else:
                with st.spinner("Scanning unread headers & triaging..."):
                    try:
                        items = _fetch_unread_emails(imap_host.strip(), imap_user.strip(), imap_pass.strip(), limit)
                        if not items:
                            st.info("Inbox zero! No unread emails found.")
                            st.session_state["et_results"] = []
                        else:
                            st.session_state["et_results"] = _triage_emails_with_llm(items)
                    except Exception as e:
                        st.error(f"Could not connect: {e}")

        results = st.session_state.get("et_results", [])
        if results:
            badge_map = {
                "action": "🔴 Action",
                "opportunity": "🟢 Opportunity",
                "newsletter": "🟡 Newsletter",
                "ignore": "⚪ Ignore",
            }
            for e in results:
                badge = badge_map.get(e.get("category", "action"), "🔵 Review")
                col_a, col_b = st.columns([4.5, 1.5])
                with col_a:
                    st.markdown(f"**{badge}** — {e['subject']}")
                    st.caption(f"From: `{e['from']}` | _{e.get('reason', '')}_")
                with col_b:
                    if st.button("➕ Remind Me", key=f"et_rem_{e['id']}"):
                        with get_connection() as conn:
                            conn.execute(
                                "INSERT INTO reminders (title, category, is_persistent, created_at) VALUES (?, ?, ?, ?)",
                                (f"Reply/Read: {e['subject'][:80]}", "email", 0, datetime.now().isoformat()),
                            )
                        st.toast("Added to Focus & Reminders!")

    # ---------------- TAB 2: Import Interests From Mobile LLMs ----------------
    with tab_import:
        st.caption(
            "Paste a memory summary, personalization profile, or exported chat from Gemini / ChatGPT / Claude "
            "on your phone (or upload a `.txt` / `.md` / `.json` file). All extracted interests are saved permanently "
            "in `memory.db` so they survive laptop shutdowns."
        )
        source_app = st.selectbox(
            "Source App",
            ["Gemini Mobile", "ChatGPT Mobile", "Claude Mobile", "Other LLM / Notes"],
            key="imp_source",
        )
        pasted = st.text_area(
            "Paste interests, preferences, or chat summary here",
            height=150,
            placeholder="e.g., I'm focused on GeoAI drone segmentation, Docker deployment, off-grid solar...",
            key="imp_text",
        )
        uploaded_file = st.file_uploader(
            "Or upload an export file (.txt, .md, .json)",
            type=["txt", "md", "json"],
            key="imp_file",
        )

        if st.button("📥 Extract & Save Interests Permanently", key="btn_imp_interests"):
            content = pasted.strip()
            if uploaded_file is not None:
                content += "\n" + uploaded_file.getvalue().decode("utf-8", errors="replace")

            if not content.strip():
                st.warning("Paste text or upload a file first.")
            else:
                with st.spinner("Extracting core interests & preferences..."):
                    extract = ask_llm(
                        prompt=(
                            "Extract 3 to 12 concise, distinct personal interests, active projects, or learning topics "
                            "(2 to 5 words each) from the text below. Return ONLY a comma-separated list with no extra commentary.\n\n"
                            f"{content[:4000]}"
                        ),
                        task="light",
                    )
                    raw_topics = (extract.get("text") or "").strip()
                    topics = [t.strip(" .-•*\n\r'\"") for t in raw_topics.split(",") if 2 <= len(t.strip()) <= 60]

                    for t in topics:
                        record_interest(t, evidence=f"Imported from {source_app}")

                    with get_connection() as conn:
                        conn.execute(
                            """INSERT INTO mobile_llm_imports (source_app, raw_text, extracted_topics, imported_at)
                               VALUES (?, ?, ?, ?)""",
                            (source_app, content[:4000], ", ".join(topics), datetime.now().isoformat()),
                        )

                if topics:
                    st.success(f"Saved **{len(topics)}** interest(s) from **{source_app}**!")
                    st.markdown(", ".join(f"`{t}`" for t in topics))
                else:
                    st.warning("Saved raw text, but couldn't extract clear topics.")

        with get_connection() as conn:
            imports = conn.execute(
                "SELECT * FROM mobile_llm_imports ORDER BY id DESC LIMIT 10"
            ).fetchall()

        if imports:
            st.divider()
            st.markdown("**Import History (Preserved Offline)**")
            for imp in imports:
                with st.expander(f"{imp['source_app']} — {imp['imported_at'][:16].replace('T', ' ')}"):
                    st.markdown(f"**Extracted:** {imp['extracted_topics'] or 'none'}")
                    st.caption(imp["raw_text"][:400] + ("..." if len(imp["raw_text"]) > 400 else ""))

    # ---------------- TAB 3: One-Click Web Discovery & Deep Research ----------------
    with tab_research:
        st.caption(
            "One click scans the live internet for resources aligned with your saved interests. "
            "Select any result to launch a Deep Research brief — everything is preserved in `memory.db`."
        )

        learned = get_learned_interests()
        interest_names = [item["topic"] for item in learned]

        col_s1, col_s2 = st.columns([3, 1.5])
        with col_s1:
            selected_interests = st.multiselect(
                "Choose interest(s) to scan the web for",
                options=interest_names,
                default=interest_names[:2],
                key="dr_sel_interests",
            )
        with col_s2:
            per_topic = st.slider("Results per interest", 2, 6, 3, key="dr_per_topic")

        if st.button("🌐 Search the Web for My Interests", key="btn_web_discover"):
            if not selected_interests:
                st.warning("Select at least one interest (or import some in the Mobile LLM tab first).")
            else:
                total_saved = 0
                with st.spinner("Searching the internet for aligned resources..."):
                    for topic in selected_interests:
                        hits = _search_web_for_topic(topic, max_results=per_topic)
                        with get_connection() as conn:
                            for h in hits:
                                exists = conn.execute(
                                    "SELECT id FROM web_discoveries WHERE url = ? AND url != ''",
                                    (h["url"],),
                                ).fetchone()
                                if not exists:
                                    conn.execute(
                                        """INSERT INTO web_discoveries (interest_topic, title, url, snippet, status, discovered_at)
                                           VALUES (?, ?, ?, ?, 'new', ?)""",
                                        (topic, h["title"], h["url"], h["snippet"], datetime.now().isoformat()),
                                    )
                                    total_saved += 1
                st.success(f"Found and saved **{total_saved}** new web resource(s)!")
                st.rerun()

        # Saved Web Discoveries Queue (survives shutdown)
        with get_connection() as conn:
            discoveries = conn.execute(
                "SELECT * FROM web_discoveries ORDER BY id DESC LIMIT 15"
            ).fetchall()

        if discoveries:
            st.markdown("### 🔎 Discovered Web Resources (Click to Research)")
            for d in discoveries:
                with st.expander(f"[{d['interest_topic']}] {d['title']}  —  `{d['status']}`"):
                    if d["url"]:
                        st.markdown(f"🔗 [{d['url']}]({d['url']})")
                    st.write(d["snippet"])
                    c_btn1, c_btn2 = st.columns([2, 1])
                    if c_btn1.button("🚀 Initiate Deep Research", key=f"dr_go_{d['id']}"):
                        with st.spinner("Generating Deep Research Brief..."):
                            brief, out_path = _generate_and_save_brief(
                                d["title"],
                                context=f"Aligned with interest: {d['interest_topic']}. Summary: {d['snippet']}",
                                source_url=d["url"],
                            )
                            with get_connection() as conn:
                                conn.execute(
                                    "UPDATE web_discoveries SET status = 'researched' WHERE id = ?",
                                    (d["id"],),
                                )
                        st.session_state["dr_last_brief"] = brief
                        st.session_state["dr_last_file"] = out_path
                        st.success(f"Research saved to `{out_path}`!")
                        st.rerun()
                    if c_btn2.button("🗑️ Dismiss", key=f"dr_rm_{d['id']}"):
                        with get_connection() as conn:
                            conn.execute("DELETE FROM web_discoveries WHERE id = ?", (d["id"],))
                        st.rerun()

        st.divider()
        st.markdown("### 📝 Start a Custom Deep Research Brief")
        topic = st.text_input("Custom Topic / Question", placeholder="e.g., GeoAI vegetation segmentation", key="dr_topic")
        goal = st.text_area("Goal / Context (optional)", placeholder="What project or decision is this for?", key="dr_goal")
        if st.button("📝 Build Custom Brief", key="btn_build_dr"):
            if topic.strip():
                with st.spinner("Generating structured research brief..."):
                    brief, out_path = _generate_and_save_brief(topic.strip(), goal.strip())
                st.session_state["dr_last_brief"] = brief
                st.session_state["dr_last_file"] = out_path
                st.success(f"Saved brief to `{out_path}`")
                st.rerun()

        if st.session_state.get("dr_last_brief"):
            st.divider()
            st.markdown("### 📄 Latest Generated Brief")
            st.markdown(st.session_state["dr_last_brief"])
            st.download_button(
                "⬇️ Download Brief (.md)",
                data=st.session_state["dr_last_brief"],
                file_name=Path(st.session_state.get("dr_last_file", "research_brief.md")).name,
                mime="text/markdown",
            )

        # Persistent Research History (survives laptop shutdown)
        with get_connection() as conn:
            history = conn.execute(
                "SELECT * FROM research_history ORDER BY id DESC LIMIT 15"
            ).fetchall()

        if history:
            st.divider()
            st.markdown("### 🗂️ Saved Research History (Pick Up Anytime)")
            for h in history:
                with st.expander(f"{h['topic']}  —  {h['created_at'][:16].replace('T', ' ')}"):
                    if h["source_url"]:
                        st.markdown(f"Source: [{h['source_url']}]({h['source_url']})")
                    st.markdown(h["brief_md"])
                    st.download_button(
                        "⬇️ Download .md",
                        data=h["brief_md"],
                        file_name=Path(h["file_path"] or "brief.md").name,
                        mime="text/markdown",
                        key=f"dr_dl_{h['id']}",
                    )