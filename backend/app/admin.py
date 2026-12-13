import asyncio
from passlib.hash import argon2
from sqladmin import Admin, ModelView
from sqladmin.authentication import AuthenticationBackend
from sqlalchemy import select
from .db import *
from .services import limit, send_mail

class Auth(AuthenticationBackend):
    async def login(self, request):
        form = await request.form()
        key = f"admin:{request.client.host}"
        limit(key, 5, 900)
        async with SessionLocal() as s:
            u = await s.scalar(select(User).filter_by(email=form["username"].lower(), role="admin", blocked=False))
        if not u or not argon2.verify(form["password"], u.password_hash):
            return False
        request.session["uid"] = u.id
        return True
    async def logout(self, request):
        request.session.clear()
        return True
    async def authenticate(self, request):
        async with SessionLocal() as s:
            u = await s.get(User, request.session.get("uid") or 0)
        if not u or u.blocked or u.role != "admin":
            return False
        actor.set((u.id, request.client.host))
        return True

class Safe(ModelView):
    can_delete = False

class Users(Safe, model=User):
    can_create = False
    column_list = ["id", "email", "full_name", "role", "blocked"]
    column_searchable_list = ["email", "full_name"]
    form_columns = ["blocked", "block_reason"]
    async def on_model_change(self, data, model, is_created, request):
        if data.get("blocked") != model.blocked and not (data.get("block_reason") or "").strip():
            raise ValueError("Укажите причину блокировки или разблокировки")

class Vacancies(Safe, model=Vacancy):
    can_create = False
    column_list = ["id", "title", "lab", "status"]
    column_sortable_list = ["status"]
    form_columns = ["status", "reject_reason", "deleted"]
    async def on_model_change(self, data, model, is_created, request):
        new = data.get("status")
        if new == model.status:
            return
        if model.status != "pending" or new not in ("published", "draft"):
            raise ValueError("Модерация: только pending -> published или draft")
        if new == "draft" and not (data.get("reject_reason") or "").strip():
            raise ValueError("Укажите причину возврата")
        async with SessionLocal() as s:
            v = await s.get(Vacancy, model.id)
        text = f"Вакансия «{v.title}»: " + ("опубликована" if new == "published" else f"возвращена: {data['reject_reason']}")
        asyncio.get_running_loop().run_in_executor(None, send_mail, v.lab.user.email, text)

class Skills(Safe, model=Skill):
    column_list = ["name", "kind", "deleted"]
    form_columns = ["name", "kind", "deleted"]

class Logs(Safe, model=AuditLog):
    can_create = can_edit = False
    column_list = ["created_at", "entity", "entity_id", "user_id", "ip", "old", "new"]

def setup_admin(app, secret):
    admin = Admin(app, engine, authentication_backend=Auth(secret_key=secret))
    for view in (Users, Vacancies, Skills, Logs):
        admin.add_view(view)
