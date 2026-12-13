import csv, io, os, re
from datetime import date, timedelta
from typing import Literal
import jwt
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from passlib.hash import argon2
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from .admin import setup_admin
from .db import *
from .services import *

SECRET = os.environ["SECRET_KEY"]
app = FastAPI(title="Научные лаборатории")
app.add_middleware(CORSMiddleware, allow_origins=env("CORS_ORIGINS", "http://localhost:5173").split(","),
                   allow_methods=["*"], allow_headers=["*"])
setup_admin(app, SECRET)
bearer = HTTPBearer(auto_error=False)
Format = Literal["onsite", "hybrid", "remote"]

@app.middleware("http")
async def guard(request: Request, call_next):
    ip = request.client.host if request.client else ""
    actor.set((None, ip))
    try:
        limit(f"ip:{ip}", 100, 60)
    except HTTPException as e:
        return JSONResponse({"detail": e.detail}, 429)
    return await call_next(request)

async def db():
    async with SessionLocal() as s:
        yield s

def token(user, kind, life):
    return jwt.encode({"sub": str(user.id), "type": kind, "exp": datetime.now(timezone.utc) + life}, SECRET, "HS256")

async def user_from(raw, kind, s):
    try:
        data = jwt.decode(raw, SECRET, ["HS256"])
        assert data["type"] == kind
    except Exception:
        raise HTTPException(401, "Войдите заново")
    u = await s.get(User, int(data["sub"]))
    if not u or u.blocked or u.deleted:
        raise HTTPException(401, "Доступ закрыт")
    return u

async def optional_user(c=Depends(bearer), s=Depends(db)):
    if not c:
        return None
    u = await user_from(c.credentials, "access", s)
    actor.set((u.id, actor.get()[1]))
    return u

def need(*roles):
    async def check(u=Depends(optional_user)):
        if not u:
            raise HTTPException(401, "Нужен вход")
        if roles and u.role not in roles:
            raise HTTPException(403, "Недостаточно прав")
        return u
    return check

async def profile_of(s, u):
    return await s.scalar(select(Student if u.role == "student" else Lab).filter_by(user_id=u.id))

class Register(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, pattern=r"\D")
    full_name: str = Field(min_length=1, max_length=150)
    role: Literal["student", "lab"]
    consent: Literal[True]

class Login(BaseModel):
    email: str
    password: str

class Refresh(BaseModel):
    refresh: str

class ProfileIn(BaseModel):
    full_name: str | None = Field(None, min_length=1, max_length=150)
    experience: str | None = Field(None, max_length=3000)
    preferred_format: Format | Literal[""] | None = None
    resume_url: str | None = Field(None, pattern=r"^(https?://.*)?$")
    github_url: str | None = Field(None, pattern=r"^(https?://.*)?$")
    scholar_url: str | None = Field(None, pattern=r"^(https?://.*)?$")
    skills: list[int] | None = None
    name: str | None = Field(None, max_length=200)
    description: str | None = Field(None, max_length=3000)
    directions: str | None = None
    contact_email: EmailStr | None = None
    website: str | None = Field(None, pattern=r"^(https?://.*)?$")

class VacancyIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=5000)
    direction: str
    work_format: Format
    places: int = Field(1, ge=1, le=50)
    deadline: date | None = None
    skills: list[int]

class ApplyIn(BaseModel):
    vacancy: int
    cover_letter: str = Field(min_length=1, max_length=3000)

class StatusIn(BaseModel):
    status: Literal["review", "accepted", "rejected"]

def cols(obj, *skip):
    return {c.key: getattr(obj, c.key) for c in obj.__table__.columns if c.key not in ("embedding", "deleted", *skip)}

def vacancy_out(v):
    return {**cols(v), "lab_name": v.lab.name, "skills": [x.id for x in v.skills]}

def student_out(p):
    return {**cols(p), "full_name": p.user.full_name, "email": p.user.email, "skills": [x.id for x in p.skills]}

def app_out(a, role):
    out = {**cols(a), "vacancy_title": a.vacancy.title, "profile": student_out(a.student)}
    if role == "student":
        del out["match_score"], out["ai_summary"]
    return out

async def pick(s, ids):
    return list(await s.scalars(select(Skill).where(Skill.id.in_(ids), Skill.deleted.is_(False))))

@app.post("/api/auth/register/", status_code=201)
async def register(d: Register, request: Request, s=Depends(db)):
    limit(f"reg:{request.client.host}", 5, 3600)
    email = d.email.lower()
    if await s.scalar(select(User).filter_by(email=email)):
        raise HTTPException(400, "Этот email уже зарегистрирован")
    u = User(email=email, password_hash=argon2.hash(d.password), full_name=d.full_name, role=d.role, consent_at=now())
    s.add(u)
    await s.flush()
    s.add((Student if d.role == "student" else Lab)(user_id=u.id))
    await s.commit()

@app.post("/api/auth/token/")
async def login(d: Login, request: Request, s=Depends(db)):
    key = f"login:{request.client.host}:{d.email.lower()}"
    limit(key, 5, 900, record=False)
    u = await s.scalar(select(User).filter_by(email=d.email.lower(), deleted=False, blocked=False))
    if not u or not argon2.verify(d.password, u.password_hash):
        limit(key, 5, 900)
        raise HTTPException(401, "Неверный email или пароль")
    return {"access": token(u, "access", timedelta(minutes=15)), "refresh": token(u, "refresh", timedelta(days=7))}

@app.post("/api/auth/refresh/")
async def refresh(d: Refresh, s=Depends(db)):
    u = await user_from(d.refresh, "refresh", s)
    return {"access": token(u, "access", timedelta(minutes=15))}

@app.get("/api/me/")
async def me(u=Depends(need())):
    return {"email": u.email, "role": u.role}

@app.get("/api/profile/")
async def get_profile(u=Depends(need("student", "lab")), s=Depends(db)):
    p = await profile_of(s, u)
    return student_out(p) if u.role == "student" else cols(p)

@app.patch("/api/profile/")
async def set_profile(d: ProfileIn, u=Depends(need("student", "lab")), s=Depends(db)):
    p, data = await profile_of(s, u), d.model_dump(exclude_unset=True, exclude_none=True)
    if u.role == "student":
        if "skills" in data:
            chosen = await pick(s, data.pop("skills"))
            if sum(x.kind == "skill" for x in chosen) > 30 or sum(x.kind == "direction" for x in chosen) > 10:
                raise HTTPException(400, "Не более 30 навыков и 10 интересов")
            p.skills = chosen
        if "full_name" in data:
            p.user.full_name = data["full_name"]
        p.embedding = None
    for k, v in data.items():
        if k in p.__table__.columns:
            setattr(p, k, v)
    if u.role == "student" and env("GEMINI_API_KEY"):
        try:
            await embed(p, profile_text(p))
        except Exception:
            log.exception("LLM")
    await s.commit()
    return student_out(p) if u.role == "student" else cols(p)

@app.get("/api/skills/")
async def skills(s=Depends(db)):
    return [cols(x) for x in await s.scalars(select(Skill).filter_by(deleted=False).order_by(Skill.name))]

@app.post("/api/skills/import/")
async def import_skills(file: UploadFile, u=Depends(need("admin")), s=Depends(db)):
    names = set(await s.scalars(select(Skill.name)))
    added = 0
    for row in csv.reader(io.StringIO((await file.read(1_000_000)).decode("utf-8-sig"))):
        if row and row[0].strip() and row[0].strip() not in names:
            kind = row[1].strip() if len(row) > 1 and row[1].strip() in ("skill", "tag", "direction") else "skill"
            s.add(Skill(name=row[0].strip(), kind=kind))
            names.add(row[0].strip())
            added += 1
    await s.commit()
    return {"added": added}

@app.get("/api/vacancies/")
async def vacancies(search: str = "", direction: str = "", work_format: str = "", mine: bool = False, page: int = 1,
                    request: Request = None, u=Depends(optional_user), s=Depends(db)):
    q = select(Vacancy).join(Lab).join(User).where(Vacancy.deleted.is_(False))
    if mine and u:
        q = q.where(Lab.user_id == u.id)
    else:
        q = q.where(Vacancy.status == "published", User.blocked.is_(False))
    if search:
        q = q.where(or_(Vacancy.title.icontains(search), Vacancy.description.icontains(search), Lab.name.icontains(search)))
    if direction:
        q = q.where(Vacancy.direction == direction)
    if work_format:
        q = q.where(Vacancy.work_format == work_format)
    for i in request.query_params.getlist("skills"):
        q = q.where(Vacancy.skills.any(Skill.id == int(i)))
    q = q.order_by(Vacancy.created_at.desc()).offset((max(page, 1) - 1) * 20).limit(20)
    return [vacancy_out(v) for v in await s.scalars(q)]

async def own(s, u, vid):
    v = await s.get(Vacancy, vid)
    if not v or v.deleted or v.lab.user_id != u.id:
        raise HTTPException(404, "Вакансия не найдена")
    return v

async def fill(s, v, d):
    chosen = await pick(s, d.skills)
    if not 1 <= sum(x.kind == "skill" for x in chosen) <= 20 or sum(x.kind == "tag" for x in chosen) > 10:
        raise HTTPException(400, "Нужно от 1 до 20 навыков и не более 10 тегов")
    if not await s.scalar(select(Skill).filter_by(name=d.direction, kind="direction", deleted=False)):
        raise HTTPException(400, "Выберите направление из списка")
    if d.deadline and d.deadline < date.today():
        raise HTTPException(400, "Срок приёма уже прошёл")
    for k, val in d.model_dump(exclude={"skills"}).items():
        setattr(v, k, val)
    v.skills, v.embedding = chosen, None

@app.post("/api/vacancies/", status_code=201)
async def create_vacancy(d: VacancyIn, u=Depends(need("lab")), s=Depends(db)):
    lab = await profile_of(s, u)
    if not lab.name:
        raise HTTPException(400, "Сначала заполните профиль лаборатории")
    v = Vacancy(lab=lab, status="draft", reject_reason="", skills=[])
    await fill(s, v, d)
    s.add(v)
    await s.commit()
    return vacancy_out(v)

@app.patch("/api/vacancies/{vid}/")
async def edit_vacancy(vid: int, d: VacancyIn, u=Depends(need("lab")), s=Depends(db)):
    v = await own(s, u, vid)
    await fill(s, v, d)
    v.status = {"published": "pending", "closed": "draft"}.get(v.status, v.status)
    await s.commit()
    return vacancy_out(v)

@app.post("/api/vacancies/{vid}/{step}/")
async def move(vid: int, step: Literal["submit", "close", "delete"], u=Depends(need("lab")), s=Depends(db)):
    v = await own(s, u, vid)
    if step == "delete":
        v.deleted = True
    elif (step, v.status) == ("submit", "draft"):
        v.status = "pending"
    elif (step, v.status) == ("close", "published"):
        v.status = "closed"
    else:
        raise HTTPException(400, "Недопустимый переход статуса")
    await s.commit()

@app.post("/api/applications/", status_code=201)
async def apply(d: ApplyIn, tasks: BackgroundTasks, u=Depends(need("student")), s=Depends(db)):
    p, v = await profile_of(s, u), await s.get(Vacancy, d.vacancy)
    if not v or v.deleted or v.status != "published" or v.lab.user.blocked or (v.deadline and v.deadline < date.today()):
        raise HTTPException(400, "Вакансия недоступна")
    if not p.skills:
        raise HTTPException(400, "Сначала заполните навыки в профиле")
    if await s.scalar(select(Application).filter_by(vacancy_id=v.id, student_id=p.id)):
        raise HTTPException(400, "Вы уже откликнулись")
    a = Application(vacancy=v, student=p, cover_letter=d.cover_letter, status="new", ai_summary="")
    await score(a)
    s.add(a)
    await s.commit()
    tasks.add_task(send_mail, v.lab.user.email, f"Новый отклик на вакансию «{v.title}»")
    return app_out(a, "student")

async def visible_apps(s, u, vacancy=None):
    q = select(Application).join(Vacancy).join(Lab).join(Student, Application.student_id == Student.id)
    q = q.where((Student.user_id if u.role == "student" else Lab.user_id) == u.id, Application.deleted.is_(False))
    if vacancy:
        q = q.where(Application.vacancy_id == vacancy)
    order = Application.created_at.desc() if u.role == "student" else Application.match_score.desc()
    return list(await s.scalars(q.order_by(order)))

@app.get("/api/applications/")
async def applications(vacancy: int | None = None, u=Depends(need("student", "lab")), s=Depends(db)):
    return [app_out(a, u.role) for a in await visible_apps(s, u, vacancy)]

async def lab_app(s, u, aid):
    a = await s.get(Application, aid)
    if not a or a.vacancy.lab.user_id != u.id:
        raise HTTPException(404, "Отклик не найден")
    return a

@app.post("/api/applications/{aid}/status/")
async def set_status(aid: int, d: StatusIn, tasks: BackgroundTasks, u=Depends(need("lab")), s=Depends(db)):
    a = await lab_app(s, u, aid)
    if a.status in ("accepted", "rejected"):
        raise HTTPException(400, "Решение уже принято")
    a.status = d.status
    await s.commit()
    label = {"review": "На рассмотрении", "accepted": "Принята", "rejected": "Отклонена"}[d.status]
    tasks.add_task(send_mail, a.student.user.email, f"Отклик на «{a.vacancy.title}»: {label}")

@app.post("/api/applications/{aid}/rescore/")
async def rescore(aid: int, u=Depends(need("lab")), s=Depends(db)):
    a = await lab_app(s, u, aid)
    await score(a)
    await s.commit()

@app.get("/api/vacancies/{vid}/applications.{fmt}")
async def export_apps(vid: int, fmt: str, u=Depends(need("lab")), s=Depends(db)):
    await own(s, u, vid)
    rows = [["ФИО", "Email", "Статус", "Match Score"]]
    rows += [[a.student.user.full_name, a.student.user.email, a.status, a.match_score] for a in await visible_apps(s, u, vid)]
    return export(rows, fmt)

@app.get("/api/reports.{fmt}")
async def report(fmt: str, u=Depends(need("admin")), s=Depends(db)):
    rows = [["Показатель", "Значение", "Количество"]]
    for name, column in (("Вакансии", Vacancy.status), ("Пользователи", User.role)):
        rows += [[name, k, n] for k, n in await s.execute(select(column, func.count()).group_by(column))]
    rows.append(["Отклики", "всего", await s.scalar(select(func.count(Application.id)))])
    return export(rows, fmt)
