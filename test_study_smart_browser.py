"""Mobile Chromium test of the real static HTTP handler; no Telegram account."""
from urllib.parse import urlencode
from pathlib import Path
import json,os
import httpx
from playwright.sync_api import sync_playwright, expect
from test_student_web import server


def test_study_browser():
    with server() as (base,_),httpx.Client(base_url=base,trust_env=False) as http:
        for route in ("/study/","/study/style.css","/study/engine.js","/study/main.js","/study/sw.js"):
            assert http.get(route).status_code==200
        assert "worker-src 'self'" in http.get("/study/").headers["content-security-policy"]
        assert "worker-src" not in http.get("/apps/").headers["content-security-policy"]
        assert "/study/" in http.get("/apps/main.js").text
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--disable-gpu","--no-zygote"])
            ctx=b.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,accept_downloads=True)
            page=ctx.new_page();errors=[];api=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.on("request",lambda r:api.append(r.url) if r.method!="GET" else None)
            ctx.route("https://telegram.org/**",lambda r:r.fulfill(status=200,content_type="application/javascript",body=""))
            launch=lambda uid:base+"/study/#"+urlencode({"tgWebAppData":urlencode({"user":json.dumps({"id":uid})})})
            page.goto(launch(10001));expect(page.locator("h1")).to_contain_text("ذاكر بذكاء")
            page.locator("#deckAdd").click();page.locator("#deckName").fill("تاريخ");page.locator("#deckSave").click()
            page.locator('[data-view=create]').click()
            page.locator("#summary").fill("الماء: سائل شفاف\nما عاصمة السعودية؟ | الرياض\nالتمثيل الضوئي: يصنع النبات غذاءه")
            page.locator("#generate").click();expect(page.locator(".draft")).to_have_count(3)
            page.locator("#saveDrafts").click();expect(page.locator("#total")).to_have_text("٣")
            page.locator('[data-view=home]').click();page.locator("#quiz").click()
            expect(page.locator(".choice")).to_have_count(3)
            # Select the exact answer from this locally stored test card.
            q=page.locator("#prompt").inner_text()
            data=page.evaluate("JSON.parse(localStorage.getItem('durr-study-v1:10001'))")
            right=next(c["a"] for c in data["cards"] if c["q"]==q)
            page.locator(".choice").filter(has_text=right).click();expect(page.locator("#feedback")).to_contain_text("صحيحة")
            page.locator("#advance").click()
            page.on("dialog",lambda d:d.accept())
            page.locator("#stop").click()
            page.locator('[data-view=progress]').click()
            expect(page.locator("#progress")).to_contain_text("الإجابات الصحيحة")
            with page.expect_download() as dl:page.locator("#export").click()
            assert json.loads(Path(dl.value.path()).read_text())["cards"][0]["q"]
            # Service worker cache is ready, then reload without any network.
            page.evaluate("navigator.serviceWorker.ready");page.wait_for_function("navigator.serviceWorker.controller !== null")
            ctx.set_offline(True);page.reload(wait_until="domcontentloaded")
            expect(page.locator("#total")).to_have_text("٣")
            page.locator("#allReview").click();page.locator("#reveal").click()
            expect(page.locator("#revealAnswer")).to_be_visible()
            page.locator('[data-grade="2"]').click();page.locator("#advance").click()
            ctx.set_offline(False)
            # Switch to a separate account on the same device, no inherited cards.
            page.goto(base+"/study/");page.goto(launch(10002));page.reload()
            expect(page.locator("#total")).to_have_text("٠")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert not api,api
            assert not errors,errors
            b.close()


if __name__=="__main__":test_study_browser();print("PASS mobile UI, offline reload, account separation, backup and no POSTs")
