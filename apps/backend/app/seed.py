import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import (
    AcademicGroup, Deadline, Role, ScheduleEvent, StudentProfile, SupportTicket,
    TicketMessage, TicketStatus, User,
)

LEGACY_DEMO_EMAILS = ("student2@example.test", "curator@example.test")


async def seed():
    async with SessionLocal() as db:
        group = await db.scalar(select(AcademicGroup).where(AcademicGroup.name == "ТЕСТ-01"))
        if group is None:
            group = AcademicGroup(name="ТЕСТ-01", program="[ТЕСТ] Демонстрационное направление", year=1)
            db.add(group)
            await db.flush()
        accounts = (
            (
                settings.seed_admin_email, settings.seed_admin_username,
                "Администратор", Role.admin, settings.seed_admin_password,
            ),
            (
                settings.seed_student_email, settings.seed_student_username,
                "Студент", Role.student, settings.seed_student_password,
            ),
        )
        users: dict[Role, User] = {}
        for email, username, full_name, role, password in accounts:
            email, username = email.strip().lower(), username.strip()
            if len(password) < 12 or password.startswith("SET_A_"):
                raise ValueError(
                    f"Задайте собственный пароль для {username} в SEED_ADMIN_PASSWORD / "
                    "SEED_STUDENT_PASSWORD (не короче 12 символов, не placeholder из .env.example)"
                )
            user = await db.scalar(
                select(User).where((User.username == username) | (User.email == email))
            )
            if user is None:
                user = User(
                    email=email, username=username, full_name=full_name, role=role,
                    password_hash=hash_password(password),
                )
                db.add(user)
                await db.flush()
            else:
                user.email, user.username, user.full_name = email, username, full_name
                user.role, user.is_active = role, True
                user.password_hash = hash_password(password)
            if role == Role.student:
                profile = await db.get(StudentProfile, user.id)
                if profile is None:
                    db.add(StudentProfile(user_id=user.id, group_id=group.id, course=1))
                else:
                    profile.group_id = group.id
                    profile.course = profile.course or 1
            users[role] = user
        configured_ids = {user.id for user in users.values()}
        legacy_users = await db.scalars(select(User).where(User.email.in_(LEGACY_DEMO_EMAILS)))
        for legacy in legacy_users.all():
            if legacy.id not in configured_ids:
                await db.delete(legacy)
        now = datetime.now(timezone.utc)
        if await db.scalar(select(ScheduleEvent.id).limit(1)) is None:
            for offset, hour, subject, room in (
                (1, 10, "[ТЕСТ] Введение в программирование", "Ауд. Т-101"),
                (2, 12, "[ТЕСТ] Математический анализ", "Ауд. Т-202"),
                (3, 14, "[ТЕСТ] Проектный семинар", "Ауд. Т-305"),
            ):
                starts = (now + timedelta(days=offset)).replace(hour=hour, minute=0, second=0, microsecond=0)
                db.add(ScheduleEvent(group_id=group.id, subject=subject, room=room, teacher="[ТЕСТ] Преподаватель",
                                     starts_at=starts, ends_at=starts + timedelta(minutes=90), test_data=True))
        if await db.scalar(select(Deadline.id).limit(1)) is None:
            for offset, subject, title in (
                (4, "[ТЕСТ] Введение в программирование", "[ТЕСТ] Лабораторная работа 1"),
                (7, "[ТЕСТ] Математический анализ", "[ТЕСТ] Домашнее задание 1"),
            ):
                db.add(Deadline(group_id=group.id, subject=subject, title=title,
                                description="Вымышленная демонстрационная запись.", due_at=now + timedelta(days=offset),
                                test_data=True))
        student = users[Role.student]
        if await db.scalar(select(SupportTicket.id).limit(1)) is None:
            ticket = SupportTicket(user_id=student.id, subject="[ТЕСТ] Демонстрационное обращение",
                                   category="other", status=TicketStatus.new)
            db.add(ticket)
            await db.flush()
            db.add(TicketMessage(ticket_id=ticket.id, author_id=student.id,
                                 content="[ТЕСТ] Это вымышленное обращение для локальной проверки."))
        await db.commit()
        admin = users[Role.admin]
        print("Seed completed. Accounts:")
        print(f"  admin:   {admin.username} / {admin.email}")
        print(f"  student: {student.username} / {student.email}")
        print("Passwords are taken from SEED_ADMIN_PASSWORD and SEED_STUDENT_PASSWORD (or local defaults).")
        print("All academic data is fictional and test-only.")


if __name__ == "__main__":
    asyncio.run(seed())
