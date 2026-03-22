# Fuzzy Search — Система поиска по текстам с векторными эмбеддингами

## Описание проекта

Это двухсервисная система поиска по текстам, использующая векторные эмбеддинги для семантического поиска. Проект полностью написан на Python с использованием Flask для веб-интерфейсов и PostgreSQL с расширением pgvector для хранения векторов.

### Архитектура системы

```
┌─────────────────────────────────────────────────────────────┐
│                    Service 1 (Ingestion)                     │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │  Веб-формы для загрузки TXT файлов                    │ │
│  │  ───────────────────────────────────────────────────── │ │
│  │  • Загрузка TXT файла                                 │ │
│  │  • Парсинг текста (до 1500 символов на строку)        │ │
│  │  • Уникальные строки в БД (таблица source_data)        │ │
│  │  • Генерация векторов через LM Studio                  │ │
│  │  • Сохранение векторов (таблица vector_data)            │ │
│  └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│              PostgreSQL с pgvector (База данных)             │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │  Таблица source_data (исходные данные)                 │ │
│  │    - id, text, created_at                              │ │
│  │                                                         │ │
│  │  Таблица vector_data (векторные данные)                 │ │
│  │    - id, text, vector_embedding (384 dim), created_at  │ │
│  │                                                         │ │
│  │  Индекс ivfflat для быстрого поиска                     │ │
│  └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                   Service 2 (Search)                         │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │  Веб-интерфейс для поиска                              │ │
│  │  ───────────────────────────────────────────────────── │ │
│  │  • Ввод поискового запроса                              │ │
│  │  • Семантический поиск по векторам                     │ │
│  │  • Отображение топ-25 результатов                      │ │
│  │  • Метрики сходства (cosine similarity)                │ │
│  │  • Цветовое кодирование релевантности                  │ │
│  └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

## Требования

- Docker
- Docker Compose
- PostgreSQL 16 с расширением pgvector
- LM Studio (localhost:1234) — опционально, для генерации эмбеддингов
- Python 3.10+ (для локального запуска без Docker)

## Структура проекта

```
fuzzy_search/
├── sql/
│   └── schema.sql                    # SQL-скрипт для создания таблиц
├── service1_ingestion/               # Сервис загрузки данных
│   ├── main.py                       # Backend на Flask
│   ├── templates/
│   │   └── upload.html               # Веб-форма загрузки
│   └── uploads/                      # Временное хранилище файлов
├── service2_search/                  # Сервис поиска
│   ├── main.py                       # Backend на Flask
│   └── templates/
│       └── search.html               # Веб-форма поиска
├── helm/                             # Helm charts для Kubernetes
│   ├── service1-ingestion/           # Chart для Service 1
│   │   ├── Chart.yaml
│   │   ├── values.yaml
│   │   └── templates/
│   └── service2-search/              # Chart для Service 2
│       ├── Chart.yaml
│       ├── values.yaml
│       └── templates/
├── Dockerfile                        # Dockerfile для сервисов
├── docker-compose.yml                # Docker Compose конфигурация
└── requirements.txt                  # Зависимости Python
```

## Запуск через Docker Compose (Рекомендуется)

### 1. Подготовка PostgreSQL

Убедитесь, что у вас установлен Docker. Запустите команду:

```bash
docker-compose up -d postgres
```

Это запустит PostgreSQL. Дайте базе немного времени на инициализацию (около 1-2 минут).

### 2. Установка pgvector

Запустите отдельный контейнер для установки расширения pgvector:

```bash
docker run --rm --name pgvector-setup \
  --network fuzzy_search_default \
  -e PGVECTOR_HOST=postgres \
  -e PGVECTOR_PORT=5432 \
  -e PGVECTOR_USER=fuzzy_search \
  -e PGVECTOR_PASSWORD=fuzzy_search_password \
  -e PGVECTOR_DB=fuzzy_search_db \
  --env-file .env \
  python3 -c "
import psycopg2
conn = psycopg2.connect(
  host='postgres',
  port=5432,
  user='fuzzy_search',
  password='fuzzy_search_password',
  database='fuzzy_search_db'
)
cursor = conn.cursor()
cursor.execute('CREATE EXTENSION IF NOT EXISTS vector;')
conn.commit()
cursor.close()
conn.close()
print('pgvector установлен!')
"
```

### 3. Создание таблиц

Примените SQL-скрипт для создания таблиц:

```bash
docker-compose exec -T postgres bash -c '
  psql -U fuzzy_search -d fuzzy_search_db -f /app/schema.sql
'
```

### 4. Запуск сервисов

Запустите все сервисы:

```bash
docker-compose up -d
```

### 5. Проверка запуска

Убедитесь, что все контейнеры запущены:

```bash
docker-compose ps
```

### 6. Проверка PostgreSQL и pgvector

Проверьте, что pgvector установлен:

```bash
docker-compose exec -T postgres psql -U fuzzy_search -d fuzzy_search_db -c "\dx"
```

Вы должны увидеть расширение vector.

## Запуск через Docker Compose (без pgvector)

Если у вас уже есть PostgreSQL в докере (например, от Oracle) и вы хотите использовать существующую базу данных:

```bash
docker-compose -f docker-compose.yml -f docker-compose-no-pgvector.yml up -d
```

Примените SQL-скрипт к вашей базе данных:

```bash
psql -h localhost -U postgres -d fuzzy_search_db -f sql/schema.sql
```

## Локальный запуск (без Docker)

### 1. Установка зависимостей

```bash
pip install -r requirements.txt
```

### 2. Создание `.env` файла

Создайте файл `.env` в корне проекта с следующим содержимым:

```env
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=fuzzy_search_db
POSTGRES_USER=fuzzy_search
POSTGRES_PASSWORD=your_password

LM_STUDIO_HOST=localhost
LM_STUDIO_PORT=1234

# Для Service 1
INGESTION_PORT=8000

# Для Service 2
SEARCH_PORT=8001

# Для PostgreSQL (если используете свой PostgreSQL)
PGVECTOR_ENABLED=false
```

### 3. Установка pgvector в локальной БД

Если у вас Docker-based PostgreSQL:

```bash
docker exec -it <postgres_container_id> psql -U fuzzy_search -d fuzzy_search_db -c "CREATE EXTENSION vector;"
```

### 4. Запуск сервисов

Запустите Service 1:

```bash
cd service1_ingestion
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Запустите Service 2:

```bash
cd service2_search
uvicorn main:app --host 0.0.0.0 --port 8001 --reload
```

### 5. Доступ к интерфейсам

- **Service 1 (Ингеcтирование):** http://localhost:8000
- **Service 2 (Поиск):** http://localhost:8001

## Веб-интерфейсы

### Service 1: Ингеcтирование данных

1. Откройте http://localhost:8000
2. Нажмите "Выберите файл"
3. Загрузите TXT файл
4. После загрузки данные будут обработаны и векторы сгенерированы

### Service 2: Поиск по текстам

1. Откройте http://localhost:8001
2. Введите поисковый запрос
3. Нажмите Enter или кнопку "Найти"
4. Результаты будут отсортированы по релевантности

## Helm deployment (Kubernetes)

### Установка через Helm

#### Service 1 (Ingestion):

```bash
helm install ingestion helm/service1-ingestion \
  --create-namespace \
  --namespace fuzzy-search \
  -f helm/service1-ingestion/values.yaml
```

#### Service 2 (Search):

```bash
helm install search helm/service2-search \
  --create-namespace \
  --namespace fuzzy-search \
  -f helm/service2-search/values.yaml
```

#### Установка PostgreSQL:

```bash
helm install postgres bitnami/postgresql \
  --create-namespace \
  --namespace fuzzy-search \
  --set auth.password=fuzzy_search_password \
  --set auth.postgresDatabase=fuzzy_search_db
```

Примените SQL-скрипт:

```bash
kubectl run -i --rm --namespace fuzzy-search pgvector-init --image=postgres:16-alpine --restart=Never -- \
  -e PGPASSWORD=fuzzy_search_password \
  -e PGUSER=fuzzy_search \
  -e PGDATABASE=fuzzy_search_db \
  -e PGHOST=postgres-fuzzy-search-postgresql-postgresql \
  -e PGPORT=5432 \
  -- /bin/sh -c "psql -d fuzzy_search_db -f -" < sql/schema.sql
```

#### Очистка:

```bash
helm uninstall ingestion -n fuzzy-search
helm uninstall search -n fuzzy-search
helm uninstall postgres -n fuzzy-search
```

## Настройка LM Studio

Убедитесь, что LM Studio запущен и доступен на localhost:1234. Вы можете проверить это, открыв http://localhost:1234.

## Настройка PostgreSQL

### Добавление pgvector к существующей БД

Если у вас уже есть PostgreSQL:

```bash
docker exec -it <postgres_container_id> psql -U <user> -d <database> -c "CREATE EXTENSION vector;"
```

### Создание таблиц

Примените SQL-скрипт:

```bash
docker exec -i <postgres_container_id> psql -U <user> -d <database> < sql/schema.sql
```

## Структура базы данных

### Таблица source_data

Хранит исходные данные (тексты без векторов):

```sql
CREATE TABLE source_data (
  id SERIAL PRIMARY KEY,
  text TEXT NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### Таблица vector_data

Хранит данные с векторными эмбеддингами:

```sql
CREATE TABLE vector_data (
  id SERIAL PRIMARY KEY,
  text TEXT NOT NULL,
  vector_embedding vector(384),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### Индекс для быстрого поиска

```sql
CREATE INDEX idx_vector_data_vector 
ON vector_data USING ivfflat (vector_embedding vector_cosine_ops) 
WITH (lists = 100);
```

## Возможности

### Service 1 (Ingestion)

- Загрузка TXT файлов через веб-интерфейс
- Обработка файлов с разделением на строки
- Фильтрация пустых строк
- Генерация векторов через LM Studio (модель bge-small-en-v1.5)
- Сохранение данных в PostgreSQL с векторами
- Параллельная обработка для ускорения

### Service 2 (Search)

- Веб-интерфейс для поиска
- Семантический поиск по векторам
- Отображение топ-25 результатов
- Цветовое кодирование релевантности:
  - Зелёный (>= 0.85): Высокая релевантность
  - Оранжевый (>= 0.6): Средняя релевантность
  - Красный (< 0.6): Низкая релевантность
- Метрики сходства (cosine similarity)
- Отображение расстояния между векторами
- Автоматическая очистка результатов через 30 сек

## Настройки

### В service1_ingestion:

- `max_text_length`: Максимальная длина текста (по умолчанию 1500)
- `max_unique_strings`: Максимум уникальных строк (по умолчанию 10000)
- `lm_studio.host`: Хост LM Studio (по умолчанию localhost)
- `lm_studio.port`: Порт LM Studio (по умолчанию 1234)

### В service2_search:

- `search.top_k`: Количество результатов (по умолчанию 25)
- `search.similarity_threshold`: Порог релевантности (по умолчанию 0.0)
- `search.distance_metric`: Тип расстояния (по умолчанию cosine)

## Развёртывание в Kubernetes

Детальная инструкция по развёртыванию в Kubernetes находится в директории `helm/`.

## Безопасность

- Пароли хранятся в Kubernetes Secrets
- Использование non-root пользователя в контейнерах
- Drop всех capabilities для повышенной безопасности
- Прозрачность для проверки здоровья (liveness/readiness probes)

## Мониторинг

Метрики доступны по пути `/metrics` на порту 9090.

## Лицензия

MIT License

## Автор

