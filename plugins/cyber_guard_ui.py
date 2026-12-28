import streamlit as st
from core.memory import get_connection
from watchers.cyber_guard import run_full_scan


def render_cyber_guard():
    st.subheader("🛡️ Cybersecurity Guardian")
    st.caption("Checks Downloads for risky installers/scripts, audits your Windows Startup folder, and lists listening TCP ports.")

    if st.button("🔎 Run Quick Security Scan", key="cg_scan"):
        with st.spinner("Scanning local system..."):
            res = run_full_scan()
        st.session_state["cg_last_ports"] = res["listening_ports"]
        st.success(
            f"Scan complete — **{res['downloads_flagged']}** risky download(s), "
            f"**{res['startup_flagged']}** startup script(s), "
            f"**{len(res['listening_ports'])}** listening port(s)."
        )

    ports = st.session_state.get("cg_last_ports")
    if ports:
        with st.expander(f"Open Listening TCP Ports ({len(ports)})"):
            st.code(", ".join(ports))

    with get_connection() as conn:
        alerts = conn.execute(
            "SELECT * FROM security_alerts WHERE status = 'open' ORDER BY id DESC"
        ).fetchall()

    if not alerts:
        st.success("✅ No open security alerts.")
        return

    st.markdown(f"### Open Alerts ({len(alerts)})")
    for a in alerts:
        badge = "🔴 HIGH" if a["severity"] == "high" else "🟠 MEDIUM"
        c1, c2 = st.columns([5, 1])
        c1.markdown(f"{badge} — **{a['alert_type']}:** `{a['detail']}`")
        if c2.button("Dismiss", key=f"cg_dis_{a['id']}"):
            with get_connection() as conn:
                conn.execute("UPDATE security_alerts SET status = 'dismissed' WHERE id = ?", (a["id"],))
            st.rerun()