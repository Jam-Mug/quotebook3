"""Автоматическая проверка API с отдельной временной БД: python test_api.py."""
import io
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from fastapi.testclient import TestClient
import db
from auth import sessions
from main import app

class ProjectTest(unittest.TestCase):
    def test_full_flow(self):
        old_db = db.DB
        try:
            with tempfile.TemporaryDirectory() as directory:
                db.DB = Path(directory) / "test.db"
                sessions.clear()
                with TestClient(app) as c:
                    self.assertEqual(c.get("/").status_code, 200)
                    self.assertEqual(c.get("/docs").status_code, 200)
                    self.assertEqual(len(c.get("/api/categories").json()), 6)
                    for cat in db.CATEGORIES:
                        r = c.get("/api/quotes/random", params={"category":cat})
                        self.assertEqual(r.status_code, 200)
                        if cat != "users":
                            q = r.json()
                            self.assertTrue(q["text"])
                            self.assertNotEqual(c.get("/api/quotes/random",params={"category":cat,"exclude":q["id"]}).json()["id"], q["id"])
                    self.assertIsNone(c.get("/api/quotes/random?category=users").json())
                    self.assertEqual(c.get("/api/quotes/random?category=bad").status_code,404)
                    data = {"email":"test@example.com","name":"Анна","surname":"Иванова","password":"Test12345!"}
                    self.assertEqual(c.post("/api/auth/register",json={**data,"email":"bad"}).status_code,422)
                    r = c.post("/api/auth/register",json=data); self.assertEqual(r.status_code,201)
                    h = {"Authorization":"Bearer "+r.json()["access_token"]}
                    self.assertEqual(c.post("/api/auth/register",json=data).status_code,409)
                    self.assertEqual(c.get("/api/auth/me",headers=h).json()["name"],"Анна")
                    self.assertEqual(c.get("/api/auth/me").status_code,401)
                    self.assertEqual(c.post("/api/auth/login",json={**data,"password":"bad"}).status_code,401)
                    r = c.post("/api/auth/login",json=data); self.assertEqual(r.status_code,200)
                    h2 = {"Authorization":"Bearer "+r.json()["access_token"]}
                    bio = io.BytesIO(); Image.new("RGB",(40,40),"blue").save(bio,"PNG")
                    self.assertEqual(c.post("/api/auth/photo",headers=h,files={"file":("x.txt",b"bad")}).status_code,422)
                    self.assertEqual(c.post("/api/auth/photo",headers=h,files={"file":("x.png",bio.getvalue())}).status_code,200)
                    self.assertEqual(c.get("/api/auth/photo",headers=h).headers["content-type"],"image/jpeg")
                    self.assertEqual(c.post("/api/auth/quotes",json={"text":"Новая мысль"}).status_code,401)
                    self.assertEqual(c.post("/api/auth/quotes",headers=h,json={"text":" "}).status_code,422)
                    q=c.post("/api/auth/quotes",headers=h,json={"text":"Новая мысль"}); self.assertEqual(q.status_code,201)
                    qid=q.json()["id"]
                    self.assertEqual(c.get("/api/auth/quotes",headers=h).json()[0]["id"],qid)
                    self.assertEqual(c.get("/api/quotes/random?category=users").json()["author"],"Анна Иванова")
                    other=c.post("/api/auth/register",json={**data,"email":"other@example.com"}).json()
                    ho={"Authorization":"Bearer "+other["access_token"]}
                    self.assertEqual(c.get("/api/auth/quotes",headers=ho).json(),[])
                    self.assertEqual(c.delete(f"/api/auth/quotes/{qid}",headers=ho).status_code,404)
                    self.assertEqual(c.delete(f"/api/auth/quotes/{qid}",headers=h).status_code,200)
                    c.post("/api/auth/quotes",headers=h,json={"text":"Вторая цитата"})
                    db.init_db()
                    with db.connect() as conn:
                        self.assertEqual(conn.execute("SELECT COUNT(*) FROM quotes WHERE category!='users'").fetchone()[0],99)
                        self.assertEqual(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],2)
                    self.assertEqual(c.post("/api/auth/logout",headers=h2).status_code,200)
                    self.assertEqual(c.get("/api/auth/me",headers=h2).status_code,401)
                    self.assertEqual(c.delete("/api/auth/me",headers=h).status_code,200)
                    self.assertIsNone(c.get("/api/quotes/random?category=users").json())
                    self.assertEqual(c.get("/api/auth/me",headers=h).status_code,401)
                    self.assertEqual(c.get("/api/auth/me",headers=ho).status_code,200)
                    self.assertEqual(c.post("/api/auth/register",json=data).status_code,201)
        finally:
            db.DB = old_db
            sessions.clear()

if __name__=="__main__":
    unittest.main()
