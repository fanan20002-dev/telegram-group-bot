import json
from pathlib import Path
import httpx
from test_student_web import server

BASE=Path(__file__).parent

def test_novel_fonts_and_exact_reader():
    with server() as (base, _), httpx.Client(base_url=base, trust_env=False) as c:
        assert "font-src 'self';" in c.get("/dir3/").headers["Content-Security-Policy"]
        assert "font-src" not in c.get("/apps/").headers["Content-Security-Policy"]
        books=c.get('/dir3/novels/catalog.json').json()
        assert len(books)==11
        assert sum(row['pages'] for row in books)==1207
        assert all(row.get("textAvailable") is True for row in books)
        for row in books:
            if not row.get('textAvailable'):continue
            url=f"/dir3/novels/text/{row['id']}.json"
            r=c.get(url,headers={'Accept-Encoding':'gzip'})
            assert r.status_code==200 and r.headers['Content-Encoding']=='gzip'
            assert r.content==(BASE/f"dir3-novel-text-{row['id']}.json").read_bytes()
            chapters=r.json()
            assert len(chapters)==row['chapters']
            assert all(len(ch)>1 and all(isinstance(s,str) and s.strip() for s in ch) for ch in chapters)
        assert '/cards/NotoKufiArabic.woff' in c.get('/dir3/style.css').text
        assert '/cards/NotoNaskhArabic.woff' in c.get('/dir3/style.css').text
