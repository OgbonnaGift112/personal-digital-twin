import streamlit as st
from datetime import date
from core.memory import get_connection


def render_screen_time():
    st.subheader("⏳ Screen-Time Tracker")
    st.caption("Tracks active Windows apps silently via `watchers/tracker.py` and logs to SQLite.")

    today_str = date.today().isoformat()
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT app_name, SUM(seconds) AS total_sec
               FROM screen_time
               WHERE log_date = ?
               GROUP BY app_name
               ORDER BY total_sec DESC
               LIMIT 10""",
            (today_str,),
        ).fetchall()

        total_row = conn.execute(
            "SELECT SUM(seconds) AS all_sec FROM screen_time WHERE log_date = ?",
            (today_str,),
        ).fetchone()

    all_sec = total_row["all_sec"] if total_row and total_row["all_sec"] else 0
    st.metric("Total Tracked Today", f"{all_sec / 60:.1f} min")

    if not rows:
        st.info(
            "No screen-time data logged for today yet. "
            "Open a second PowerShell window inside `digital_twin` and run:\n\n"
            "```powershell\n.\\venv\\Scripts\\python.exe watchers\\tracker.py\n```"
        )
        return

    st.markdown("### Top Apps Today")
    chart_data = {r["app_name"]: round(r["total_sec"] / 60.0, 1) for r in rows}
    st.bar_chart(chart_data)

    for r in rows:
        mins = r["total_sec"] / 60.0
        st.markdown(f"- **{r['app_name']}** — `{mins:.1f} min`")