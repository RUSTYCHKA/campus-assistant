import logging
import hashlib
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.graph import assistant_graph
from app.ai.cache import invalidate_answer_cache
from app.ai.privacy import redact_personal_data
from app.ai.rag import document_accessible
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import bearer_scheme, get_current_user, require_roles
from app.core.security import create_token_pair, decode_token, hash_password, verify_password
from app.models import (
    AcademicGroup, Conversation, Deadline, Document, DocumentChunk, DocumentStatus,
    DocumentVersion,
    Message, MessageFeedback, RequestMetric, RevokedToken, Role, ScheduleEvent, StudentProfile,
    SupportTicket, TicketMessage, TicketStatus, User,
)
from app.schemas import (
    ConversationCreate, DeadlineCreate, FeedbackCreate, LoginRequest, LogoutRequest, MessageCreate, RefreshRequest,
    ScheduleCreate, TicketCreate, TicketReply, TicketStatusUpdate, TokenPair,
    UserCreate, UserOut,
    UserUpdate,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")
Student = Annotated[User, Depends(require_roles(Role.student))]
Staff = Annotated[User, Depends(require_roles(Role.curator, Role.admin))]
Admin = Annotated[User, Depends(require_roles(Role.admin))]
CurrentUser = Annotated[User, Depends(get_current_user)]
DB = Annotated[AsyncSession, Depends(get_db)]


def _token_expiry(payload: dict) -> datetime:
    exp = payload.get("exp")
    if isinstance(exp, (int, float)):
        return datetime.fromtimestamp(exp, tz=timezone.utc)
    return datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_days)


async def _revoke_token(db: AsyncSession, payload: dict) -> None:
    jti = payload.get("jti")
    if not jti or await db.get(RevokedToken, str(jti)) is not None:
        return
    db.add(RevokedToken(jti=str(jti), expires_at=_token_expiry(payload)))


@router.post("/auth/login", response_model=TokenPair)
async def login_user(data: LoginRequest, db: DB):
    login_value = data.login.strip().lower()
    user = await db.scalar(
        select(User).where(
            or_(func.lower(User.username) == login_value, func.lower(User.email) == login_value)
        )
    )
    if user is None or not verify_password(data.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Неверный логин или пароль")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Учётная запись заблокирована")
    await db.execute(delete(RevokedToken).where(RevokedToken.expires_at <= datetime.now(timezone.utc)))
    access, refresh = create_token_pair(str(user.id))
    await db.commit()
    return TokenPair(access_token=access, refresh_token=refresh)


@router.post("/auth/refresh", response_model=TokenPair)
async def refresh_tokens(data: RefreshRequest, db: DB):
    try:
        payload = decode_token(data.refresh_token)
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Недействительный refresh-токен") from exc
    if payload.get("type") != "refresh" or not payload.get("sub") or not payload.get("jti"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Недействительный refresh-токен")
    if await db.get(RevokedToken, str(payload["jti"])) is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Сессия завершена")
    try:
        user_id = UUID(str(payload["sub"]))
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Недействительный refresh-токен") from exc
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Пользователь не найден или заблокирован")
    await _revoke_token(db, payload)
    access, refresh = create_token_pair(str(user.id))
    await db.commit()
    return TokenPair(access_token=access, refresh_token=refresh)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout_user(
    data: LogoutRequest,
    db: DB,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
):
    if data.refresh_token:
        try:
            payload = decode_token(data.refresh_token)
        except jwt.PyJWTError:
            payload = None
        if payload and payload.get("type") == "refresh":
            await _revoke_token(db, payload)
    if credentials and credentials.scheme.lower() == "bearer":
        try:
            payload = decode_token(credentials.credentials)
        except jwt.PyJWTError:
            payload = None
        if payload and payload.get("type") == "access":
            await _revoke_token(db, payload)
    await db.commit()


@router.get("/me")
async def profile(user: CurrentUser, db: DB):
    profile = await db.scalar(select(StudentProfile).where(StudentProfile.user_id == user.id))
    group = await db.get(AcademicGroup, profile.group_id) if profile and profile.group_id else None
    return {
        "id": str(user.id), "email": user.email, "username": user.username,
        "full_name": user.full_name, "role": user.role.value,
        "group": group.name if group else None,
        "program": group.program if group else None,
        "course": profile.course if profile else None,
    }


@router.get("/documents/{document_id}/file")
async def document_file(document_id: UUID, user: CurrentUser, db: DB):
    document = await db.get(Document, document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Документ не найден")
    profile_group_id = await db.scalar(
        select(StudentProfile.group_id).where(StudentProfile.user_id == user.id)
    )
    group_id = str(profile_group_id) if profile_group_id else None
    if not document_accessible(user.role.value, document.allowed_roles, document.allowed_groups, group_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Нет доступа к документу")
    path = Path(document.file_path)
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Файл документа недоступен")
    return FileResponse(
        path,
        filename=document.filename,
        media_type=document.content_type or "application/octet-stream",
        content_disposition_type="inline",
    )


@router.get("/dashboard")
async def student_dashboard(user: CurrentUser, db: DB):
    if user.role != Role.student:
        return {"profile": {"full_name": user.full_name, "group": None}, "schedule": [], "deadlines": [], "tickets": []}
    profile = await db.get(StudentProfile, user.id)
    if profile is None or profile.group_id is None:
        return {"profile": {"full_name": user.full_name, "group": None}, "schedule": [], "deadlines": [], "tickets": []}
    group = await db.get(AcademicGroup, profile.group_id)
    now = datetime.now(timezone.utc)
    events = await db.scalars(
        select(ScheduleEvent).where(ScheduleEvent.group_id == profile.group_id, ScheduleEvent.starts_at >= now)
        .order_by(ScheduleEvent.starts_at).limit(4)
    )
    deadlines = await db.scalars(
        select(Deadline).where(Deadline.group_id == profile.group_id, Deadline.due_at >= now)
        .order_by(Deadline.due_at).limit(4)
    )
    tickets = await db.scalars(
        select(SupportTicket).where(SupportTicket.user_id == user.id)
        .order_by(SupportTicket.updated_at.desc()).limit(3)
    )
    return {
        "profile": {"full_name": user.full_name, "group": group.name if group else None,
                    "program": group.program if group else None, "course": profile.course},
        "schedule": [_schedule(event) for event in events.all()],
        "deadlines": [_deadline(item) for item in deadlines.all()],
        "tickets": [_ticket(item) for item in tickets.all()],
    }


@router.get("/conversations")
async def conversations(user: Student, db: DB):
    rows = await db.scalars(
        select(Conversation).where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc())
    )
    return [{"id": str(item.id), "title": item.title, "archived": item.archived, "updated_at": item.updated_at}
            for item in rows.all()]


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(data: ConversationCreate, user: Student, db: DB):
    item = Conversation(user_id=user.id, title=data.title or "Новый диалог")
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return {"id": str(item.id), "title": item.title, "messages": []}


async def _owned_conversation(db: AsyncSession, conversation_id: UUID, user_id: UUID) -> Conversation:
    conversation = await db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
    )
    if conversation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Диалог не найден")
    return conversation


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: UUID, user: Student, db: DB):
    conversation = await _owned_conversation(db, conversation_id, user.id)
    rows = await db.scalars(select(Message).where(Message.conversation_id == conversation.id).order_by(Message.created_at))
    messages = list(rows.all())
    assistant_ids = [message.id for message in messages if message.role == "assistant"]
    ratings: dict[UUID, int] = {}
    if assistant_ids:
        feedback_rows = await db.execute(
            select(MessageFeedback.message_id, MessageFeedback.rating).where(
                MessageFeedback.user_id == user.id, MessageFeedback.message_id.in_(assistant_ids)
            )
        )
        ratings = {message_id: rating for message_id, rating in feedback_rows.all()}
    return {
        "id": str(conversation.id), "title": conversation.title, "archived": conversation.archived,
        "messages": [_message(message, ratings.get(message.id)) for message in messages],
    }


@router.post("/conversations/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
async def send_message(conversation_id: UUID, data: MessageCreate, user: Student, db: DB, request: Request):
    started = perf_counter()
    metrics: dict = {}
    conversation = await _owned_conversation(db, conversation_id, user.id)
    history = await db.scalars(
        select(Message).where(Message.conversation_id == conversation.id).order_by(Message.created_at.desc()).limit(12)
    )
    user_message = Message(conversation_id=conversation.id, role="user", content=data.content, status="completed")
    db.add(user_message)
    if conversation.title == "Новый диалог":
        conversation.title = data.content[:80]
    conversation.updated_at = datetime.now(timezone.utc)
    await db.flush()
    graph_started = perf_counter()
    try:
        result = await assistant_graph.ainvoke(
            {"question": data.content, "user": user, "db": db,
             "redis": request.app.state.redis,
             "history": [
                 {"role": item.role, "content": item.content}
                 for item in reversed(history.all())
             ],
             "request_id": getattr(request.state, "request_id", None),
             "conversation_id": str(conversation.id),
             "message_id": str(user_message.id),
             "metrics": metrics}
        )
    except Exception as exc:
        logger.exception("Assistant graph failed", extra={
            "request_id": getattr(request.state, "request_id", None),
            "user_id": str(user.id),
            "conversation_id": str(conversation.id),
        })
        _add_request_metric(db, user=user, conversation=conversation, user_message=user_message, request=request,
                            question=data.content, started=started, graph_ms=_ms(graph_started),
                            metrics=metrics, status_value="error", error_type=type(exc).__name__)
        await db.commit()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Не удалось получить ответ ассистента. Попробуйте позже.") from exc
    answer = Message(
        conversation_id=conversation.id, role="assistant", content=result["answer"],
        sources=result.get("sources", []), status="completed",
    )
    db.add(answer)
    _add_request_metric(db, user=user, conversation=conversation, user_message=user_message, request=request,
                        question=data.content, started=started, graph_ms=_ms(graph_started),
                        metrics=metrics, status_value="ok")
    await db.commit()
    await db.refresh(user_message)
    await db.refresh(answer)
    return {"user_message": _message(user_message), "assistant_message": _message(answer)}


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conversation_id: UUID, user: Student, db: DB):
    conversation = await _owned_conversation(db, conversation_id, user.id)
    await db.delete(conversation)
    await db.commit()


@router.post("/messages/{message_id}/feedback", status_code=status.HTTP_204_NO_CONTENT)
async def rate_message(message_id: UUID, data: FeedbackCreate, user: Student, db: DB):
    message = await db.scalar(
        select(Message).join(Conversation).where(
            Message.id == message_id, Message.role == "assistant", Conversation.user_id == user.id
        )
    )
    if message is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ответ не найден")
    previous = await db.scalar(select(MessageFeedback).where(
        MessageFeedback.message_id == message_id, MessageFeedback.user_id == user.id
    ))
    if previous:
        previous.rating, previous.comment = data.rating, data.comment
    else:
        db.add(MessageFeedback(message_id=message_id, user_id=user.id, rating=data.rating, comment=data.comment))
    await db.commit()


@router.get("/schedule")
async def schedule(user: Student, db: DB, start: datetime | None = None, end: datetime | None = None):
    profile = await db.get(StudentProfile, user.id)
    if not profile or not profile.group_id:
        return []
    query = select(ScheduleEvent).where(ScheduleEvent.group_id == profile.group_id)
    if start:
        query = query.where(ScheduleEvent.starts_at >= start)
    if end:
        query = query.where(ScheduleEvent.starts_at < end)
    rows = await db.scalars(query.order_by(ScheduleEvent.starts_at))
    return [_schedule(item) for item in rows.all()]


@router.get("/deadlines")
async def deadlines(user: Student, db: DB, upcoming: bool = True):
    profile = await db.get(StudentProfile, user.id)
    if not profile or not profile.group_id:
        return []
    query = select(Deadline).where(Deadline.group_id == profile.group_id)
    if upcoming:
        query = query.where(Deadline.due_at >= datetime.now(timezone.utc))
    rows = await db.scalars(query.order_by(Deadline.due_at))
    return [_deadline(item) for item in rows.all()]


@router.get("/tickets")
async def tickets(user: CurrentUser, db: DB):
    if user.role == Role.student:
        rows = await db.scalars(
            select(SupportTicket).where(SupportTicket.user_id == user.id)
            .order_by(SupportTicket.updated_at.desc())
        )
        return [_ticket(item) for item in rows.all()]
    rows = await db.execute(
        select(SupportTicket, User.full_name).join(User, SupportTicket.user_id == User.id)
        .order_by(SupportTicket.updated_at.desc())
    )
    return [_ticket(item, user_name=user_name) for item, user_name in rows.all()]


@router.post("/tickets", status_code=status.HTTP_201_CREATED)
async def create_ticket(data: TicketCreate, user: Student, db: DB):
    ticket = SupportTicket(
        user_id=user.id, subject=data.subject, category=data.category,
        conversation_context=data.conversation_context,
    )
    db.add(ticket)
    await db.flush()
    db.add(TicketMessage(ticket_id=ticket.id, author_id=user.id, content=data.description))
    await db.commit()
    await db.refresh(ticket)
    return _ticket(ticket)


async def _authorized_ticket(ticket_id: UUID, user: User, db: AsyncSession) -> SupportTicket:
    ticket = await db.get(SupportTicket, ticket_id)
    if ticket is None or (user.role == Role.student and ticket.user_id != user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Обращение не найдено")
    return ticket


@router.get("/tickets/{ticket_id}")
async def get_ticket(ticket_id: UUID, user: CurrentUser, db: DB):
    ticket = await _authorized_ticket(ticket_id, user, db)
    rows = await db.execute(
        select(TicketMessage, User)
        .join(User, TicketMessage.author_id == User.id)
        .where(TicketMessage.ticket_id == ticket.id)
        .order_by(TicketMessage.created_at)
    )
    messages = [{
        "id": str(item.id), "author_id": str(item.author_id), "content": item.content,
        "author_name": author.full_name, "author_role": author.role.value,
        "created_at": item.created_at,
    } for item, author in rows.all()]
    return {
        **_ticket(ticket),
        "context": ticket.conversation_context,
        "messages": messages,
    }


@router.post("/tickets/{ticket_id}/messages", status_code=status.HTTP_201_CREATED)
async def reply_ticket(ticket_id: UUID, data: TicketReply, user: CurrentUser, db: DB):
    ticket = await _authorized_ticket(ticket_id, user, db)
    if user.role == Role.student and ticket.status not in {TicketStatus.waiting_student, TicketStatus.in_progress}:
        raise HTTPException(status.HTTP_409_CONFLICT, "На это обращение пока нельзя ответить")
    db.add(TicketMessage(ticket_id=ticket.id, author_id=user.id, content=data.content))
    ticket.status = TicketStatus.waiting_student if user.role != Role.student else TicketStatus.in_progress
    ticket.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return {"ok": True}


@router.patch("/tickets/{ticket_id}/status")
async def update_ticket_status(ticket_id: UUID, data: TicketStatusUpdate, user: Staff, db: DB):
    ticket = await _authorized_ticket(ticket_id, user, db)
    ticket.status = data.status
    ticket.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return _ticket(ticket)


@router.get("/admin/stats")
async def admin_stats(user: Admin, db: DB):
    total_users = await db.scalar(select(func.count(User.id)))
    conversation_count = await db.scalar(select(func.count(Conversation.id)))
    ticket_count = await db.scalar(select(func.count(SupportTicket.id)))
    document_count = await db.scalar(select(func.count(Document.id)))
    indexed_count = await db.scalar(select(func.count(Document.id)).where(Document.status == DocumentStatus.indexed))
    failed_count = await db.scalar(select(func.count(Document.id)).where(Document.status == DocumentStatus.failed))
    message_count = await db.scalar(select(func.count(Message.id)).where(Message.role == "user"))
    return {"users": total_users, "conversations": conversation_count, "tickets": ticket_count,
            "documents": document_count, "indexed_documents": indexed_count, "failed_documents": failed_count,
            "user_messages": message_count}


@router.get("/admin/users", response_model=list[UserOut])
async def list_users(user: Admin, db: DB, search: str | None = None):
    query = select(User).order_by(User.created_at.desc())
    if search:
        query = query.where((User.email.ilike(f"%{search}%")) | (User.full_name.ilike(f"%{search}%")))
    rows = await db.scalars(query.limit(200))
    return rows.all()


@router.get("/admin/groups")
async def admin_groups(user: Admin, db: DB):
    rows = await db.scalars(select(AcademicGroup).order_by(AcademicGroup.name))
    return [{"id": str(group.id), "name": group.name, "program": group.program, "year": group.year} for group in rows.all()]


@router.post("/admin/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(data: UserCreate, user: Admin, db: DB):
    if await db.scalar(select(User.id).where((User.email == data.email) | (User.username == data.username))):
        raise HTTPException(status.HTTP_409_CONFLICT, "Пользователь с таким логином или email уже существует")
    if data.group_id and await db.get(AcademicGroup, data.group_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Учебная группа не найдена")
    created = User(email=data.email.lower(), username=data.username, full_name=data.full_name,
                   password_hash=hash_password(data.password), role=data.role)
    db.add(created)
    await db.flush()
    if data.role == Role.student:
        db.add(StudentProfile(user_id=created.id, group_id=data.group_id))
    await db.commit()
    await db.refresh(created)
    return created


@router.patch("/admin/users/{user_id}/active")
async def set_user_active(user_id: UUID, active: bool, user: Admin, db: DB):
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Пользователь не найден")
    if target.id == user.id and not active:
        raise HTTPException(status.HTTP_409_CONFLICT, "Нельзя заблокировать собственную учётную запись")
    target.is_active = active
    await db.commit()
    return {"id": str(target.id), "is_active": target.is_active}


@router.patch("/admin/users/{user_id}")
async def update_user(user_id: UUID, data: UserUpdate, user: Admin, db: DB):
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Пользователь не найден")
    values = data.model_dump(exclude_unset=True)
    if "group_id" in values and values["group_id"] and await db.get(AcademicGroup, values["group_id"]) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Учебная группа не найдена")
    if "role" in values and values["role"] is not None:
        target.role = values.pop("role")
    for key in ("full_name", "is_active"):
        if key in values and values[key] is not None:
            setattr(target, key, values[key])
    profile = await db.get(StudentProfile, target.id)
    if target.role == Role.student:
        if profile is None:
            profile = StudentProfile(user_id=target.id, group_id=values.get("group_id"))
            db.add(profile)
        elif "group_id" in values:
            profile.group_id = values["group_id"]
    elif profile is not None:
        await db.delete(profile)
    await db.commit()
    return {"id": str(target.id), "full_name": target.full_name, "role": target.role.value,
            "is_active": target.is_active, "group_id": str(profile.group_id) if profile and profile.group_id else None}


@router.get("/admin/documents")
async def list_documents(user: Admin, db: DB, search: str | None = None, document_status: DocumentStatus | None = None):
    query = select(Document).order_by(Document.created_at.desc())
    if search:
        query = query.where((Document.title.ilike(f"%{search}%")) | (Document.filename.ilike(f"%{search}%")))
    if document_status:
        query = query.where(Document.status == document_status)
    rows = await db.scalars(query.limit(200))
    return [_document(item) for item in rows.all()]


@router.post("/admin/documents", status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    user: Admin, db: DB, request: Request, file: UploadFile = File(...),
    category: str = Query(default="general", max_length=80),
):
    allowed_extensions = {".pdf", ".docx", ".txt", ".md", ".html", ".htm"}
    filename = Path((file.filename or "document").replace("\\", "/")).name
    extension = Path(filename).suffix.lower()
    if extension not in allowed_extensions:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Поддерживаются PDF, DOCX, TXT, Markdown и HTML")
    os.makedirs(settings.upload_dir, exist_ok=True)
    path = Path(settings.upload_dir) / f"{uuid.uuid4().hex}{extension}"
    total = 0
    try:
        with path.open("wb") as target:
            while content := await file.read(1024 * 1024):
                total += len(content)
                if total > settings.max_upload_bytes:
                    raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Файл превышает допустимый размер")
                target.write(content)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    if total == 0:
        path.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Нельзя загрузить пустой файл")
    item = Document(
        title=Path(filename).stem[:255], filename=filename, file_path=str(path),
        content_type=file.content_type or "application/octet-stream", category=category, uploaded_by=user.id,
    )
    item.add_processing_log("Файл сохранён. Передаю задачу индексации в очередь.")
    db.add(item)
    await invalidate_answer_cache(request.app.state.redis, "document_uploaded")
    await db.commit()
    await db.refresh(item)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    db.add(DocumentVersion(document_id=item.id, version=1, file_path=str(path), checksum=digest,
                           status=DocumentStatus.uploaded))
    await db.commit()
    from app.workers.tasks import index_document_task

    try:
        index_document_task.delay(str(item.id))
    except Exception as exc:
        item.status = DocumentStatus.failed
        item.error = str(exc)[:2000]
        item.add_processing_log(f"Не удалось поставить задачу в очередь: {exc}", level="error")
        await db.commit()
        raise
    return _document(item)


@router.post("/admin/documents/{document_id}/reindex", status_code=status.HTTP_202_ACCEPTED)
async def reindex_document(document_id: UUID, user: Admin, db: DB, request: Request):
    item = await db.get(Document, document_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Документ не найден")
    item.status, item.error = DocumentStatus.uploaded, None
    item.processing_logs = []
    item.add_processing_log("Переиндексация запрошена. Передаю задачу в очередь.")
    await invalidate_answer_cache(request.app.state.redis, "document_reindex_requested")
    await db.commit()
    from app.workers.tasks import index_document_task
    try:
        index_document_task.delay(str(item.id))
    except Exception as exc:
        item.status = DocumentStatus.failed
        item.error = str(exc)[:2000]
        item.add_processing_log(f"Не удалось поставить задачу в очередь: {exc}", level="error")
        await db.commit()
        raise
    return _document(item)


@router.delete("/admin/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: UUID, user: Admin, db: DB, request: Request):
    item = await db.get(Document, document_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Документ не найден")
    try:
        from qdrant_client import QdrantClient, models
        client = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)
        if client.collection_exists(settings.qdrant_collection):
            client.delete(
                collection_name=settings.qdrant_collection,
                points_selector=models.FilterSelector(
                    filter=models.Filter(must=[models.FieldCondition(
                        key="document_id", match=models.MatchValue(value=str(item.id))
                    )])
                ),
            )
    except Exception as exc:
        logger.exception("Failed deleting document vectors", extra={"document_id": str(document_id)})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Не удалось удалить векторы документа") from exc
    await invalidate_answer_cache(request.app.state.redis, "document_deleted")
    Path(item.file_path).unlink(missing_ok=True)
    await db.delete(item)
    await db.commit()


@router.get("/admin/schedule")
async def admin_schedule(user: Admin, db: DB):
    rows = await db.scalars(select(ScheduleEvent).order_by(ScheduleEvent.starts_at))
    return [_schedule(item) for item in rows.all()]


@router.post("/admin/schedule", status_code=status.HTTP_201_CREATED)
async def create_schedule(data: ScheduleCreate, user: Admin, db: DB):
    if data.ends_at <= data.starts_at or await db.get(AcademicGroup, data.group_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Проверьте группу и время занятия")
    item = ScheduleEvent(**data.model_dump())
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return _schedule(item)


@router.delete("/admin/schedule/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_schedule(event_id: UUID, user: Admin, db: DB):
    item = await db.get(ScheduleEvent, event_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Занятие не найдено")
    await db.delete(item)
    await db.commit()


@router.put("/admin/schedule/{event_id}")
async def update_schedule(event_id: UUID, data: ScheduleCreate, user: Admin, db: DB):
    item = await db.get(ScheduleEvent, event_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Занятие не найдено")
    if data.ends_at <= data.starts_at or await db.get(AcademicGroup, data.group_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Проверьте группу и время занятия")
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    await db.commit()
    await db.refresh(item)
    return _schedule(item)


@router.get("/admin/deadlines")
async def admin_deadlines(user: Admin, db: DB):
    rows = await db.scalars(select(Deadline).order_by(Deadline.due_at))
    return [_deadline(item) for item in rows.all()]


@router.post("/admin/deadlines", status_code=status.HTTP_201_CREATED)
async def create_deadline(data: DeadlineCreate, user: Admin, db: DB):
    if await db.get(AcademicGroup, data.group_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Учебная группа не найдена")
    values = data.model_dump()
    values["resource_url"] = str(values["resource_url"]) if values["resource_url"] else None
    item = Deadline(**values)
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return _deadline(item)


@router.delete("/admin/deadlines/{deadline_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_deadline(deadline_id: UUID, user: Admin, db: DB):
    item = await db.get(Deadline, deadline_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Дедлайн не найден")
    await db.delete(item)
    await db.commit()


@router.put("/admin/deadlines/{deadline_id}")
async def update_deadline(deadline_id: UUID, data: DeadlineCreate, user: Admin, db: DB):
    item = await db.get(Deadline, deadline_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Дедлайн не найден")
    if await db.get(AcademicGroup, data.group_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Учебная группа не найдена")
    values = data.model_dump()
    values["resource_url"] = str(values["resource_url"]) if values["resource_url"] else None
    for key, value in values.items():
        setattr(item, key, value)
    await db.commit()
    await db.refresh(item)
    return _deadline(item)


def _ms(started: float) -> float:
    return round((perf_counter() - started) * 1000, 2)


def _add_request_metric(
    db: AsyncSession, *, user: User, conversation: Conversation, user_message: Message, request: Request,
    question: str, started: float, graph_ms: float, metrics: dict, status_value: str,
    error_type: str | None = None,
) -> None:
    total_ms = _ms(started)
    stage_ms = {
        "graph_ms": graph_ms,
        "outside_graph_ms": round(max(total_ms - graph_ms, 0), 2),
        "cache_ms": metrics.get("cache_ms"),
        "retrieval_ms": metrics.get("retrieval_ms"),
        "retrieval_stages_ms": metrics.get("retrieval_stages_ms"),
        "llm_ms": metrics.get("llm_ms"),
    }
    db.add(RequestMetric(
        user_id=user.id,
        username=user.username,
        role=user.role.value,
        conversation_id=conversation.id,
        message_id=user_message.id,
        request_id=getattr(request.state, "request_id", None),
        route=metrics.get("route"),
        status=status_value,
        source=metrics.get("source") or ("error" if status_value == "error" else None),
        question_preview=redact_personal_data(question)[:200],
        total_ms=total_ms,
        stage_ms={key: value for key, value in stage_ms.items() if value is not None},
        llm_model=metrics.get("llm_model"),
        llm_ms=metrics.get("llm_ms"),
        prompt_tokens=metrics.get("prompt_tokens"),
        completion_tokens=metrics.get("completion_tokens"),
        cost_estimate=metrics.get("cost_estimate"),
        cost_currency=settings.llm_cost_currency if metrics.get("cost_estimate") is not None else None,
        cache_status=metrics.get("cache_status"),
        source_count=metrics.get("source_count"),
        cited_count=metrics.get("cited_count"),
        citation_status=metrics.get("citation_status"),
        answer_chars=metrics.get("answer_chars"),
        error_type=error_type,
    ))


def _request_metric_row(item: RequestMetric) -> dict:
    return {
        "id": str(item.id), "created_at": item.created_at, "username": item.username, "role": item.role,
        "route": item.route, "status": item.status, "source": item.source, "question": item.question_preview,
        "total_ms": item.total_ms, "llm_ms": item.llm_ms,
        "prompt_tokens": item.prompt_tokens, "completion_tokens": item.completion_tokens,
        "cost_estimate": item.cost_estimate, "cost_currency": item.cost_currency,
        "cache_status": item.cache_status, "source_count": item.source_count, "cited_count": item.cited_count,
        "citation_status": item.citation_status, "answer_chars": item.answer_chars,
        "error_type": item.error_type, "request_id": item.request_id,
        "conversation_id": str(item.conversation_id) if item.conversation_id else None,
        "message_id": str(item.message_id) if item.message_id else None,
    }


def _round(value) -> float | None:
    return round(float(value), 2) if value is not None else None


@router.get("/admin/requests/summary")
async def admin_requests_summary(user: Admin, db: DB, hours: int = Query(default=24, ge=1, le=2160)):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    condition = RequestMetric.created_at >= since
    totals = (await db.execute(select(
        func.count(RequestMetric.id),
        func.count(RequestMetric.id).filter(RequestMetric.status == "error"),
        func.avg(RequestMetric.total_ms),
        func.percentile_cont(0.5).within_group(RequestMetric.total_ms),
        func.percentile_cont(0.95).within_group(RequestMetric.total_ms),
        func.max(RequestMetric.total_ms),
        func.avg(RequestMetric.llm_ms),
        func.sum(RequestMetric.prompt_tokens),
        func.sum(RequestMetric.completion_tokens),
        func.sum(RequestMetric.cost_estimate),
    ).where(condition))).one()
    by_source = await db.execute(
        select(RequestMetric.source, func.count(RequestMetric.id), func.avg(RequestMetric.total_ms))
        .where(condition).group_by(RequestMetric.source)
    )
    return {
        "hours": hours,
        "requests": totals[0],
        "errors": totals[1],
        "avg_total_ms": _round(totals[2]),
        "p50_total_ms": _round(totals[3]),
        "p95_total_ms": _round(totals[4]),
        "max_total_ms": _round(totals[5]),
        "avg_llm_ms": _round(totals[6]),
        "prompt_tokens": totals[7] or 0,
        "completion_tokens": totals[8] or 0,
        "cost_estimate": _round(totals[9]) or 0,
        "cost_currency": settings.llm_cost_currency,
        "by_source": [
            {"source": row[0] or "unknown", "count": row[1], "avg_total_ms": _round(row[2])}
            for row in by_source.all()
        ],
    }


@router.get("/admin/requests")
async def admin_requests(
    user: Admin, db: DB,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    source: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    username: str | None = None,
):
    query = select(RequestMetric)
    if source:
        query = query.where(RequestMetric.source == source)
    if status_filter:
        query = query.where(RequestMetric.status == status_filter)
    if username:
        query = query.where(RequestMetric.username == username)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    rows = await db.scalars(query.order_by(RequestMetric.created_at.desc()).offset(offset).limit(limit))
    return {"total": total, "items": [_request_metric_row(item) for item in rows.all()]}


@router.get("/admin/requests/{request_row_id}")
async def admin_request_detail(request_row_id: UUID, user: Admin, db: DB):
    item = await db.get(RequestMetric, request_row_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Запись не найдена")
    return {**_request_metric_row(item), "llm_model": item.llm_model, "stage_ms": item.stage_ms}


def _message(item: Message, rating: int | None = None) -> dict:
    return {"id": str(item.id), "role": item.role, "content": item.content, "status": item.status,
            "sources": item.sources, "rating": rating, "created_at": item.created_at}


def _schedule(item: ScheduleEvent) -> dict:
    return {"id": str(item.id), "group_id": str(item.group_id), "subject": item.subject, "teacher": item.teacher,
            "room": item.room, "starts_at": item.starts_at, "ends_at": item.ends_at, "test_data": item.test_data}


def _deadline(item: Deadline) -> dict:
    return {"id": str(item.id), "group_id": str(item.group_id), "subject": item.subject, "title": item.title,
            "description": item.description, "due_at": item.due_at, "resource_url": item.resource_url,
            "test_data": item.test_data}


def _ticket(item: SupportTicket, user_name: str | None = None) -> dict:
    return {"id": str(item.id), "user_id": str(item.user_id), "user_name": user_name,
            "subject": item.subject, "category": item.category, "status": item.status.value,
            "created_at": item.created_at, "updated_at": item.updated_at}


def _document(item: Document) -> dict:
    return {"id": str(item.id), "title": item.title, "filename": item.filename, "category": item.category,
            "status": item.status.value, "error": item.error, "processing_logs": item.processing_logs,
            "created_at": item.created_at}
