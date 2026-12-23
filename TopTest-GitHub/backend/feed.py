import re
import sqlite3

from contextlib import closing

from auth import current_user, reply
from database import connect


# Получение публикаций и связанных изображений

SELECT_POSTS = """
    SELECT
        p.id,
        p.title,
        p.description,
        p.content,
        p.author_id,
        p.created_at,
        i.id AS image_id,
        i.cdn_url
    FROM posts AS p
    LEFT JOIN images AS i
        ON i.id = p.main_image_id
"""


# Формирование ответа согласно спецификации API

def format_post(row):

    photo = None

    if row["image_id"] is not None:

        photo = {
            "id": row["image_id"],
            "cdnUrl": row["cdn_url"]
        }

    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "content": row["content"],
        "authorId": row["author_id"],
        "mainImage": photo,
        "createdAt": row["created_at"]
    }


# Получение ленты или отдельной публикации

def get_posts(req, post_id=None):

    try:

        # Проверка авторизации пользователя

        if current_user(req) is None:

            return reply(req, 403, {
                "error": "Необходимо авторизоваться",
                "code": 403,
                "message": "No API token provided or is not valid"
            })

        with closing(connect()) as db:

            db.row_factory = sqlite3.Row

            # GET /api/posts

            if post_id is None:

                rows = db.execute(
                    SELECT_POSTS
                    + " ORDER BY p.created_at DESC, p.id DESC"
                )

                return reply(
                    req,
                    200,
                    [format_post(row) for row in rows]
                )

            # GET /api/posts/{post_id}

            row = None

            if re.fullmatch(r"[0-9]{1,19}", post_id):

                row = db.execute(
                    SELECT_POSTS + " WHERE p.id = ?",
                    (post_id,)
                ).fetchone()

            # Публикация не найдена

            if row is None:

                return reply(req, 404, {
                    "error": "critical",
                    "code": 404,
                    "message": "Такого поста не существует"
                })

            # Успешное получение публикации

            return reply(
                req,
                200,
                format_post(row)
            )

    except sqlite3.Error:

        return reply(req, 500, {
            "message": "Ошибка чтения базы данных"
        })