-- Первый шаг init: расширение vector (в образе pgvector/pgvector оно уже в ОС, здесь — включение в БД).
-- Выполняется только при пустом томе данных PostgreSQL.
CREATE EXTENSION IF NOT EXISTS vector;
