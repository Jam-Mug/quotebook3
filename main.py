from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from db import BASE, connect, init_db
from auth import router

@asynccontextmanager
async def lifespan(app):
    init_db()
    yield

app = FastAPI(title="Цитатник", version="3.0", lifespan=lifespan)
app.include_router(router)

@app.get("/api/categories", tags=["Цитаты"])
def categories():
    with connect() as c:
        return [dict(row) for row in c.execute("SELECT code,name FROM categories ORDER BY rowid")]

@app.get("/api/quotes/random", tags=["Цитаты"])
def random_quote(category: str, exclude: int | None = None):
    with connect() as c:
        if not c.execute("SELECT 1 FROM categories WHERE code=?", (category,)).fetchone():
            raise HTTPException(404, "Категория не найдена")
        sql = """SELECT q.id,q.text,COALESCE(q.author,u.name || ' ' || u.surname) AS author
                 FROM quotes q LEFT JOIN users u ON q.user_id=u.id WHERE q.category=?"""
        row = c.execute(sql + " AND q.id != ? ORDER BY RANDOM() LIMIT 1", (category,exclude if exclude is not None else -1)).fetchone()
        if row is None:
            row = c.execute(sql + " ORDER BY RANDOM() LIMIT 1", (category,)).fetchone()
        return dict(row) if row else None

@app.get("/", include_in_schema=False)
def home():
    return FileResponse(BASE / "frontend" / "quotebook.html")

app.mount("/", StaticFiles(directory=BASE / "frontend"), name="frontend")
