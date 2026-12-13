import asyncio, os
os.environ.update(SECRET_KEY="test-secret-key-at-least-32-bytes-long", DATABASE_URL="sqlite+aiosqlite:///./test.db", GEMINI_API_KEY="")
from fastapi.testclient import TestClient
from app.db import Base, engine
from app.main import app

async def reset():
    async with engine.begin() as c:
        await c.run_sync(Base.metadata.drop_all)
        await c.run_sync(Base.metadata.create_all)

def test_register_login_rights():
    asyncio.run(reset())
    api = TestClient(app)
    user = dict(email="s@test.kz", password="Test12345", full_name="S", role="student", consent=True)
    assert api.post("/api/auth/register/", json=user).status_code == 201
    assert api.post("/api/auth/register/", json=user).status_code == 400
    access = api.post("/api/auth/token/", json=user).json()["access"]
    api.headers["Authorization"] = f"Bearer {access}"
    assert api.get("/api/profile/").json()["email"] == "s@test.kz"
    assert api.get("/api/vacancies/").json() == []
    assert api.get("/api/reports.csv").status_code == 403
