from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, StringConstraints
from typing_extensions import Annotated

from app.models import Role, TicketStatus

Password = Annotated[str, StringConstraints(min_length=12, max_length=128)]


class LoginRequest(BaseModel):
    login: str = Field(min_length=1, max_length=255)
    password: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


class UserCreate(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=80)
    full_name: str = Field(min_length=2, max_length=180)
    password: Password
    role: Role = Role.student
    group_id: UUID | None = None


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=180)
    role: Role | None = None
    group_id: UUID | None = None
    is_active: bool | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: EmailStr
    username: str
    full_name: str
    role: Role
    is_active: bool


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)


class FeedbackCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class TicketCreate(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    category: str = Field(min_length=2, max_length=60)
    description: str = Field(min_length=5, max_length=10000)
    conversation_context: str | None = Field(default=None, max_length=10000)


class TicketReply(BaseModel):
    content: str = Field(min_length=1, max_length=10000)


class TicketStatusUpdate(BaseModel):
    status: TicketStatus


class ScheduleCreate(BaseModel):
    group_id: UUID
    subject: str = Field(min_length=1, max_length=180)
    teacher: str | None = None
    room: str | None = None
    starts_at: datetime
    ends_at: datetime
    test_data: bool = False


class DeadlineCreate(BaseModel):
    group_id: UUID
    subject: str = Field(min_length=1, max_length=180)
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    due_at: datetime
    resource_url: HttpUrl | None = None
    test_data: bool = False


class MessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    status: str
    sources: list[dict[str, Any]]
    created_at: datetime


class ConversationOut(BaseModel):
    id: UUID
    title: str
    archived: bool
    created_at: datetime
    updated_at: datetime
    messages: list[MessageOut] = []
