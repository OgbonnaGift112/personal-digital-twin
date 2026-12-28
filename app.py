import streamlit as st
from datetime import datetime
from plugins.focus_coach import render_focus_coach
from plugins.cyber_guard_ui import render_cyber_guard
from plugins.screen_time_ui import render_screen_time
from plugins.screenshot_renamer import render_screenshot_renamer
from plugins.ml_lab import render_ml_lab
from plugins.email_research import render_email_triage_and_research
from plugins.desktop_org import render_desktop_organizer
from plugins.comic_vault import render_comic_vault
from core.router import ask_llm, is_online
from core.memory import (
    init_db,
    get_connection,
    create_chat_session,
    list_chat_sessions,
    rename_chat_session,
    delete_chat_session,
    get_session_message_count,
    save_chat_message,
    load_chat_history,
    record_interest,
    get_learned_interests,
)

init_db()

st.set_page_config(
    page_title="Personal Digital Twin",
    page_icon="🧠",
    layout="wide",
)

# ---------------- Custom CSS: Bold, Colored, Sharp-Edged Nav Buttons ----------------
st.markdown(
    """
    <style>
    /* Target Streamlit's sidebar container reliably */
    section[data-testid="stSidebar"] button[kind="secondary"] {
        width: 100% !important;
        display: flex !important;
        justify-content: flex-start !important;
        font-weight: 700 !important;
        font-size: 0.95rem !important;
        padding: 0.6rem 1rem !important;
        border: none !important;
        border-radius: 2px !important;
        color: #ffffff !important;
        clip-path: polygon(0 0, 93% 0, 100% 50%, 93% 100%, 0 100%) !important;
        transition: transform 0.12s ease, filter 0.12s ease !important;
    }
    section[data-testid="stSidebar"] button[kind="secondary"]:hover {
        transform: translateX(4px) !important;
        filter: brightness(1.18) !important;
    }

    /* Color each nav button by position inside stSidebarUserContent */
    section[data-testid="stSidebar"] [data-testid="stElementContainer"]:has(button:contains("Twin Chat")) button,
    section[data-testid="stSidebar"] .st-key-nav_0 button { background: #2563eb !important; border-left: 6px solid #93c5fd !important; }
    section[data-testid="stSidebar"] .st-key-nav_1 button { background: #059669 !important; border-left: 6px solid #6ee7b7 !important; }
    section[data-testid="stSidebar"] .st-key-nav_2 button { background: #d97706 !important; border-left: 6px solid #fde68a !important; }
    section[data-testid="stSidebar"] .st-key-nav_3 button { background: #7c3aed !important; border-left: 6px solid #ddd6fe !important; }
    section[data-testid="stSidebar"] .st-key-nav_4 button { background: #dc2626 !important; border-left: 6px solid #fecaca !important; }

    /* New Chat & Delete buttons: flat sharp boxes (no arrow cut) */
    section[data-testid="stSidebar"] .st-key-btn_new_chat button {
        background: #1e293b !important;
        border: 2px dashed #60a5fa !important;
        clip-path: none !important;
    }
    section[data-testid="stSidebar"] .st-key-btn_del_chat button {
        background: #7f1d1d !important;
        border: 1px solid #ef4444 !important;
        clip-path: none !important;
        justify-content: center !important;
    }
    section[data-testid="stSidebar"] .st-key-btn_ren_chat button {
        background: #0f766e !important;
        border: 1px solid #2dd4bf !important;
        clip-path: none !important;
        justify-content: center !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Fallback JS hook: guarantees color & chevron apply even if Streamlit changes wrapper classes
st.components.v1.html(
    """
    <script>
    const doc = window.parent.document;
    const styleMap = [
        ["Twin Chat", "#2563eb", "#93c5fd", true],
        ["Focus & Reminders", "#059669", "#6ee7b7", true],
        ["Interests & Comic Vault", "#d97706", "#fde68a", true],
        ["Interactive Labs", "#7c3aed", "#ddd6fe", true],
        ["Watchers & System", "#dc2626", "#fecaca", true],
        ["New Chat", "#1e293b", "#60a5fa", false],
        ["Rename", "#0f766e", "#2dd4bf", false],
        ["Delete", "#7f1d1d", "#ef4444", false],
    ];
    function paint() {
        const buttons = doc.querySelectorAll('section[data-testid="stSidebar"] button');
        buttons.forEach(btn => {
            const txt = btn.innerText || "";
            for (const [label, bg, accent, chevron] of styleMap) {
                if (txt.includes(label)) {
                    btn.style.background = bg;
                    btn.style.color = "#ffffff";
                    btn.style.fontWeight = "700";
                    btn.style.borderRadius = "2px";
                    btn.style.border = chevron ? "none" : `1px solid ${accent}`;
                    btn.style.borderLeft = `6px solid ${accent}`;
                    btn.style.clipPath = chevron ? "polygon(0 0, 93% 0, 100% 50%, 93% 100%, 0 100%)" : "none";
                    break;
                }
            }
        });
    }
    paint();
    setTimeout(paint, 150);
    setTimeout(paint, 500);
    </script>
    """,
    height=0,
)

# Define navigation labels & read saved page from URL so F5/Refresh stays on the same page
nav_labels = [
    "💬 Twin Chat",
    "⏱️ Focus & Reminders",
    "💡 Interests & Comic Vault",
    "🧪 Interactive Labs",
    "🛡️ Watchers & System",
]

saved_page = st.query_params.get("page", nav_labels[0])
if saved_page not in nav_labels:
    saved_page = nav_labels[0]

# Track active page & active chat session
if "page" not in st.session_state:
    st.session_state.page = saved_page

sessions = list_chat_sessions()
if not sessions:
    create_chat_session("General Chat")
    sessions = list_chat_sessions()
if "active_session_id" not in st.session_state or st.session_state.active_session_id not in [s["id"] for s in sessions]:
    st.session_state.active_session_id = sessions[0]["id"]

# ---------------- Sidebar: Sticky Sharp Navigation & Smart Multi-Chat ----------------
with st.sidebar:
    st.title("🧠 Digital Twin")
    online = is_online()
    st.markdown(f"**Status:** {'🟢 Online' if online else '🟠 Offline (Local Mode)'}")

    task_mode = st.selectbox(
        "Routing Mode",
        options=["light", "heavy", "offline"],
        index=0,
        help="light = fast/low-cost | heavy = coding & deep reasoning | offline = local Ollama only",
    )

    st.divider()
    for idx, label in enumerate(nav_labels):
        marker = "▸ " if st.session_state.page == label else ""
        if st.button(f"{marker}{label}", key=f"nav_{idx}"):
            st.session_state.page = label
            st.query_params["page"] = label
            st.rerun()

    # Smart Multi-Chat Controls (no duplicate empty chats + Rename + Delete)
    if st.session_state.page == "💬 Twin Chat":
        st.divider()
        st.markdown("**Chats**")

        if st.button("➕ New Chat", key="btn_new_chat"):
            # Reuse an existing empty chat instead of creating duplicates
            empty_id = next(
                (s["id"] for s in sessions if get_session_message_count(s["id"]) == 0),
                None,
            )
            if empty_id is not None:
                st.session_state.active_session_id = empty_id
                st.info("Already in an empty chat — start typing!")
            else:
                new_id = create_chat_session("New Chat")
                st.session_state.active_session_id = new_id
            st.rerun()

        session_map = {s["id"]: f"{s['title']} (#{s['id']})" for s in sessions}
        ids = list(session_map.keys())
        current_idx = ids.index(st.session_state.active_session_id)
        chosen_id = st.selectbox(
            "Switch thread",
            options=ids,
            index=current_idx,
            format_func=lambda sid: session_map[sid],
            label_visibility="collapsed",
        )
        if chosen_id != st.session_state.active_session_id:
            st.session_state.active_session_id = chosen_id
            st.rerun()

        # Rename & Delete active chat
        active_id = st.session_state.active_session_id
        current_title = next((s["title"] for s in sessions if s["id"] == active_id), "Chat")
        new_name = st.text_input("Rename current chat", value=current_title, key=f"ren_in_{active_id}", label_visibility="collapsed")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Rename", key="btn_ren_chat"):
                if new_name.strip():
                    rename_chat_session(active_id, new_name.strip())
                    st.rerun()
        with c2:
            if st.button("Delete", key="btn_del_chat"):
                delete_chat_session(active_id)
                remaining = list_chat_sessions()
                if not remaining:
                    st.session_state.active_session_id = create_chat_session("General Chat")
                else:
                    st.session_state.active_session_id = remaining[0]["id"]
                st.rerun()

page = st.session_state.page

# ---------------- PAGE 1: Hybrid Chat ----------------
if page == "💬 Twin Chat":
    active_id = st.session_state.active_session_id
    active_title = next((s["title"] for s in sessions if s["id"] == active_id), "Chat")
    st.subheader(f"💬 {active_title}")

    history = load_chat_history(session_id=active_id)
    chat_container = st.container()
    with chat_container:
        for msg in history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                if msg["meta"]:
                    st.caption(msg["meta"])

    prompt = st.bottom.chat_input(
        "Ask anything, plan a study session, or brainstorm...",
        key=f"chat_input_{active_id}",
    )

    if prompt:
        if not history and active_title == "New Chat":
            rename_chat_session(active_id, prompt[:32] + ("..." if len(prompt) > 32 else ""))

        save_chat_message("user", prompt, session_id=active_id)
        with chat_container:
            with st.chat_message("user"):
                st.markdown(prompt)

            with st.chat_message("assistant"):
                with st.spinner(f"Thinking ({task_mode})..."):
                    res = ask_llm(
                        prompt=prompt,
                        system="You are Gift's personal Digital Twin assistant. Be concise, practical, and first-principles.",
                        task=task_mode,
                    )
                st.markdown(res["text"])
                meta = f"via `{res['provider']}` / `{res['model']}`"
                st.caption(meta)

        save_chat_message("assistant", res["text"], meta, session_id=active_id)

        extract = ask_llm(
            prompt=(
                f"From this user message, extract 0 to 2 short core interest/topic tags "
                f"(2-3 words max each, comma-separated). If none, reply NONE.\n\nMessage: {prompt}"
            ),
            task="light",
        )
        raw_tags = (extract.get("text") or "").strip()
        if raw_tags and raw_tags.upper() != "NONE":
            for tag in raw_tags.split(","):
                cleaned = tag.strip(" .-'\"")
                if 2 <= len(cleaned) <= 40:
                    record_interest(cleaned, evidence=prompt[:120])

        st.rerun()

# ---------------- PAGE 2: Focus & Reminders ----------------
elif page == "⏱️ Focus & Reminders":
    st.subheader("Reminders & Study Queue")
    col1, col2 = st.columns([2, 1])

    with col1:
        with st.form("add_reminder", clear_on_submit=True):
            rem_title = st.text_input("New Reminder", placeholder="e.g., Update portfolio with APTrack")
            rem_cat = st.selectbox("Category", ["general", "portfolio", "study", "email"])
            persistent = st.checkbox("Repeat daily until marked Done")
            if st.form_submit_button("Add Reminder") and rem_title.strip():
                with get_connection() as conn:
                    conn.execute(
                        "INSERT INTO reminders (title, category, is_persistent, created_at) VALUES (?, ?, ?, ?)",
                        (rem_title.strip(), rem_cat, int(persistent), datetime.now().isoformat()),
                    )
                st.success("Reminder saved to memory.db!")
                st.rerun()

    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM reminders WHERE status = 'pending' ORDER BY id DESC"
        ).fetchall()

    if not rows:
        st.info("No pending reminders yet. Add one above!")
    else:
        for r in rows:
            c1, c2 = st.columns([5, 1])
            badge = "🔁 Daily" if r["is_persistent"] else ""
            c1.markdown(f"**{r['title']}**  `{r['category']}` {badge}")
            if c2.button("Done", key=f"done_{r['id']}"):
                with get_connection() as conn:
                    conn.execute("UPDATE reminders SET status = 'done' WHERE id = ?", (r["id"],))
                st.rerun()

    st.divider()
    render_focus_coach()

# ---------------- PAGE 3: Interests, Idea Inbox & Comic Vault ----------------
elif page == "💡 Interests & Comic Vault":
    st.subheader("Inspiration & Interest Inbox")
    with st.form("add_idea", clear_on_submit=True):
        idea = st.text_area("Drop a spark, idea, or interest", placeholder="e.g., Try GeoAI vegetation segmentation...")
        if st.form_submit_button("Save to Parking Lot") and idea.strip():
            with get_connection() as conn:
                conn.execute(
                    "INSERT INTO idea_inbox (idea_text, created_at) VALUES (?, ?)",
                    (idea.strip(), datetime.now().isoformat()),
                )
            st.success("Saved! Your future self can review it without breaking today's focus.")
            st.rerun()

    with get_connection() as conn:
        ideas = conn.execute("SELECT * FROM idea_inbox ORDER BY id DESC LIMIT 10").fetchall()

    for i in ideas:
        st.markdown(f"- {i['idea_text']}  `[{i['placement']}]`")

    st.divider()
    st.subheader("🧠 Interests Learned From Your Chats")
    learned = get_learned_interests()
    if not learned:
        st.caption("Chat in Twin Chat and your Twin will automatically map your interests here.")
    else:
        for item in learned:
            st.markdown(f"- **{item['topic'].title()}** (`{item['hits']}x` mentioned) — _{item['evidence']}_")

    st.divider()
    render_comic_vault()

# ---------------- PAGE 4: Interactive Labs ----------------
elif page == "🧪 Interactive Labs":
    st.subheader("Interactive Labs Hub")
    render_ml_lab()

# ---------------- PAGE 5: Watchers & System ----------------
elif page == "🛡️ Watchers & System":
    st.subheader("Background Watchers & Plugins")
    st.markdown(
        "- **Desktop Organizer (`plugins/desktop_org.py`)** — *installed*\n"
        "- **Screen Time Tracker (`watchers/tracker.py`)** — *installed*\n"
        "- **Screenshot Vision Renamer (`watchers/screenshot.py`)** — *installed*\n"
        "- **Cybersecurity Guardian (`watchers/cyber_guard.py`)** — *installed*\n"
        "- **Email Triage & Deep Research Handoff** — *installed*\n"
    )
    st.divider()
    render_desktop_organizer()
    st.divider()
    render_screenshot_renamer()
    st.divider()
    render_screen_time()
    st.divider()
    render_cyber_guard()
    st.divider()
    render_email_triage_and_research()
    