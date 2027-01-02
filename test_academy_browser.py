"""Exercise the actual owner draft UI on a mobile-sized Chromium viewport."""
import os
import json
from playwright.sync_api import sync_playwright,expect
from test_academy_owner import academy_server,A,B,init_data

def test_academy_mobile():
    with academy_server() as (base,_),sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--disable-gpu","--no-zygote"])
        for who in (B,A):
            c=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
            page=c.new_page();errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.route("https://telegram.org/**",lambda r:r.fulfill(status=200,content_type="application/javascript",body='window.Telegram={WebApp:{initData:'+json.dumps(init_data(who))+',ready(){},expand(){}}};'))
            page.goto(base+"/academy-owner/")
            if who==B:
                expect(page.locator("#gateMessage")).to_contain_text("للمالك الأساسي فقط")
                expect(page.locator("#authorized")).to_be_hidden()
                c.close();continue
            expect(page.locator("#authorized")).to_be_visible()
            expect(page.locator("#sections button")).to_have_count(6)
            page.locator('[data-level=specialties]').click()
            expect(page.locator("#specialtiesDirectory .card")).to_have_count(21)
            page.locator('[data-level=practice]').click();expect(page.locator("#scopeTitle")).to_have_text("التدريب التطبيقي")
            page.wait_for_timeout(200)
            page.locator('[data-level="1"]').click()
            page.wait_for_timeout(200)
            page.locator("#newCourse").click();page.locator("#courseTitle").fill("مادة اختبار خاصة");page.locator("#courseDescription").fill("نبذة تجريبية");page.locator("#saveCourse").click()
            expect(page.locator("#chapterArea")).to_be_visible()
            page.locator("#newChapter").click()
            page.locator("#chapterTitle").fill("الفصل الأول");page.locator("#explanation").fill("شرح <script> غير منفذ");page.locator("#exercise").fill("تمرين واختبار");page.locator("#source").fill("مصدر اختبار")
            page.locator(".bulk summary").click()
            page.locator("#bulkText").fill("ما العدد الصحيح؟ | واحد | اثنان | ثلاثة | أربعة | 2 | الشرح: اثنان")
            page.locator("#bulkImport").click();expect(page.locator(".question")).to_have_count(1)
            page.locator("#saveChapter").click();expect(page.locator("#status")).to_contain_text("حفظ الفصل")
            page.locator("#preview").click();expect(page.locator("#previewExplanation")).to_contain_text("<script>")
            page.locator("#previewComplete").check();assert page.locator("#previewProgress").evaluate("(x)=>x.value") == 1
            page.locator("#startQuiz").click();expect(page.locator(".choice")).to_have_count(4)
            page.get_by_role("button",name="واحد",exact=True).click();expect(page.locator("#quizFeedback")).to_contain_text("اثنان")
            page.locator("#quizNext").click();expect(page.locator("#quizWrong")).to_be_visible()
            page.locator("#quizWrong").click();page.get_by_role("button",name="اثنان",exact=True).click();expect(page.locator("#quizFeedback")).to_contain_text("صحيحة")
            page.locator("#quizNext").click();expect(page.locator("#quizQuestion")).to_contain_text("١٠٠")
            # Refresh and ensure draft persists; no publish control exists.
            page.reload();expect(page.locator("#authorized")).to_be_visible()
            expect(page.locator("#courses")).to_contain_text("مادة اختبار خاصة");page.locator("#courses button").click()
            page.locator("#chapters button").click();expect(page.locator("#explanation")).to_have_value("شرح <script> غير منفذ")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert not errors,errors
            c.close()
        browser.close()

if __name__=="__main__":test_academy_mobile();print("PASS owner-only mobile UI, courses/chapters, persistence, bulk import, preview, quiz and wrong answer retry")
