"""Reader downloads only requested content; existing full URLs remain stable."""
import httpx
from test_student_web import server

def test_novel_parts_exact_content_and_small_transfers():
    with server() as (base,_), httpx.Client(base_url=base, trust_env=False, headers={"Accept-Encoding":"gzip"}) as c:
        rows=c.get("/dir3/novels/catalog.json?v=2").json()
        for b in rows:
            book=b["id"]
            prefix=f"/dir3/novels/text/{book}"
            full=c.get(prefix+".json")
            assert full.status_code==200
            chapters=full.json()
            index=c.get(prefix+"/index.json")
            assert index.status_code==200
            assert index.json()==[ch[0] for ch in chapters]
            for number in (1,len(chapters)):
                r=c.get(prefix+f"/{number}.json")
                assert r.status_code==200 and r.headers["Content-Encoding"]=="gzip"
                assert r.json()==chapters[number-1]
            assert c.get(prefix+f"/{len(chapters)+1}.json").status_code==404
            if b["id"]=="persuasion":
                first=c.get(prefix+"/1.json")
                assert int(first.headers["Content-Length"])+int(index.headers["Content-Length"])<int(full.headers["Content-Length"])*.1
                assert c.get(prefix+"/1.json",headers={"If-None-Match":first.headers["ETag"]}).status_code==304
            if b.get("pageLayout")=="typeset-text":
                prefix=f"/dir3/novels/pages/{book}"
                pages=c.get(prefix+".json")
                assert pages.status_code==200
                body=pages.json()
                for n in (1,len(body)):
                    assert c.get(prefix+f"/{n}.json").json()==body[n-1]
                assert c.get(prefix+f"/{len(body)+1}.json").status_code==404
                assert c.get(prefix+"/index.json").status_code==404
                if book=="persuasion":
                    first=c.get(prefix+"/1.json")
                    assert int(first.headers["Content-Length"]) < int(pages.headers["Content-Length"])*.02
        for bad in ("text/unknown/1.json","pages/paddy/1.json","text/paddy/0.json","text/paddy/00.json","text/paddy/100000.json"):
            assert c.get("/dir3/novels/"+bad).status_code==404
