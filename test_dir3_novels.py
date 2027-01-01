"""Regression contract for the independently paged novel release."""
import json
from pathlib import Path
from zipfile import ZipFile
import httpx
from test_student_web import server

BASE = Path(__file__).parent

def test_novel_release_routes():
    with server() as (base, _), httpx.Client(base_url=base, trust_env=False) as client:
        catalog = client.get("/dir3/novels/catalog.json")
        assert catalog.status_code == 200
        rows = catalog.json()
        assert {r["id"]: r["pages"] for r in rows} == {"paddy": 52, "reddy": 56, "bob": 56, "porky": 56, "blacky": 80, "peter": 80, "alice": 126, "danny":70, "littleprincess":289, "pollyanna":270, "jerry":72, "persuasion":355, "buster":69}
        assert json.loads((BASE / "dir3_novel_catalog.json").read_text()) == rows
        for book in rows:
            if book["id"] in ("peter", "alice", "danny", "littleprincess", "pollyanna", "jerry", "persuasion", "buster"):
                bid=book["id"]
                response = client.get(f"/dir3/novels/pages/{bid}.json", headers={"Accept-Encoding":"gzip"})
                assert response.status_code == 200
                assert response.headers["content-encoding"] == "gzip"
                pages=response.json()
                chapters=client.get(f"/dir3/novels/text/{bid}.json").json()
                assert len(pages)==book["pages"] and len(chapters)==book["chapters"]
                assert int(response.headers["Content-Length"]) < (400000 if bid=="persuasion" else 160000 if bid in ("littleprincess","pollyanna") else 75000)
                assert len(response.content) < (1500000 if bid=="persuasion" else 550000 if bid in ("littleprincess","pollyanna") else 250000)
                assert " ".join(" ".join(p.split()) for page in pages for p in page) == " ".join(" ".join(p.split()) for chapter in chapters for p in chapter)
                assert sum(len(p.split()) for page in pages for p in page)>({"alice":20000,"peter":12000,"danny":11000,"littleprincess":50000,"pollyanna":48000,"jerry":12000,"persuasion":70000,"buster":12500}[bid])
                assert min(sum(len(p.split()) for p in page) for page in pages)>=50
                assert client.get(f"/dir3/novels/pages/{bid}/1.webp").status_code == 404
                if bid=="alice":
                    assert book["author"]=="لويس كارول" and book["year"]==1865
                    assert chapters[0][0].startswith("الفصل الأول")
                    assert chapters[-1][-1]=="تمت."
                    assert "أرجيلة" in book["notice"] or "الأرجيلة" in book["notice"]
                if bid=="danny":
                    assert book["author"]=="ثورنتون دبليو برجس" and book["year"]==1915
                    assert len(chapters)==24 and chapters[0][0]=="داني فأر الحقل قلق"
                    assert chapters[-1][-1]=="تمت."
                if bid=="littleprincess":
                    assert book["author"]=="فرانسيس هودجسون برنيت" and book["year"]==1905
                    assert len(chapters)==19 and chapters[0][0]=="الفصل الأول: سارا"
                    assert chapters[-1][0]=="الفصل التاسع عشر: آن"
                    assert "وانطلقا بعيدًا" in chapters[-1][-1]
                    assert "حاولت ألا أكون شيئًا آخر" in chapters[-2][0]
                    assert "من صديق" in " ".join(chapters[14])
                if bid=="pollyanna":
                    assert book["author"]=="إليانور هودجمان بورتر" and book["year"]==1913
                    assert len(chapters)==32 and chapters[0][0]=="الفصل الأول: الآنسة بولي"
                    assert chapters[-1][-1]=="بوليانا."
                    assert "موعظة مسيحية" in book["notice"]
                if bid=="jerry":
                    assert book["author"]=="ثورنتون دبليو برجس" and book["year"]==1914
                    assert len(chapters)==25 and chapters[0][0].startswith("الفصل الأول")
                    assert chapters[-1][0]=="الفصل الخامس والعشرون: بادي القندس يقرر البقاء"
                    assert "داني فأر الحقل" in chapters[-1][-1]
                if bid=="buster":
                    assert book["year"]==1916 and len(chapters)==23
                    assert chapters[0][0].startswith("الفصل الأول: الدب باستر")
                    assert chapters[-1][-1]=="النهاية"
                if bid=="persuasion":
                    assert len(chapters)==24 and chapters[0][0]=="الفصل الأول"
                    assert chapters[-1][0]=="الفصل الرابع والعشرون" and chapters[-1][-1]=="تمت الرواية."
                    assert book["author"]=="جين أوستن"
                continue
            with ZipFile(BASE / f"dir3-novel-{book['id']}.zip") as archive:
                assert archive.testzip() is None
                assert archive.namelist() == [f"{n}.webp" for n in range(1, book["pages"] + 1)]
                for n in (1, book["pages"]):
                    response = client.get(f"/dir3/novels/pages/{book['id']}/{n}.webp")
                    assert response.status_code == 200
                    assert response.headers["content-type"] == "image/webp"
                    assert response.content == archive.read(f"{n}.webp")
                assert len(response.content) < 30000
                assert client.get(f"/dir3/novels/pages/{book['id']}/{book['pages'] + 1}.webp").status_code == 404
        for route in ("notabook/1.webp", "paddy/00.webp", "reddy/1.pdf", "bob/77.webp"):
            assert client.get(f"/dir3/novels/pages/{route}").status_code == 404
        assert client.post("/dir3/api/rating",json={"category":19}).status_code == 401
