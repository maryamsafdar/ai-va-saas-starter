
import os, sqlite3
from pathlib import Path
import streamlit as st
import pandas as pd
import requests

st.set_page_config(page_title="AI VA SaaS Dashboard", page_icon="🤖", layout="wide")

BACKEND = os.getenv("BACKEND_URL","http://localhost:8000")
TENANT_ID = os.getenv("TENANT_ID","1")
API_KEY = os.getenv("API_KEY","demo-key")
CRON_SECRET = os.getenv("CRON_SECRET","dev-secret")

def get_conn():
    db = (Path(__file__).parent / ".." / "shared" / "data" / "saas.db").resolve()
    Path(db).parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(db)

st.sidebar.title("AI VA SaaS")
st.sidebar.write("Backend:", BACKEND)
st.sidebar.write("Tenant:", TENANT_ID)

tab1, tab2, tab3 = st.tabs(["Dashboard","Ingest Email","Run Workflows"])

with tab1:
    st.header("📊 Dashboard")
    with get_conn() as conn:
        emails = pd.read_sql_query("SELECT * FROM emails WHERE tenant_id=?", conn, params=(TENANT_ID,))
        tasks = pd.read_sql_query("SELECT * FROM tasks WHERE tenant_id=?", conn, params=(TENANT_ID,))
        events = pd.read_sql_query("SELECT * FROM events WHERE tenant_id=?", conn, params=(TENANT_ID,))
        logs = pd.read_sql_query("SELECT * FROM logs WHERE tenant_id=?", conn, params=(TENANT_ID,))
    c1,c2,c3,c4 = st.columns(4)
    c1.metric("Emails", len(emails)); c2.metric("Tasks", len(tasks)); c3.metric("Events", len(events)); c4.metric("Logs", len(logs))
    st.subheader("Recent Emails"); st.dataframe(emails.sort_values("id", ascending=False).head(25), use_container_width=True)
    st.subheader("Tasks"); st.dataframe(tasks.sort_values("id", ascending=False).head(25), use_container_width=True)
    st.subheader("Events"); st.dataframe(events.sort_values("id", ascending=False).head(25), use_container_width=True)

with tab2:
    st.header("📧 Ingest Email (Tenant API)")
    sender = st.text_input("Sender", "alice@example.com")
    subject = st.text_input("Subject", "Schedule a meeting")
    body = st.text_area("Body", "Please schedule meeting tomorrow 10am")
    if st.button("Send to Backend"):
        r = requests.post(f"{BACKEND}/ingest/email",
                          headers={"x-tenant-id": TENANT_ID, "x-api-key": API_KEY},
                          json={"sender": sender, "subject": subject, "body": body}, timeout=20)
        st.json(r.json())

with tab3:
    st.header("⚙️ Run Workflows")
    col1, col2 = st.columns(2)
    if col1.button("Run for this Tenant"):
        r = requests.post(f"{BACKEND}/run-workflows",
                          headers={"x-tenant-id": TENANT_ID, "x-api-key": API_KEY}, timeout=60)
        st.json(r.json())
    if col2.button("Run Global (Cron Secret)"):
        r = requests.post(f"{BACKEND}/run-workflows",
                          headers={"x-cron-secret": CRON_SECRET}, timeout=60)
        st.json(r.json())
