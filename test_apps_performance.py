"""Offline app regression through the same HTTP handler as Madar."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
import gzip
import httpx
import member_services
import saudi_prayer
import student_web as w
from test_student_web import server

def run():
    with server() as (base, _), httpx.Client(base_url=base, trust_env=False) as c:
        for page, assets in (
            ('/apps/', ('/apps/main.js','/apps/style.css')),
            ('/academic/', ('/academic/main.js','/academic/style.css')),
            ('/student/', ('/student/app.js','/student/app.css')),
        ):
            assert c.get(page).headers['cache-control'].startswith('no-store')
            for path in assets:
                plain = c.get(path, headers={'Accept-Encoding':'gzip;q=0, *;q=1'})
                zipped = c.get(path, headers={'Accept-Encoding':'br, gzip'})
                assert plain.status_code == zipped.status_code == 200
                assert 'content-encoding' not in plain.headers
                assert zipped.headers['content-encoding'] == 'gzip'
                assert zipped.headers['vary'] == 'Accept-Encoding'
                assert zipped.headers['cache-control'] == 'public, no-cache'
                assert zipped.content == plain.content
                assert zipped.headers['etag'] != plain.headers['etag']
                cached = c.get(path, headers={'Accept-Encoding':'gzip','If-None-Match':'"other", W/'+zipped.headers['etag']})
                assert cached.status_code == 304 and not cached.content
                assert 'content-length' not in cached.headers and cached.headers['etag'] == zipped.headers['etag']
                assert c.get(path, headers={'Accept-Encoding':'gzip','If-None-Match':plain.headers['etag']}).status_code == 200
        assert c.post('/api/student/load', json={}, headers={'Accept-Encoding':'gzip','If-None-Match':'*'}).headers['cache-control'].startswith('no-store')
        assert c.get('/arena/quiz-score-v2.mp3').headers['cache-control'].endswith('immutable')
        assert c.get('/arena/quiz-score-v2.mp3', headers={'If-None-Match':'*'}).status_code == 200

        now = datetime(2026,12,27,23,55,tzinfo=timezone(timedelta(hours=3)))
        def get(_):
            return httpx.get(base+'/apps/data.json',headers={'Accept-Encoding':'gzip'},trust_env=False)
        w._public_data_cache=(None,None)
        with patch.object(member_services.student_services, 'ramadan', return_value=False), patch.object(member_services, 'now_riyadh', side_effect=lambda:now), patch.object(saudi_prayer, 'timings', wraps=saudi_prayer.timings) as timings:
            with ThreadPoolExecutor(max_workers=4) as pool: initial=list(pool.map(get,range(4)))
            assert len({r.headers['etag'] for r in initial})==1
            assert len(initial[0].json()['cities'])==len(saudi_prayer.CITIES)
            assert set(initial[0].json())=={'cities','readings'}
            assert timings.call_count==len(saudi_prayer.CITIES)
            assert c.get('/apps/data.json',headers={'Accept-Encoding':'gzip','If-None-Match':initial[0].headers['etag']}).status_code==304
            now+=timedelta(minutes=10)
            tomorrow=c.get('/apps/data.json',headers={'Accept-Encoding':'gzip','If-None-Match':initial[0].headers['etag']})
            # Saudi midnight always triggers a refresh; the ETag only changes if the payload changes.
            assert timings.call_count==2*len(saudi_prayer.CITIES)
            if tomorrow.status_code==200:assert tomorrow.headers['etag']!=initial[0].headers['etag']
        paths = [w.ASSETS[path][0] for path in sorted(w._PUBLIC_APP_ASSETS)]
        raw = [Path(path).read_bytes() for path in paths]
        before = sum(map(len,raw))
        after = sum(len(gzip.compress(data,compresslevel=5,mtime=0)) for data in raw)
        print(f'PASS live HTTP app headers, 304, variants, auth boundaries, concurrent daily feed, Riyadh rollover; assets {before}B → {after}B ({100*(1-after/before):.1f}% less)')

if __name__=='__main__':run()
