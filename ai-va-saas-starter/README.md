# AI VA SaaS Starter

## Backend
cd backend
python -m venv .venv && . .venv/Scripts/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app:app --reload --port 8000

Docs: http://localhost:8000/docs

## Dashboard
cd dashboard
python -m venv .venv && . .venv/Scripts/activate
pip install -r requirements.txt
set BACKEND_URL=http://localhost:8000
set TENANT_ID=1
set API_KEY=demo-key
streamlit run app.py
