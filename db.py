"""Создание SQLite и первоначальное заполнение каталога."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

BASE = Path(__file__).resolve().parent
DB = BASE / "quotebook.db"
CATEGORIES = {"writers":"Писатели", "artists":"Художники",
              "politicians":"Политики", "scientists":"Учёные",
              "composers":"Композиторы", "users":"Нынешние мыслители"}

@contextmanager
def connect():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def init_db():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS categories (
            code TEXT PRIMARY KEY, name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL, surname TEXT NOT NULL,
            salt TEXT NOT NULL, password_hash TEXT NOT NULL, photo BLOB
        );
        CREATE TABLE IF NOT EXISTS quotes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL REFERENCES categories(code),
            text TEXT NOT NULL, author TEXT,
            user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
            CHECK ((category = 'users' AND user_id IS NOT NULL) OR
                   (category != 'users' AND user_id IS NULL))
        );
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY);
        """)
        c.executemany("INSERT OR IGNORE INTO categories VALUES (?, ?)", CATEGORIES.items())
        if not c.execute("SELECT 1 FROM settings WHERE key='seeded'").fetchone():
            data = json.loads((BASE / "quotes.json").read_text(encoding="utf-8"))
            for category, quotes in data.items():
                if category == "users":
                    continue
                c.executemany("INSERT INTO quotes(category,text,author) VALUES (?,?,?)",
                              [(category, q["text"], q["author"]) for q in quotes])
            c.execute("INSERT INTO settings VALUES ('seeded')")
