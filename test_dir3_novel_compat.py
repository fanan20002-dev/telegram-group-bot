"""A stale in-app browser must not reject all books after a later release."""
import httpx
from test_student_web import server

def test_legacy_catalog_versions_and_cache():
    with server() as (base, _), httpx.Client(base_url=base, trust_env=False) as c:
        url="/dir3/novels/catalog.json"
        latest=c.get(url)
        assert latest.status_code==200
        rows=latest.json()
        assert len(rows)>=12
        for version, ids in (
            ("1", ["paddy","reddy","bob","porky","blacky"]),
            ("20261231-jerry", ["paddy","reddy","bob","porky","blacky","peter","alice","danny","littleprincess","pollyanna","jerry"]),
            ("20270101-persuasion", ["paddy","reddy","bob","porky","blacky","peter","alice","danny","littleprincess","pollyanna","jerry","persuasion"]),
        ):
            r=c.get(url,params={"v":version},headers={"Accept-Encoding":"gzip"})
            assert r.status_code==200 and r.headers["Content-Encoding"]=="gzip"
            assert [row["id"] for row in r.json()]==ids
            assert r.json()==[row for row in rows if row["id"] in ids]
            assert c.get(url,params={"v":version},headers={"Accept-Encoding":"gzip","If-None-Match":r.headers["ETag"]}).status_code==304
            assert c.get(url,params={"v":version},headers={"Accept-Encoding":"identity"}).json()==r.json()
        assert c.get(url,params={"v":"2"}).json()==rows
        assert c.get(url,params={"v":"unknown"}).json()==rows
        assert c.get("/dir3/?v=20270101-catalog-v2").status_code==200
        assert "font-src 'self';" in c.get("/dir3/?v=20270101-catalog-v2").headers["Content-Security-Policy"]
        assert "catalog.json?v=2" in c.get("/dir3/novels.js").text
        assert "/dir3/?v=20270101-catalog-v2" in c.get("/apps/main.js").text
