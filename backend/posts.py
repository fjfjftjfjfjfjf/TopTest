import re
import secrets
import sqlite3

from contextlib import closing
from datetime import datetime, timezone
from email.parser import BytesParser
from email.policy import default
from pathlib import Path

from auth import current_user, reply
from database import connect


# Папка для хранения изображений

UPLOADS = Path(__file__).with_name("uploads")


# Ограничения согласно техническому заданию

LIMITS = {
    "title": 40,
    "description": 100,
    "content": 1000
}

MAX_PHOTO = 2 * 1024 * 1024

MISSING = "Невозможно создать пост, заполните поля"


# Получение и проверка данных публикации

def read_post(req):

    size = int(req.headers.get("Content-Length", 0))

    if size > MAX_PHOTO + 65536:
        raise ValueError("Максимальный размер 2Mb")

    if size <= 0 or req.headers.get_content_type() != "multipart/form-data":
        raise ValueError(MISSING)

    header = (
        "Content-Type: "
        + req.headers["Content-Type"]
        + "\r\n\r\n"
    )

    form = BytesParser(policy=default).parsebytes(
        header.encode("ascii") + req.rfile.read(size)
    )

    fields = {}
    image = None

    for part in form.iter_parts():

        key = part.get_param(
            "name",
            header="content-disposition"
        )

        raw = part.get_payload(decode=True) or b""

        # Получение текстовых полей

        if key in LIMITS:

            fields[key] = raw.decode("utf-8")

        # Проверка загруженного изображения

        elif key == "image" and (raw or part.get_filename()):

            if len(raw) > MAX_PHOTO:
                raise ValueError("Максимальный размер 2Mb")

            ext = Path(
                part.get_filename() or ""
            ).suffix.lower()

            png = (
                ext == ".png"
                and raw.startswith(b"\x89PNG\r\n\x1a\n")
            )

            jpg = (
                ext in (".jpg", ".jpeg")
                and raw.startswith(b"\xff\xd8\xff")
            )

            if not (png or jpg):
                raise ValueError("Только jpg, jpeg, png")

            image = (raw, ext)

    # Проверка обязательных полей и длины текста

    for key, limit in LIMITS.items():

        value = fields.get(key, "")

        if not value.strip():
            raise ValueError(MISSING)

        if len(value) > limit:
            raise ValueError(
                f"{limit} символов максимум"
            )

    return fields, image


# Сохранение публикации в базе данных

def save_post(author, fields, image):

    photo = None
    file = None

    created = datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )

    try:

        with closing(connect()) as db, db:

            # Сохранение изображения

            if image:

                raw, ext = image

                UPLOADS.mkdir(exist_ok=True)

                file = UPLOADS / (
                    secrets.token_hex(16) + ext
                )

                file.write_bytes(raw)

                url = "/uploads/" + file.name

                image_id = db.execute(
                    "INSERT INTO images(cdn_url) VALUES (?)",
                    (url,)
                ).lastrowid

                photo = {
                    "id": image_id,
                    "cdnUrl": url
                }

            # Создание поста

            post_id = db.execute("""
                INSERT INTO posts
                (
                    author_id,
                    title,
                    description,
                    content,
                    created_at,
                    main_image_id
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                author,
                fields["title"],
                fields["description"],
                fields["content"],
                created,
                photo["id"] if photo else None
            )).lastrowid

    except (OSError, sqlite3.Error):

        if file:
            file.unlink(missing_ok=True)

        raise

    return {
        "id": post_id,
        **fields,
        "authorId": author,
        "mainImage": photo,
        "createdAt": created
    }


# Обработка POST /api/createPost

def create_post(req):

    try:

        # Проверка токена авторизации

        author = current_user(req)

        if author is None:

            return reply(req, 403, {
                "error": "Необходимо авторизоваться",
                "code": 403,
                "message": "No API token provided or is not valid"
            })

        fields, image = read_post(req)

        post = save_post(
            author,
            fields,
            image
        )

    except ValueError as exc:

        return reply(req, 400, {
            "message": str(exc)
        })

    except (OSError, sqlite3.Error):

        return reply(req, 500, {
            "message": "Ошибка сохранения поста"
        })

    reply(req, 200, {
        "item": post
    })


# У аватаров нет расширения. Определяем тип файла по его содержимому.

def image_content_type(raw):
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


# Выдача аватаров и фотографий постов

def show_photo(req):
    path = req.path.partition("?")[0]
    match = re.fullmatch(r"/uploads/([0-9a-f]{32}(?:\.(?:png|jpe?g))?)", path)
    if not match:
        return req.send_error(404)

    file = UPLOADS / match.group(1)
    if file.is_symlink() or not file.is_file():
        return req.send_error(404)

    try:
        raw = file.read_bytes()
    except OSError:
        return req.send_error(404)

    mime = image_content_type(raw)
    req.send_response(200)
    req.send_header("Content-Type", mime)
    req.send_header("X-Content-Type-Options", "nosniff")
    if mime == "application/octet-stream":
        # Не показываем содержимое неизвестного формата как веб-страницу.
        req.send_header("Content-Disposition", "attachment")
    req.send_header("Content-Length", str(len(raw)))
    req.end_headers()
    req.wfile.write(raw)
