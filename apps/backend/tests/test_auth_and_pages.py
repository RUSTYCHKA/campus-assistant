import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.ai import rag
from app.api import login_user
from app.core.deps import get_current_user, get_token_payload
from app.core.security import create_token_pair, decode_token, hash_password, verify_password
from app.models import RevokedToken, Role
from app.schemas import LoginRequest
from app.workers import tasks


def test_password_hashing_and_token_pair_roundtrip():
    password = "CorrectHorseBattery1!"
    hashed = hash_password(password)
    assert hashed != password
    assert verify_password(password, hashed)
    assert not verify_password("wrong-password", hashed)

    user_id = str(uuid4())
    access, refresh = create_token_pair(user_id)
    access_payload = decode_token(access)
    refresh_payload = decode_token(refresh)
    assert access_payload["sub"] == user_id and access_payload["type"] == "access"
    assert refresh_payload["sub"] == user_id and refresh_payload["type"] == "refresh"
    assert access_payload["jti"] and access_payload["jti"] != refresh_payload["jti"]


def test_login_checks_credentials_and_returns_tokens():
    user = SimpleNamespace(
        id=uuid4(), username="admin", email="admin@campus.local",
        password_hash=hash_password("UnitTestPassword1!"), is_active=True,
    )
    db = SimpleNamespace(scalar=AsyncMock(return_value=user), execute=AsyncMock(), commit=AsyncMock())

    pair = asyncio.run(login_user(LoginRequest(login="ADMIN", password="UnitTestPassword1!"), db))
    assert decode_token(pair.access_token)["sub"] == str(user.id)
    assert decode_token(pair.refresh_token)["type"] == "refresh"

    with pytest.raises(HTTPException) as error:
        asyncio.run(login_user(LoginRequest(login="admin", password="wrong"), db))
    assert error.value.status_code == 401


def test_access_dependency_rejects_missing_refresh_and_revoked_tokens():
    with pytest.raises(HTTPException) as missing:
        asyncio.run(get_token_payload(None))
    assert missing.value.status_code == 401

    user_id = uuid4()
    access, refresh = create_token_pair(str(user_id))
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=access)
    payload = asyncio.run(get_token_payload(credentials))
    assert payload["sub"] == str(user_id)

    refresh_credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=refresh)
    with pytest.raises(HTTPException) as wrong_type:
        asyncio.run(get_token_payload(refresh_credentials))
    assert wrong_type.value.status_code == 401

    user = SimpleNamespace(id=user_id, is_active=True, role=Role.student)
    db = SimpleNamespace(get=AsyncMock(side_effect=[None, user]))
    assert asyncio.run(get_current_user(payload=payload, db=db)) is user

    revoked_db = SimpleNamespace(get=AsyncMock(return_value=RevokedToken(jti=payload["jti"])))
    with pytest.raises(HTTPException) as revoked:
        asyncio.run(get_current_user(payload=payload, db=revoked_db))
    assert revoked.value.status_code == 401


def test_chunk_pages_keeps_page_numbers_for_each_chunk():
    pages = [
        (1, "Первая страница с правилом. " * 6),
        (2, "Вторая страница с условием. " * 6),
        (None, "Текст без указания страницы."),
    ]
    chunks = rag.chunk_pages(pages, max_chars=80, overlap=10)

    assert any("Первая" in chunk and page == 1 for chunk, page in chunks)
    assert any("Вторая" in chunk and page == 2 for chunk, page in chunks)
    assert any("без указания" in chunk and page is None for chunk, page in chunks)
    assert not any("Первая" in chunk and page != 1 for chunk, page in chunks)
    assert not any("Вторая" in chunk and page != 2 for chunk, page in chunks)


def test_index_document_stores_page_in_chunks_and_qdrant_payload():
    stored_records = []

    class EmbeddingModel:
        def encode(self, texts, normalize_embeddings=True):
            return SimpleNamespace(tolist=lambda: [[0.1, 0.2] for _ in texts])

    class QdrantStub:
        payloads = []

        def collection_exists(self, _name):
            return True

        def upsert(self, collection_name, points):
            self.payloads = [point.payload for point in points]

    def add_all(records):
        for record in records:
            record.id = uuid4()
        stored_records.extend(records)

    db = SimpleNamespace(add_all=add_all, flush=AsyncMock())
    document = SimpleNamespace(
        id=uuid4(), title="Правила", filename="rules.pdf", category="general",
        allowed_roles=["student"], allowed_groups=[],
    )
    qdrant = QdrantStub()
    with patch.object(rag, "_models", return_value=(EmbeddingModel(), object())), \
            patch.object(rag, "_qdrant", return_value=qdrant):
        count = asyncio.run(rag.index_document(db, document, [(1, "Текст первой страницы."), (2, "Текст второй страницы.")]))

    assert count == 2
    assert [record.page for record in stored_records] == [1, 2]
    assert [payload["page"] for payload in qdrant.payloads] == [1, 2]


def test_extract_pages_pdf_skips_empty_pages_and_keeps_numbers(tmp_path, monkeypatch):
    class Page:
        def __init__(self, text):
            self.text = text

        def extract_text(self):
            return self.text

    class Reader:
        def __init__(self, _path):
            self.pages = [Page("Первая страница"), Page("   "), Page("Третья страница")]

    monkeypatch.setattr(tasks, "PdfReader", Reader)
    path = tmp_path / "document.pdf"
    path.write_bytes(b"%PDF-1.4")
    assert tasks.extract_pages(path) == [(1, "Первая страница"), (3, "Третья страница")]
