-- Выполнить вручную, если база уже создана со столбцом vector(384), а модель теперь 768-мерная (Nomic и т.п.).
-- Не кладите этот файл в docker-entrypoint-initdb.d — только ручной запуск.

DROP INDEX IF EXISTS idx_indexed_data_vector_hnsw;
TRUNCATE TABLE indexed_data;
ALTER TABLE indexed_data DROP COLUMN vector;
ALTER TABLE indexed_data ADD COLUMN vector vector(2560);
CREATE INDEX IF NOT EXISTS idx_indexed_data_vector_hnsw
    ON indexed_data USING hnsw (vector vector_cosine_ops);
