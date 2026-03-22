#!/usr/bin/env python3
"""
Скрипт для копирования файлов из service*_ в корень /app
Этот скрипт выполняется во время сборки Docker контейнера
"""

import shutil
import os

# Пути в Docker-образе
APP_DIR = "/app"

def prepare_ingestion():
    """Подготовка файлов для ingestion-service"""
    src = APP_DIR  # Файлы уже скопированы в корень
    
    # main.py уже в /app, просто очищаем лишние папки
    import glob
    for f in glob.glob(f"{APP_DIR}/service1_ingestion*"):
        shutil.rmtree(f)
    
    # Копируем uploads (если есть)
    uploads_src = APP_DIR + "/service1_ingestion/uploads"
    uploads_dest = APP_DIR + "/uploads"
    if os.path.exists(uploads_src):
        shutil.copytree(uploads_src, uploads_dest, dirs_exist_ok=True)
    
    print("✓ Интеграция файлов для ingestion-service завершена")

def prepare_search():
    """Подготовка файлов для search-service"""
    src = APP_DIR  # Файлы уже скопированы в корень
    
    # main.py уже в /app, просто очищаем лишние папки
    import glob
    for f in glob.glob(f"{APP_DIR}/service2_search*"):
        shutil.rmtree(f)
    
    print("✓ Интеграция файлов для search-service завершена")

if __name__ == "__main__":
    # Определяем, какой сервис мы собираем
    if "INGESTION" in os.environ:
        prepare_ingestion()
    elif "SEARCH" in os.environ:
        prepare_search()