import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).with_name("toptest.db")


def connect():
    db = sqlite3.connect(DB_PATH)
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db():
    db = connect()

    try:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS images (
                id INTEGER PRIMARY KEY,
                cdn_url TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                phone TEXT NOT NULL UNIQUE,
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL,
                birth_day TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                role TEXT NOT NULL DEFAULT 'R_USER',
                avatar_id INTEGER REFERENCES images(id)
            );

            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                token_hash TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY,
                author_id INTEGER NOT NULL REFERENCES users(id),
                title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 40),
                description TEXT NOT NULL CHECK(length(description) BETWEEN 1 AND 100),
                content TEXT NOT NULL CHECK(length(content) BETWEEN 1 AND 1000),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                main_image_id INTEGER REFERENCES images(id)
            );
        """)

        rows = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )

        print("Таблицы:", ", ".join(row[0] for row in rows))

    finally:
        db.close()


if __name__ == "__main__":
    init_db()