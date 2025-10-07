from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from pathlib import Path
import sqlite3, os
from datetime import datetime
from dotenv import load_dotenv

# ---------------------------------------------------------------------
# ✅ Force correct absolute database path (not Python install dir)
# ---------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
DB_DIR = PROJECT_ROOT / "shared" / "data"
DB_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DB_DIR / "saas.db"

print(f"✅ Using DB at: {DB_PATH}")

# ---------------------------------------------------------------------
# ✅ Ensure .env is loaded from backend folder
# ---------------------------------------------------------------------
load_dotenv(BASE_DIR / ".env")

ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "http://localhost:8501,http://localhost:3000").split(",")
CRON_SECRET = os.getenv("CRON_SECRET", "dev-secret")

app = FastAPI(title="AI Virtual Assistant SaaS")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in ALLOWED_ORIGINS if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------
# ✅ Universal DB Connection Helper
# ---------------------------------------------------------------------
def get_conn():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    # Guarantee tables exist for every connection
    conn.execute("""
    CREATE TABLE IF NOT EXISTS tenants(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE,
        api_key TEXT UNIQUE,
        created_at TEXT
    )""")
    conn.execute("""
    CREATE TABLE IF NOT EXISTS emails(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant_id INTEGER,
        external_id TEXT,
        sender TEXT,
        subject TEXT,
        body TEXT,
        parsed_action TEXT,
        processed INTEGER DEFAULT 0,
        created_at TEXT
    )""")
    conn.execute("""
    CREATE TABLE IF NOT EXISTS tasks(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant_id INTEGER,
        title TEXT,
        status TEXT,
        assignee TEXT,
        source TEXT,
        created_at TEXT
    )""")
    conn.execute("""
    CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant_id INTEGER,
        title TEXT,
        description TEXT,
        start_at TEXT,
        end_at TEXT,
        location TEXT,
        external_id TEXT,
        created_at TEXT
    )""")
    conn.execute("""
    CREATE TABLE IF NOT EXISTS logs(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        tenant_id INTEGER,
        level TEXT,
        message TEXT,
        context TEXT,
        created_at TEXT
    )""")
    conn.commit()
    return conn

# ---------------------------------------------------------------------
# ✅ Guarantee tables exist before FastAPI starts
# ---------------------------------------------------------------------
with get_conn() as conn:
    print("🧱 Database initialized (tables verified).")

# ---------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------
class EmailIn(BaseModel):
    sender: Optional[str] = None
    subject: str
    body: str

# ---------------------------------------------------------------------
# Startup Event
# ---------------------------------------------------------------------
@app.on_event("startup")
def startup_event():
    try:
        with get_conn() as conn:
            c = conn.cursor()
            c.execute("SELECT id FROM tenants WHERE name='demo'")
            if not c.fetchone():
                c.execute("INSERT INTO tenants(name, api_key, created_at) VALUES(?,?,?)",
                          ("demo", os.getenv("DEMO_API_KEY", "demo-key"), datetime.utcnow().isoformat()))
                conn.commit()
        print("✅ Demo tenant ready.")
    except Exception as e:
        print("❌ Startup DB error:", e)

# ---------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------
@app.get("/health")
def health():
    return {"ok": True, "db": str(DB_PATH)}

def require_tenant(x_tenant_id: Optional[str], x_api_key: Optional[str]) -> int:
    if not x_tenant_id or not x_api_key:
        raise HTTPException(401, "Missing tenant or API key")
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id FROM tenants WHERE id=? AND api_key=?", (x_tenant_id, x_api_key))
        row = cur.fetchone()
        if not row:
            raise HTTPException(401, "Unauthorized tenant/API key")
        return int(x_tenant_id)

@app.post("/tenant/create")
def create_tenant(name: str):
    api_key = os.urandom(8).hex()
    with get_conn() as conn:
        try:
            conn.execute("INSERT INTO tenants(name, api_key, created_at) VALUES(?,?,?)",
                         (name, api_key, datetime.utcnow().isoformat()))
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(400, "Tenant already exists")
    return {"name": name, "api_key": api_key}

@app.post("/ingest/email")
def ingest_email(payload: EmailIn, x_tenant_id: Optional[str] = Header(None), x_api_key: Optional[str] = Header(None)):
    tenant_id = require_tenant(x_tenant_id, x_api_key)
    lower = (payload.subject + " " + payload.body).lower()
    if any(k in lower for k in ["meeting","schedule","call","zoom","teams"]):
        action = "Schedule Meeting"
    elif any(k in lower for k in ["report","kpi","metrics","analysis"]):
        action = "Generate Report"
    elif any(k in lower for k in ["onboard","add user","provision"]):
        action = "User Provisioning"
    else:
        action = "General Response"

    with get_conn() as conn:
        conn.execute("INSERT INTO emails(tenant_id, sender, subject, body, parsed_action, created_at) VALUES(?,?,?,?,?,?)",
                     (tenant_id, payload.sender, payload.subject, payload.body, action, datetime.utcnow().isoformat()))
        conn.commit()
    return {"status": "stored", "action": action}

@app.get("/tenant/list")
def list_tenants():
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, name, api_key, created_at FROM tenants")
        return {"tenants": cur.fetchall()}


@app.post("/run-workflows")
def run_workflows(request: Request, x_cron_secret: Optional[str] = Header(None),
                  x_tenant_id: Optional[str] = Header(None), x_api_key: Optional[str] = Header(None)):
    if x_cron_secret:
        if x_cron_secret != CRON_SECRET:
            raise HTTPException(401, "Unauthorized cron")
        tenant_id = None
    else:
        tenant_id = require_tenant(x_tenant_id, x_api_key)

    created = []
    with get_conn() as conn:
        cur = conn.cursor()
        if tenant_id:
            cur.execute("SELECT id, subject, parsed_action FROM emails WHERE tenant_id=? AND processed=0", (tenant_id,))
        else:
            cur.execute("SELECT id, subject, parsed_action, tenant_id FROM emails WHERE processed=0")
        rows = cur.fetchall()

        for row in rows:
            if tenant_id:
                eid, subject, action = row
                tid = tenant_id
            else:
                eid, subject, action, tid = row

            if action == "Schedule Meeting":
                start = datetime.utcnow().isoformat()
                conn.execute("INSERT INTO events(tenant_id, title, description, start_at, end_at, location, created_at) VALUES(?,?,?,?,?,?,?)",
                             (tid, subject or "Meeting", "Auto", start, start, "Online", datetime.utcnow().isoformat()))
                created.append({"type": "event", "tenant_id": tid, "subject": subject})
            elif action == "Generate Report":
                conn.execute("INSERT INTO tasks(tenant_id, title, status, assignee, source, created_at) VALUES(?,?,?,?,?,?)",
                             (tid, f"Report: {subject}", "new", "auto", "workflow", datetime.utcnow().isoformat()))
                created.append({"type": "task", "tenant_id": tid, "subject": subject})
            else:
                created.append({"type": "noop", "tenant_id": tid, "subject": subject})
            conn.execute("UPDATE emails SET processed=1 WHERE id=?", (eid,))
        conn.commit()
    return {"processed": len(created), "created": created}
