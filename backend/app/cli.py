"""python -m app.cli admin EMAIL PASSWORD  |  python -m app.cli seed"""
import asyncio, random, sys
from passlib.hash import argon2
from .db import *

async def main(cmd, *args):
    async with SessionLocal() as s:
        if cmd == "admin":
            s.add(User(email=args[0].lower(), password_hash=argon2.hash(args[1]), full_name="Администратор", role="admin"))
        else:  # синтетические данные по п. 6.7.7
            skills = [Skill(name=n, kind="skill") for n in ("Python", "ML", "SQL", "Статистика", "React")]
            s.add_all(skills + [Skill(name="ИИ", kind="direction")])
            password = argon2.hash("Test12345")
            async def user(email, role):
                u = User(email=email, password_hash=password, full_name=email.split("@")[0], role=role)
                s.add(u)
                await s.flush()
                return u
            labs, students, vacs = [], [], []
            for i in range(50):
                labs.append(Lab(user=await user(f"lab{i}@test.kz", "lab"), name=f"Лаборатория {i}"))
            for i in range(1000):
                students.append(Student(user=await user(f"student{i}@test.kz", "student"), skills=random.sample(skills, 2)))
            for i in range(200):
                vacs.append(Vacancy(lab=random.choice(labs), title=f"Проект {i}", description="Тестовая вакансия", direction="ИИ",
                                    work_format="hybrid", status="published", skills=random.sample(skills, 2)))
            s.add_all(labs + students + vacs)
            await s.flush()
            for i in range(3000):
                s.add(Application(vacancy=vacs[i % 200], student=students[i % 1000 if i < 1000 else (i + i // 1000) % 1000],
                                  cover_letter="Тест", match_score=random.randint(0, 100)))
        await s.commit()

asyncio.run(main(*sys.argv[1:]))
