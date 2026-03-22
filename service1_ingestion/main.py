"""
Сервис 1 (ingestion): загрузка TXT → уникальные строки в PostgreSQL → эмбеддинги через LM Studio.

Словарь для Java-разработчика:
- FastAPI — веб-слой (аннотации похожи на Spring Web / JAX-RS).
- SQLAlchemy Session — единица работы с БД, по смыслу как транзакция + EntityManager.
- uvicorn — ASGI-сервер процесса (роль как у встроенного контейнера в Spring Boot).
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Generator, List

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, create_engine, Column, ForeignKey, Integer, Text, func, text
from sqlalchemy.orm import declarative_base, sessionmaker

# --- Строка подключения к БД (аналог JDBC URL) из переменных окружения ---
_pg_user = os.environ.get("POSTGRES_USER", "fuzzy_search")
_pg_pass = os.environ.get("POSTGRES_PASSWORD", "fuzzy_search_password")
_pg_host = os.environ.get("POSTGRES_HOST", "localhost")
_pg_port = os.environ.get("POSTGRES_PORT", "5432")
_pg_db = os.environ.get("POSTGRES_DB", "fuzzy_search_db")
DATABASE_URL = f"postgresql://{_pg_user}:{_pg_pass}@{_pg_host}:{_pg_port}/{_pg_db}"

LM_STUDIO_HOST = os.environ.get("LM_STUDIO_HOST", "127.0.0.1")
LM_STUDIO_PORT = os.environ.get("LM_STUDIO_PORT", "1234")
LM_STUDIO_BASE = f"http://{LM_STUDIO_HOST}:{LM_STUDIO_PORT}"
# Имя модели эмбеддингов в LM Studio (вкладка с загруженной embedding-моделью → идентификатор для API).
# Если пусто — пробуем взять из GET /v1/models.
LM_STUDIO_EMBEDDING_MODEL = os.environ.get("LM_STUDIO_EMBEDDING_MODEL", "").strip()
# Должно совпадать с VECTOR(n) в БД и с моделью (Nomic embed v1.5 → 768; bge-small-en → 384).
EMBEDDING_DIM = int(os.environ.get("EMBEDDING_DIM", "768"))

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
Base = declarative_base()


class Source(Base):
    """Исходные строки (таблица «данные источника»)."""

    __tablename__ = "sources"

    id = Column(Integer, primary_key=True, index=True)
    text_content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=False), server_default=func.now())


class IndexedData(Base):
    """Те же строки + вектор для семантического поиска."""

    __tablename__ = "indexed_data"

    id = Column(Integer, primary_key=True, index=True)
    text_content = Column(Text, nullable=False)
    vector = Column(Vector(EMBEDDING_DIM))
    source_id = Column(Integer, ForeignKey("sources.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=False), server_default=func.now())


Base.metadata.create_all(bind=engine)

app = FastAPI(title="Ingestion Service", version="1.0.0")
templates = Jinja2Templates(directory="templates")
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")
app.mount("/static", StaticFiles(directory="static"), name="static")


@contextmanager
def get_db() -> Generator:
    """Контекстный менеджер сессии БД: yield, затем commit/rollback и close."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    return templates.TemplateResponse("upload.html", {"request": request})


def _lm_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=LM_STUDIO_BASE, timeout=120.0)


async def _resolve_embedding_model_id(client: httpx.AsyncClient) -> str | None:
    if LM_STUDIO_EMBEDDING_MODEL:
        return LM_STUDIO_EMBEDDING_MODEL
    try:
        r = await client.get("/v1/models")
        if r.status_code != 200:
            return None
        models = r.json().get("data") or []
        if not models:
            return None
        for m in models:
            mid = (m.get("id") or "").lower()
            if "embed" in mid:
                return m.get("id")
        return models[0].get("id")
    except Exception:
        return None


async def _request_embeddings(
    client: httpx.AsyncClient, texts: list[str], model_id: str | None
) -> httpx.Response:
    """OpenAI-совместимый /v1/embeddings: у LM Studio часто обязателен ключ model."""
    payloads: list[dict] = []
    if model_id:
        payloads.append({"model": model_id, "input": texts})
    payloads.append({"input": texts})
    payloads.append({"input": texts, "encoding_format": "float"})
    if model_id:
        payloads.append({"model": model_id, "input": texts, "encoding_format": "float"})

    last: httpx.Response | None = None
    for body in payloads:
        last = await client.post("/v1/embeddings", json=body)
        if last.status_code == 200:
            return last
    assert last is not None
    return last


@app.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    max_text_length: int = Form(1500),
):
    if not file.filename or not file.filename.lower().endswith(".txt"):
        raise HTTPException(status_code=400, detail="Разрешены только файлы .txt")

    raw = await file.read()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise HTTPException(status_code=400, detail="Файл должен быть в UTF-8") from e

    lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    if not lines:
        return HTMLResponse("<h1>Файл пуст</h1>")

    # Уникальные строки, порядок первого вхождения (как ordered set)
    unique_lines: List[str] = list(dict.fromkeys(lines))
    # Обрезка по лимиту ТЗ
    unique_lines = [t[:max_text_length] for t in unique_lines]

    # Полная перезапись + новые строки в одной транзакции (flush выдаёт id до commit)
    with get_db() as db:
        db.execute(text("TRUNCATE TABLE sources RESTART IDENTITY CASCADE"))
        rows = [Source(text_content=t) for t in unique_lines]
        db.add_all(rows)
        db.flush()
        source_ids = [r.id for r in rows]

    total_vectors = 0
    batch_size = 10
    lm_errors: list[str] = []
    db_errors: list[str] = []
    model_id: str | None = None

    async with _lm_client() as client:
        model_id = await _resolve_embedding_model_id(client)

        for start in range(0, len(unique_lines), batch_size):
            batch_texts = unique_lines[start : start + batch_size]
            batch_ids = source_ids[start : start + batch_size]

            try:
                response = await _request_embeddings(client, batch_texts, model_id)
                if response.status_code != 200:
                    alt = await client.post("/v1/embeddings", json={"texts": batch_texts})
                    if alt.status_code == 200:
                        response = alt
                if response.status_code != 200:
                    snippet = response.text[:800].replace("<", "&lt;")
                    lm_errors.append(f"HTTP {response.status_code}: {snippet}")
                    continue

                data = response.json()
                items = list(data.get("data") or [])
                if not items:
                    lm_errors.append(
                        "Ответ 200, но поле data пустое — в LM Studio должна быть загружена именно embedding-модель "
                        "(не чат). Задайте LM_STUDIO_EMBEDDING_MODEL=id из списка моделей."
                    )
                    continue
                items.sort(key=lambda x: int(x.get("index", 0)))

                rows_to_add: list[IndexedData] = []
                for item in items:
                    idx = int(item.get("index", 0))
                    emb = item.get("embedding")
                    if emb is None or idx < 0 or idx >= len(batch_texts):
                        continue
                    if len(emb) != EMBEDDING_DIM:
                        db_errors.append(
                            f"Размерность эмбеддинга {len(emb)} ≠ {EMBEDDING_DIM} "
                            f"(колонка vector в БД). Смените модель на {EMBEDDING_DIM}-мерную "
                            f"или задайте EMBEDDING_DIM и пересоздайте схему."
                        )
                        break
                    rows_to_add.append(
                        IndexedData(
                            text_content=batch_texts[idx],
                            vector=emb,
                            source_id=batch_ids[idx],
                        )
                    )

                if rows_to_add:
                    try:
                        with get_db() as db:
                            for row in rows_to_add:
                                db.add(row)
                        total_vectors += len(rows_to_add)
                    except Exception as ex:
                        db_errors.append(str(ex))
            except httpx.RequestError as ex:
                lm_errors.append(f"Сеть до LM Studio ({LM_STUDIO_BASE}): {ex}")
            except Exception as ex:
                lm_errors.append(f"Батч: {ex!r}")

    err_html = ""
    if lm_errors or db_errors:
        parts = []
        if lm_errors:
            parts.append("<h2>Ошибки LM Studio / запроса эмбеддингов</h2><pre style='white-space:pre-wrap;background:#ffebee;padding:12px;'>")
            parts.append("\n---\n".join(lm_errors))
            parts.append("</pre>")
        if db_errors:
            parts.append("<h2>Ошибки сохранения векторов в PostgreSQL</h2><pre style='white-space:pre-wrap;background:#fff3e0;padding:12px;'>")
            parts.append("\n---\n".join(db_errors))
            parts.append("</pre>")
        err_html = "".join(parts)

    return HTMLResponse(
        f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Готово</title></head>
<body style="font-family:sans-serif;max-width:720px;margin:2rem auto;">
<h1>Загрузка завершена</h1>
<ul><li>Уникальных строк: {len(unique_lines)}</li>
<li>Сохранено векторов: {total_vectors}</li>
<li>LM Studio: <code>{LM_STUDIO_BASE}</code></li>
<li>Model id: <code>{model_id or "(не задан)"}</code></li></ul>
{err_html}
<p><a href="/">Загрузить ещё</a></p>
<p style="color:#666;font-size:14px;">Если векторов 0: откройте LM Studio → Local Server → убедитесь, что сервер запущен на порту 1234 и загружена <strong>embedding</strong>-модель. В Docker задайте <code>LM_STUDIO_EMBEDDING_MODEL</code>.</p>
</body></html>"""
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
