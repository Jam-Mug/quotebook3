"""Регистрация, авторизация, профиль и личные цитаты."""
import hashlib
import hmac
import io
import re
import secrets
import time
import sqlite3
from threading import Lock
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, File, UploadFile
from fastapi.responses import Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, field_validator
from PIL import Image, ImageOps
from db import connect

router = APIRouter(prefix="/api/auth", tags=["Пользователи"])
bearer = HTTPBearer(auto_error=False)
sessions = {}
lock = Lock()

class Login(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def check_email(cls, value):
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+", value) or '..' in value or value.split('@')[0].startswith('.') or value.split('@')[0].endswith('.'):
            raise ValueError("Некорректный email")
        return value

class Registration(Login):
    name: str = Field(min_length=1, max_length=80)
    surname: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("name", "surname")
    @classmethod
    def check_name(cls, value):
        if not value.strip():
            raise ValueError("Поле не может быть пустым")
        return value.strip()

class QuoteInput(BaseModel):
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def check_text(cls, value):
        if not value.strip():
            raise ValueError("Введите цитату")
        return value.strip()

def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600000).hex()

def public(user):
    return {**{k: user[k] for k in ("id", "email", "name", "surname")},
            "has_photo": user["photo"] is not None}

def make_token(user):
    token = secrets.token_urlsafe(32)
    with lock:
        now = time.time()
        for old in list(sessions):
            if sessions[old][1] <= now:
                del sessions[old]
        sessions[token] = (user["id"], now + 86400)
    return {"access_token": token, "token_type":"bearer", "user":public(user)}

def current_id(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    with lock:
        session = sessions.get(credentials.credentials) if credentials else None
    if not session or session[1] <= time.time():
        raise HTTPException(401, "Необходимо войти в аккаунт")
    return session[0]

def get_user(c, uid):
    user = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not user:
        raise HTTPException(401, "Необходимо войти в аккаунт")
    return user

@router.post("/register", status_code=201)
def register(data: Registration):
    salt = secrets.token_hex(16)
    uid = str(uuid4())
    try:
        with connect() as c:
            c.execute("INSERT INTO users(id,email,name,surname,salt,password_hash) VALUES (?,?,?,?,?,?)",
                      (uid,data.email,data.name,data.surname,salt,password_hash(data.password,salt)))
            user = get_user(c, uid)
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Email уже зарегистрирован")
    return make_token(user)

@router.post("/login")
def login(data: Login):
    with connect() as c:
        user = c.execute("SELECT * FROM users WHERE email=?", (data.email,)).fetchone()
    if not user or not hmac.compare_digest(user["password_hash"], password_hash(data.password,user["salt"])):
        raise HTTPException(401, "Неверный email или пароль")
    return make_token(user)

@router.get("/me")
def me(uid: str = Depends(current_id)):
    with connect() as c:
        return public(get_user(c, uid))

@router.post("/logout")
def logout(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    with lock:
        if credentials:
            sessions.pop(credentials.credentials, None)
    return {"message":"Выход выполнен"}

@router.delete("/me")
def delete_account(uid: str = Depends(current_id)):
    with connect() as c:
        get_user(c, uid)
        c.execute("DELETE FROM users WHERE id=?", (uid,))
    with lock:
        for token in list(sessions):
            if sessions[token][0] == uid:
                del sessions[token]
    return {"message":"Аккаунт удалён"}

@router.get("/quotes")
def my_quotes(uid: str = Depends(current_id)):
    with connect() as c:
        get_user(c, uid)
        return [dict(q) for q in c.execute("SELECT id,text FROM quotes WHERE user_id=? ORDER BY id DESC", (uid,))]

@router.post("/quotes", status_code=201)
def add_quote(data: QuoteInput, uid: str = Depends(current_id)):
    with connect() as c:
        get_user(c, uid)
        cursor = c.execute("INSERT INTO quotes(category,text,user_id) VALUES ('users',?,?)", (data.text,uid))
        return {"id":cursor.lastrowid, "text":data.text}

@router.delete("/quotes/{quote_id}")
def delete_quote(quote_id: int, uid: str = Depends(current_id)):
    with connect() as c:
        get_user(c, uid)
        cursor = c.execute("DELETE FROM quotes WHERE id=? AND user_id=?", (quote_id,uid))
        if not cursor.rowcount:
            raise HTTPException(404,"Цитата не найдена")
    return {"message":"Цитата удалена"}

@router.post("/photo")
def upload_photo(file: UploadFile = File(...), uid: str = Depends(current_id)):
    raw = file.file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, "Фото должно быть не больше 5 МБ")
    try:
        with Image.open(io.BytesIO(raw)) as img:
            if img.format not in ("JPEG","PNG","WEBP") or img.width * img.height > 20000000:
                raise ValueError("format or dimensions")
            img = ImageOps.exif_transpose(img)
            img.thumbnail((512,512))
            output = io.BytesIO()
            img.convert("RGB").save(output,format="JPEG",quality=85)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422,"Выберите корректное JPG, PNG или WebP (до 20 мегапикселей)")
    with connect() as c:
        get_user(c,uid)
        c.execute("UPDATE users SET photo=? WHERE id=?", (output.getvalue(),uid))
        return public(get_user(c,uid))

@router.get("/photo")
def photo(uid: str = Depends(current_id)):
    with connect() as c:
        image = get_user(c,uid)["photo"]
    if image is None:
        raise HTTPException(404,"Фото не найдено")
    return Response(image,media_type="image/jpeg",headers={"Cache-Control":"no-store"})
