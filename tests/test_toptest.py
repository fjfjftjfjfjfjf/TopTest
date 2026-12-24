import base64
import io
import json
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from datetime import date
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import auth
import database
import feed
import posts
import registration


# Все данные синтетические. Пользователи создаются только во временной БД.
USER = {
    "firstName": "Иван",
    "lastName": "Иванов",
    "username": "TopTest42",
    "phone": "+70000000042",
    "birthDay": "1998-04-15",
    "password": "UnitTest1!",
}
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
POST = {"title": "Пост", "description": "Описание", "content": "Текст"}


class ValidationTests(unittest.TestCase):
    def errors(self, **fields):
        return registration.validate({**USER, **fields}, b"")

    def test_required_fields(self):
        for field in USER:
            with self.subTest(field=field):
                self.assertEqual(self.errors(**{field: ""}), [{
                    "path": field, "code": "1",
                    "message": "Это значение не должно быть пустым",
                }])

    def test_empty_form(self):
        errors = self.errors(**dict.fromkeys(USER, ""))
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["code"], "3")

    def test_names_and_login_length(self):
        for field in ("firstName", "lastName", "username"):
            for size in (2, 3, 20, 21):
                with self.subTest(field=field, size=size):
                    errors = self.errors(**{field: "A" * size})
                    if size in (3, 20):
                        self.assertEqual(errors, [])
                    else:
                        self.assertEqual([e["path"] for e in errors], [field])
                        self.assertEqual(errors[0]["message"],
                                         "Значение не должно быть менее 3 и более 20 символов")

    def test_username_compatible_with_login(self):
        self.assertEqual(self.errors(username="User123"), [])
        for name in ("test_bad", "Иван42", "user 1", "abc!"):
            with self.subTest(name=name):
                self.assertEqual([e["path"] for e in self.errors(username=name)], ["username"])

    def test_phone(self):
        self.assertEqual(self.errors(phone="+70000000001"), [])
        for phone in ("70000000001", "+7000000000", "+700000000001", "+7000000000a"):
            with self.subTest(phone=phone):
                self.assertEqual(self.errors(phone=phone)[0]["message"],
                                 "Укажите верный номер телефона")

    def test_password(self):
        for value in ("Abcde1!x", "Abcdefghij1!"):
            with self.subTest(length=len(value)):
                self.assertEqual(self.errors(password=value), [])
        for value in ("Abcd1!x", "Abcdefghijk1!", "abcdef1!", "ABCDEF1!", "Abcdefg!", "Abcdefg1", "Abcdef1Я"):
            with self.subTest(case=value):
                self.assertEqual([e["path"] for e in self.errors(password=value)], ["password"])

    def test_age_on_birthday_and_day_before(self):
        with patch.object(registration, "date", wraps=date) as clock:
            clock.today.return_value = date(2026, 12, 24)
            cases = {
                "2009-12-24": False, "2008-12-25": False, "2008-12-24": True,
                "1926-12-24": True, "1925-12-25": True, "1925-12-24": False,
            }
            for birthday, allowed in cases.items():
                with self.subTest(birthday=birthday):
                    self.assertEqual(self.errors(birthDay=birthday) == [], allowed)

    def test_birth_date_format(self):
        for value in ("19980415", "15.04.1998", "2001-02-29", "1998-4-15"):
            with self.subTest(value=value):
                self.assertEqual(self.errors(birthDay=value)[0]["message"],
                                 "Укажите верную дату рождения")


def request(body=b"", mime="application/json", token=None, path="/"):
    """Минимальная копия HTTP-запроса без подключения к сети."""
    req = Mock()
    req.path = path
    req.rfile = io.BytesIO(body)
    req.wfile = io.BytesIO()
    req.headers = Message()
    req.headers["Content-Type"] = mime
    req.headers["Content-Length"] = str(len(body))
    if token is not None:
        req.headers["X-Auth-Token"] = token
    return req


def form(fields, image=None, token=None):
    parts = []
    for key, value in fields.items():
        parts.append((
            f'--testForm\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'
            f'{value}\r\n'
        ).encode())
    if image is not None:
        parts.append(
            b'--testForm\r\nContent-Disposition: form-data; name="image"; filename="test.png"\r\n'
            b'Content-Type: image/png\r\n\r\n' + image + b'\r\n'
        )
    parts.append(b"--testForm--\r\n")
    return request(b"".join(parts), "multipart/form-data; boundary=testForm", token)


class BackendTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(database, "DB_PATH", folder / "test.db"))
        self.enterContext(patch.object(registration, "__file__", str(folder / "registration.py")))
        self.enterContext(patch.object(posts, "UPLOADS", folder / "uploads"))
        with redirect_stdout(io.StringIO()):
            database.init_db()

    def response(self, handler, req, expected, *args):
        handler(req, *args)
        req.send_response.assert_called_once_with(expected)
        return json.loads(req.wfile.getvalue())

    def row(self, sql, *args):
        with closing(database.connect()) as db:
            return db.execute(sql, args).fetchone()

    def register(self, image=None):
        data = self.response(registration.register, form(USER, image), 200)
        return data["item"]

    def login(self, expected=200, **changes):
        values = {"username": USER["username"], "password": USER["password"], **changes}
        return self.response(auth.login, request(json.dumps(values).encode()), expected)

    def session(self):
        self.register()
        return self.login()["token"]

    def check_photo(self, path):
        req = request(path=path)
        posts.show_photo(req)
        req.send_response.assert_called_once_with(200)
        req.send_header.assert_any_call("Content-Type", "image/png")
        self.assertEqual(req.wfile.getvalue(), PNG)

    def test_registration_without_avatar_and_login(self):
        item = self.register()
        self.assertEqual(item, {"id": 1, "username": USER["username"], "status": "active"})
        row = self.row("SELECT first_name, last_name, avatar_id, password_hash FROM users")
        self.assertEqual(row[:3], ("Иван", "Иванов", None))
        self.assertNotEqual(row[3], USER["password"])
        self.assertTrue(auth.password_ok(USER["password"], row[3]))
        login = self.login()
        self.assertEqual(login["id"], item["id"])
        self.assertEqual(login["roles"], ["R_USER"])
        self.assertTrue(login["token"])
        self.assertEqual(self.row("SELECT token_hash FROM sessions")[0],
                         auth.token_hash(login["token"]))

    def test_registration_with_avatar(self):
        item = self.register(PNG)
        url = self.row("SELECT i.cdn_url FROM images AS i JOIN users AS u "
                       "ON u.avatar_id = i.id WHERE u.id = ?", item["id"])[0]
        self.check_photo(url)

    def test_invalid_username_400_no_account(self):
        result = self.response(registration.register, form({**USER, "username": "test_bad"}), 400)
        self.assertEqual(result["code"], 400)
        self.assertEqual([e["path"] for e in result["message"]], ["username"])
        self.assertEqual(self.row("SELECT COUNT(*) FROM users")[0], 0)

    def test_duplicate_username_400(self):
        self.register()
        fields = {**USER, "phone": "+70000000043"}
        result = self.response(registration.register, form(fields), 400)
        self.assertEqual(result["message"], [{
            "path": "username", "code": "2",
            "message": 'Предоставленное имя пользователя "TopTest42" не является уникальным',
        }])

    def test_duplicate_phone_400(self):
        self.register()
        fields = {**USER, "username": "Another42"}
        result = self.response(registration.register, form(fields), 400)
        self.assertEqual([e["path"] for e in result["message"]], ["phone"])
        self.assertEqual(result["message"][0]["message"],
                         'Предоставленный телефон "+70000000042" не является уникальным')

    def test_missing_login_keys_400(self):
        for missing, supplied in (("username", "password"), ("password", "username")):
            with self.subTest(missing=missing):
                data = json.dumps({supplied: USER[supplied]}).encode()
                result = self.response(auth.login, request(data), 400)
                self.assertEqual(result["message"], f'The key "{missing}" must be provided.')

    def test_wrong_credentials_401(self):
        self.register()
        for values in ({"password": "Wrong456!"}, {"username": "Unknown"}, {"username": "abc_"}):
            result = self.login(expected=401, **values)
            self.assertEqual(result["error"], "Invalid credentials.")
        self.assertEqual(self.row("SELECT COUNT(*) FROM sessions")[0], 0)

    def test_no_session_403(self):
        for token in (None, "invalid"):
            for handler, args in ((posts.create_post, ()), (feed.get_posts, ()), (feed.get_posts, ("1",))):
                with self.subTest(handler=handler.__name__, args=args, token=token):
                    result = self.response(handler, request(token=token), 403, *args)
                    self.assertEqual(result["code"], 403)

    def test_missing_post_404(self):
        result = self.response(feed.get_posts, request(token=self.session()), 404, "999")
        self.assertEqual(result["message"], "Такого поста не существует")

    def test_post_limits_400(self):
        token = self.session()
        for field, limit in (("title", 40), ("description", 100), ("content", 1000)):
            for bad in ("", "T" * (limit + 1)):
                with self.subTest(field=field, size=len(bad)):
                    req = form({**POST, field: bad}, token=token)
                    result = self.response(posts.create_post, req, 400)
                    message = f"{limit} символов максимум" if bad else "Невозможно создать пост, заполните поля"
                    self.assertEqual(result["message"], message)
        self.assertEqual(self.row("SELECT COUNT(*) FROM posts")[0], 0)

    def test_invalid_post_photo_400(self):
        req = form(POST, b"not a PNG", self.session())
        result = self.response(posts.create_post, req, 400)
        self.assertEqual(result["message"], "Только jpg, jpeg, png")

    def test_create_feed_and_post(self):
        token = self.session()
        self.assertEqual(self.response(feed.get_posts, request(token=token), 200), [])
        first = self.response(posts.create_post, form(POST, token=token), 200)["item"]
        self.assertIsNone(first["mainImage"])
        fields = {"title": "A" * 40, "description": "B" * 100, "content": "C" * 1000}
        second = self.response(posts.create_post, form(fields, PNG, token), 200)["item"]
        self.assertEqual(second["authorId"], first["authorId"])
        self.check_photo(second["mainImage"]["cdnUrl"])
        items = self.response(feed.get_posts, request(token=token), 200)
        self.assertEqual(items, [second, first])
        post = self.response(feed.get_posts, request(token=token), 200, str(second["id"]))
        self.assertEqual(post, second)

    def test_unknown_image_404(self):
        for path in ("/uploads/test.txt", "/uploads/" + "a" * 32):
            with self.subTest(path=path):
                req = request(path=path)
                posts.show_photo(req)
                req.send_error.assert_called_once_with(404)


if __name__ == "__main__":
    unittest.main()
