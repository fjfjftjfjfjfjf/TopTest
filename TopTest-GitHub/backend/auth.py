import hashlib
import json
import re
import secrets
import sqlite3

from contextlib import closing
from database import connect


# Отправка ответа в формате JSON

def reply(req, status, data):
    body = json.dumps(
        data,
        ensure_ascii=False
    ).encode("utf-8")

    req.send_response(status)
    req.send_header(
        "Content-Type",
        "application/json; charset=utf-8"
    )
    req.send_header("Cache-Control", "no-store")
    req.send_header("Content-Length", str(len(body)))
    req.end_headers()
    req.wfile.write(body)


# Хеширование токена

def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


# Проверка токена авторизации

def current_user(req):

    token = req.headers.get("X-Auth-Token")

    if not token:
        return None

    with closing(connect()) as db:

        row = db.execute("""
            SELECT users.id
            FROM sessions
            JOIN users ON users.id = sessions.user_id
            WHERE sessions.token_hash = ?
            AND users.status = 'active'
        """, (token_hash(token),)).fetchone()

    return row[0] if row else None


# Проверка пароля

def password_ok(password, stored):

    method, rounds, salt, expected = stored.split("$")

    if method != "pbkdf2_sha256":
        return False

    actual = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        bytes.fromhex(salt),
        int(rounds)
    )

    return secrets.compare_digest(
        actual.hex(),
        expected
    )


# Авторизация пользователя

def login(req):

    try:

        size = int(req.headers.get("Content-Length", 0))

        if not 0 <= size <= 16384:
            raise ValueError

        data = json.loads(
            req.rfile.read(size) or b"{}"
        )

        if not isinstance(data, dict):
            raise ValueError

    except (ValueError, RecursionError):

        return reply(req, 400, {
            "error": "critical",
            "code": 400,
            "message": "Invalid JSON."
        })

    # Проверка обязательных полей

    for key in ("username", "password"):

        if not isinstance(data.get(key), str) or not data[key].strip():

            return reply(req, 400, {
                "error": "critical",
                "code": 400,
                "message": f'The key "{key}" must be provided.'
            })

    # Ответ при неверных учётных данных

    denied = {
        "error": "Invalid credentials.",
        "code": 401,
        "message": ""
    }

    # Проверка формата логина

    if not re.fullmatch(
        r"[a-zA-Z0-9]{3,20}",
        data["username"]
    ):
        return reply(req, 401, denied)

    try:

        with closing(connect()) as db, db:

            # Поиск пользователя в базе данных

            user = db.execute("""
                SELECT id, username, password_hash, role
                FROM users
                WHERE username = ?
                AND status = 'active'
            """, (data["username"],)).fetchone()

            # Проверка логина и пароля

            if not user or not password_ok(
                data["password"], user[2]
            ):
                return reply(req, 401, denied)

            # Создание токена

            token = secrets.token_urlsafe(32)

            # Сохранение сеанса авторизации

            db.execute("""
                INSERT INTO sessions (
                    user_id,
                    token_hash
                )
                VALUES (?, ?)
            """, (user[0], token_hash(token)))

    except (sqlite3.Error, ValueError):

        return reply(req, 500, {
            "error": "critical",
            "code": 500,
            "message": "Server error."
        })

    # Успешная авторизация

    reply(req, 200, {
        "id": user[0],
        "username": user[1],
        "token": token,
        "roles": [user[3]]
    })