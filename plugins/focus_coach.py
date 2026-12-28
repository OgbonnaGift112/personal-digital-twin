import json
import time
import streamlit as st
from datetime import datetime, date
from core.memory import get_connection
from core.router import ask_llm


def _plan_batches(goal_text: str) -> dict:
    """Uses the lightweight router to split a natural-language study goal into batches."""
    res = ask_llm(
        prompt=(
            f"Break this study/work goal into focused batches (typically 25-30 min work, 5 min break).\n"
            f"Goal: {goal_text}\n\n"
            "Return ONLY valid JSON with keys:\n"
            '  "subject": short topic name (string),\n'
            '  "batches": list of objects, each with {"title": string, "work_mins": int, "break_mins": int}.'
        ),
        task="light",
    )
    try:
        raw = res["text"].strip().strip("`").replace("json\n", "", 1).strip()
        data = json.loads(raw)
        if data.get("batches"):
            return data
    except Exception:
        pass

    # Clean fallback if offline or JSON parse fails
    return {
        "subject": goal_text[:35],
        "batches": [
            {"title": f"Focus Batch 1: {goal_text[:30]}", "work_mins": 30, "break_mins": 5},
            {"title": f"Focus Batch 2: {goal_text[:30]}", "work_mins": 30, "break_mins": 5},
        ],
    }


def _log_completed_session(subject: str, duration_mins: int, notes: str = ""):
    now = datetime.now().isoformat()
    with get_connection() as conn:
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(study_sessions)").fetchall()]
        if "started_at" in cols:
            conn.execute(
                """INSERT INTO study_sessions (subject, duration_mins, status, notes, started_at, completed_at)
                   VALUES (?, ?, 'completed', ?, ?, ?)""",
                (subject, duration_mins, notes, now, now),
            )
        else:
            conn.execute(
                """INSERT INTO study_sessions (subject, duration_mins, status, notes, completed_at)
                   VALUES (?, ?, 'completed', ?, ?)""",
                (subject, duration_mins, notes, now),
            )


def _get_today_stats():
    today_prefix = date.today().isoformat()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM study_sessions WHERE completed_at LIKE ? ORDER BY id DESC",
            (f"{today_prefix}%",),
        ).fetchall()
    total_mins = sum(r["duration_mins"] for r in rows)
    return len(rows), total_mins, rows


def render_focus_coach():
    st.subheader("⏱️ Focus Coach & Study Batch Timer")

    # Today's quick stats
    batches_today, mins_today, recent_rows = _get_today_stats()
    m1, m2 = st.columns(2)
    m1.metric("Completed Batches Today", batches_today)
    m2.metric("Deep Focus Minutes Today", f"{mins_today} min")

    st.divider()

    # -------- 1. Natural-Language Study Planner --------
    with st.form("focus_plan_form", clear_on_submit=True):
        goal = st.text_input(
            "What do you want to focus on?",
            placeholder="e.g., Study MTH 201 for 2 hours  |  Debug APTrack RAG for 60 mins",
        )
        if st.form_submit_button("⚡ Split into Focus Batches") and goal.strip():
            with st.spinner("Planning your focus batches..."):
                plan = _plan_batches(goal.strip())
            st.session_state["focus_plan"] = plan
            st.session_state["focus_idx"] = 0
            st.session_state["focus_running"] = False
            st.session_state["focus_remaining_sec"] = plan["batches"][0]["work_mins"] * 60
            st.rerun()

    # -------- 2. Active Batch Queue & Timer --------
    plan = st.session_state.get("focus_plan")
    if plan and plan.get("batches"):
        batches = plan["batches"]
        idx = st.session_state.get("focus_idx", 0)

        if idx >= len(batches):
            st.success(f"🎉 All **{len(batches)}** batches for **{plan['subject']}** completed!")
            if st.button("Clear Completed Plan"):
                del st.session_state["focus_plan"]
                st.rerun()
        else:
            current = batches[idx]
            st.markdown(f"### Batch {idx + 1} of {len(batches)}: **{current['title']}**")
            st.caption(f"Target: `{current['work_mins']} min` work  •  `{current['break_mins']} min` break")

            remaining = st.session_state.get("focus_remaining_sec", current["work_mins"] * 60)
            total_sec = max(1, current["work_mins"] * 60)
            mins_left, secs_left = divmod(max(0, remaining), 60)

            st.progress(min(1.0, max(0.0, 1.0 - (remaining / total_sec))))
            st.markdown(f"## `{mins_left:02d}:{secs_left:02d}`")

            b1, b2, b3, b4 = st.columns(4)
            if b1.button("▶️ Start", key="fc_start"):
                st.session_state["focus_running"] = True
                st.rerun()
            if b2.button("⏸️ Pause", key="fc_pause"):
                st.session_state["focus_running"] = False
                st.rerun()
            if b3.button("✅ Complete Batch", key="fc_done"):
                st.session_state["focus_running"] = False
                _log_completed_session(plan["subject"], current["work_mins"], current["title"])
                st.session_state["focus_idx"] = idx + 1
                if idx + 1 < len(batches):
                    st.session_state["focus_remaining_sec"] = batches[idx + 1]["work_mins"] * 60
                st.success(f"Logged {current['work_mins']} min! Take a {current['break_mins']}-min break.")
                st.rerun()
            if b4.button("🔄 Reset", key="fc_reset"):
                st.session_state["focus_running"] = False
                st.session_state["focus_remaining_sec"] = current["work_mins"] * 60
                st.rerun()

            # Smooth 1-second tick when running
            if st.session_state.get("focus_running"):
                if remaining > 0:
                    time.sleep(1)
                    st.session_state["focus_remaining_sec"] = remaining - 1
                    st.rerun()
                else:
                    st.session_state["focus_running"] = False
                    _log_completed_session(plan["subject"], current["work_mins"], current["title"])
                    st.session_state["focus_idx"] = idx + 1
                    if idx + 1 < len(batches):
                        st.session_state["focus_remaining_sec"] = batches[idx + 1]["work_mins"] * 60
                    st.balloons()
                    st.success(f"⏰ Time's up! Logged {current['work_mins']} min. Take a {current['break_mins']}-min break.")
                    st.rerun()

            # Show upcoming queue
            with st.expander("View full batch queue"):
                for i, b in enumerate(batches):
                    status = "✅" if i < idx else ("▶️" if i == idx else "⏳")
                    st.markdown(f"{status} **{b['title']}** — `{b['work_mins']}m` work / `{b['break_mins']}m` break")

    # -------- 3. Today's Logged Sessions --------
    if recent_rows:
        st.divider()
        st.markdown("### 📝 Completed Today")
        for r in recent_rows:
            ts = r["completed_at"][11:16] if len(r["completed_at"]) >= 16 else r["completed_at"]
            st.markdown(f"- **{r['subject']}** (`{r['duration_mins']} min`) — _{r['notes']}_  `{ts}`")