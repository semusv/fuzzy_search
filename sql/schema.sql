-- Схема fuzzy_search. В Docker: после sql/init/00-vector-extension.sql (первый запуск с пустым томом).
-- При ручном применении этого файла строка ниже тоже создаёт расширение, если его ещё нет.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS sources (
    id SERIAL PRIMARY KEY,
    text_content TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_sources_text ON sources(text_content);
CREATE TABLE IF NOT EXISTS indexed_data (
    id SERIAL PRIMARY KEY,
    text_content TEXT NOT NULL,
    vector VECTOR(2560),
    source_id INTEGER REFERENCES sources(id) ON DELETE CASCADE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
-- -- HNSW + vector_cosine_ops согласованы с оператором <=> (косинусное расстояние) в запросах
-- CREATE INDEX IF NOT EXISTS idx_indexed_data_vector_hnsw ON indexed_data USING hnsw (vector vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_indexed_data_vector_ivfflat ON indexed_data USING ivfflat (vector vector_cosine_ops) WITH (lists = 100);