import hashlib
import json
import re
import secrets
import sqlite3

from contextlib import closing
from datetime import date
from email.parser import BytesParser
from email.policy import default
from pathlib import Path

from database import connect


FIELDS = (
    "firstName",
    "lastName",
    "username",
    "phone",
    "birthDay",
    "password"
)

EMPTY = "Это значение не должно быть пустым"


def read_form(req):
    size = int(req.headers.get("Content-Length", 0))

    if not 0 <= size <= 10 * 1024 * 1024:
        raise ValueError

    if req.headers.get_content_type() != "multipart/form-data":
        raise ValueError

    header = "Content-Type: " + req.headers["Content-Type"] + "\r\n\r\n"

    form = BytesParser(policy=default).parsebytes(
        header.encode("ascii") + req.rfile.read(size)
    )

    if not form.get_boundary() or not form.is_multipart():
        raise ValueError

    data = dict.fromkeys(FIELDS, "")
    image = b""

    for part in form.iter_parts():
        key = part.get_param(
            "name", header="content-disposition"
        )

        raw = part.get_payload(decode=True) or b""

        if key == "image" and part.get_filename():
            if raw and part.get_content_maintype() != "image":
                raise ValueError

            image = raw

        elif key in data:
            data[key] = raw.decode("utf-8")

    return data, image


def issue(path, message, code=""):
    return {
        "path": path,
        "message": message,
        "code": code
    }


def validate(d, image):

    if not image and not any(v.strip() for v in d.values()):
        return [issue("username", EMPTY, "3")]

    errors = [
        issue(k, EMPTY, "1")
        for k in FIELDS
        if not d[k].strip()
    ]

    # Проверка имени, фамилии и логина

    for k in ("firstName", "lastName", "username"):

        if d[k].strip() and not 3 <= len(d[k]) <= 20:
            errors.append(issue(
                k,
                "Значение не должно быть менее 3 и более 20 символов"
            ))

    # С таким же логином пользователь должен суметь войти через /api/login.
    username = d["username"]
    if username.strip() and 3 <= len(username) <= 20:
        if not re.fullmatch(r"[a-zA-Z0-9]+", username):
            errors.append(issue(
                "username",
                "Неправильный логин. Может состоять только из латинских букв и цифр, без спецсимволов"
            ))

    # Проверка телефона

    if d["phone"].strip() and not re.fullmatch(
        r"\+[0-9]{11}", d["phone"]
    ):
        errors.append(issue(
            "phone",
            "Укажите верный номер телефона"
        ))

    # Проверка даты рождения

    if d["birthDay"].strip():

        try:
            born = date.fromisoformat(d["birthDay"])
            now = date.today()

            age = now.year - born.year - (
                (now.month, now.day) < (born.month, born.day)
            )

            if born.isoformat() != d["birthDay"] or not 18 <= age <= 100:
                raise ValueError

        except ValueError:
            errors.append(issue(
                "birthDay",
                "Укажите верную дату рождения"
            ))

    # Проверка пароля

    pattern = r"(?=.*[a-z])(?=.*[A-Z])(?=.*[0-9])(?=.*[\x21-\x2F\x3A-\x40\x5B-\x60\x7B-\x7E]).{8,12}"

    if d["password"].strip() and not re.fullmatch(
        pattern, d["password"]
    ):
        errors.append(issue(
            "password",
            "Пароль от 8 до 12 символов, обязательно буква латиницы, цифра, спецсимвол, буквы в разном регистре"
        ))

    return errors


def create_user(d, image):

    errors = validate(d, image)

    if errors:
        return errors

    login = d["username"]
    phone = d["phone"]

    # Хеширование пароля

    salt = secrets.token_bytes(16)

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        d["password"].encode(),
        salt,
        600000
    )

    password_hash = (
        "pbkdf2_sha256$600000$"
        + salt.hex()
        + "$"
        + digest.hex()
    )

    with closing(connect()) as db, db:

        db.execute("BEGIN IMMEDIATE")

        # Проверка уникальности логина

        if db.execute(
            "SELECT 1 FROM users WHERE username=?",
            (login,)
        ).fetchone():

            errors.append(issue(
                "username",
                f'Предоставленное имя пользователя "{login}" не является уникальным',
                "2"
            ))

        # Проверка уникальности телефона

        if db.execute(
            "SELECT 1 FROM users WHERE phone=?",
            (phone,)
        ).fetchone():

            errors.append(issue(
                "phone",
                f'Предоставленный телефон "{phone}" не является уникальным'
            ))

        if errors:
            return errors

        # Сохранение аватара

        avatar_id = None

        if image:

            folder = Path(__file__).with_name("uploads")
            folder.mkdir(exist_ok=True)

            file = folder / secrets.token_hex(16)
            file.write_bytes(image)

            avatar_id = db.execute(
                "INSERT INTO images(cdn_url) VALUES (?)",
                (f"/uploads/{file.name}",)
            ).lastrowid

        # Создание пользователя

        user_id = db.execute("""
            INSERT INTO users
            (
                first_name,
                last_name,
                username,
                phone,
                birth_day,
                password_hash,
                avatar_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            d["firstName"],
            d["lastName"],
            login,
            phone,
            d["birthDay"],
            password_hash,
            avatar_id
        )).lastrowid

    return {
        "item": {
            "id": user_id,
            "username": login,
            "status": "active"
        }
    }


def register(req):

    try:
        result = create_user(*read_form(req))

    except ValueError:
        result = [
            issue(
                "form",
                "Проверьте формат multipart/form-data и файл"
            )
        ]

    except (OSError, sqlite3.Error):
        req.send_error(500)
        return

    status = 200

    if isinstance(result, list):

        status = 400

        result = {
            "error": "validation unsuccessful",
            "code": 400,
            "message": result
        }

    body = json.dumps(
        result,
        ensure_ascii=False
    ).encode("utf-8")

    req.send_response(status)
    req.send_header(
        "Content-Type",
        "application/json; charset=utf-8"
    )
    req.send_header("Content-Length", str(len(body)))
    req.end_headers()
    req.wfile.write(body)
