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
        assert {r["id"]: r["pages"] for r in rows} == {"paddy": 52, "reddy": 56, "bob": 56, "porky": 56, "blacky": 80, "peter": 80}
        assert json.loads((BASE / "dir3_novel_catalog.json").read_text()) == rows
        for book in rows:
            if book["id"] == "peter":
                response = client.get("/dir3/novels/pages/peter.json", headers={"Accept-Encoding":"gzip"})
                assert response.status_code == 200
                assert response.headers["content-encoding"] == "gzip"
                pages=response.json()
                chapters=client.get("/dir3/novels/text/peter.json").json()
                assert len(pages)==book["pages"] and len(chapters)==26
                assert len(response.content) < 150000
                assert " ".join(" ".join(p.split()) for page in pages for p in page) == " ".join(" ".join(p.split()) for chapter in chapters for p in chapter)
                assert sum(len(p.split()) for page in pages for p in page)>12000
                assert client.get("/dir3/novels/pages/peter/1.webp").status_code == 404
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
