"""
Сервис 2 (search): запрос → эмбеддинг в LM Studio → ближайшие векторы в pgvector.

Java-аналогии: FastAPI = REST-контроллер; Pydantic = DTO/валидация;
Session + text(SQL) = JDBC + PreparedStatement (параметры :qv, :k).
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any, Generator, List

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pgvector.sqlalchemy import Vector
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, create_engine, Column, ForeignKey, Integer, Text, func, text
from sqlalchemy.orm import declarative_base, sessionmaker

_pg_user = os.environ.get("POSTGRES_USER", "fuzzy_search")
_pg_pass = os.environ.get("POSTGRES_PASSWORD", "fuzzy_search_password")
_pg_host = os.environ.get("POSTGRES_HOST", "localhost")
_pg_port = os.environ.get("POSTGRES_PORT", "5432")
_pg_db = os.environ.get("POSTGRES_DB", "fuzzy_search_db")
DATABASE_URL = f"postgresql://{_pg_user}:{_pg_pass}@{_pg_host}:{_pg_port}/{_pg_db}"

LM_STUDIO_HOST = os.environ.get("LM_STUDIO_HOST", "127.0.0.1")
LM_STUDIO_PORT = os.environ.get("LM_STUDIO_PORT", "1234")
LM_STUDIO_BASE = f"http://{LM_STUDIO_HOST}:{LM_STUDIO_PORT}"

DEFAULT_TOP_K = int(os.environ.get("SEARCH_TOP_K", "25"))

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
Base = declarative_base()


class Source(Base):
    """Таблица sources создаётся init-скриптом / сервисом 1; здесь модель нужна только чтобы SQLAlchemy понял FK indexed_data.source_id → sources.id при create_all()."""

    __tablename__ = "sources"

    id = Column(Integer, primary_key=True)
    text_content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=False), server_default=func.now())


class IndexedData(Base):
    __tablename__ = "indexed_data"

    id = Column(Integer, primary_key=True, index=True)
    text_content = Column(Text, nullable=False)
    vector = Column(Vector(384))
    source_id = Column(Integer, ForeignKey("sources.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=False), server_default=func.now())


Base.metadata.create_all(bind=engine)

app = FastAPI(title="Search Service", version="1.0.0")
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")


@contextmanager
def get_db() -> Generator:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


class SearchRequestBody(BaseModel):
    """Тело POST /search (как JSON body в Spring @RequestBody)."""

    query: str
    top_k: int = Field(default=DEFAULT_TOP_K, ge=1, le=100)


def _embedding_to_pg_vector_literal(values: List[float]) -> str:
    """Строка вида '[0.1,0.2,...]' для CAST(... AS vector) — только float, безопасно."""
    return "[" + ",".join(str(float(x)) for x in values) + "]"


def _lm_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=LM_STUDIO_BASE, timeout=120.0)


@app.get("/health")
async def health_check():
    return {"status": "ok", "lm_studio_base": LM_STUDIO_BASE}


@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    return templates.TemplateResponse("search.html", {"request": request})


@app.post("/search")
async def search(body: SearchRequestBody):
    q = (body.query or "").strip()
    if not q:
        raise HTTPException(status_code=400, detail="Пустой запрос")

    top_k = body.top_k

    async with _lm_client() as client:
        response = await client.post("/v1/embeddings", json={"input": [q]})
        if response.status_code != 200:
            response = await client.post("/v1/embeddings", json={"texts": [q]})
        if response.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"LM Studio недоступен или вернул {response.status_code}: {response.text[:300]}",
            )
        data = response.json()
        embeddings = data.get("data") or []
        if not embeddings:
            raise HTTPException(status_code=502, detail="LM Studio не вернул эмбеддинг")
        query_embedding: List[float] = embeddings[0].get("embedding") or []
        if not query_embedding:
            raise HTTPException(status_code=502, detail="Пустой вектор запроса")

    vec_lit = _embedding_to_pg_vector_literal(query_embedding)

    # Оператор <=> — косинусное расстояние (согласовано с HNSW vector_cosine_ops в schema.sql)
    sql = text(
        """
        SELECT id, text_content,
               (1 - (vector <=> CAST(:qv AS vector))) AS similarity,
               (vector <=> CAST(:qv AS vector)) AS distance
        FROM indexed_data
        ORDER BY vector <=> CAST(:qv AS vector)
        LIMIT :k
        """
    )

    with get_db() as db:
        rows = db.execute(sql, {"qv": vec_lit, "k": top_k}).mappings().all()

    results: List[dict[str, Any]] = []
    for row in rows:
        results.append(
            {
                "id": row["id"],
                "text": row["text_content"],
                "similarity": round(float(row["similarity"]), 4),
                "distance": round(float(row["distance"]), 6),
            }
        )

    return {"query": q, "results_count": len(results), "results": results}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
