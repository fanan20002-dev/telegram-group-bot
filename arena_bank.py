"""Shared quiz state. The arena event loop serializes decisions and owns the clock."""
import asyncio
import base64
import io
import wave
from functools import lru_cache
import random
import secrets
import time
import unicodedata

import arena_finish
import arena_quiz_voice
import million_result_voice
from question_bank_data import QUESTIONS

ACTIVE = {}
QUESTION_SECONDS = 30
COMPUTER_ID = 0
COMPUTER_NAME = "الكمبيوتر"
READ_LEAD = 4.0
ROUNDS = 30
MAX_TIE_QUESTIONS = 3
LABEL = "بنك الأسئلة"
CHAT_PHASES = frozenset(("loading", "reading", "open", "result", "tie_preparing", "tie_intro"))


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS tg_quiz_bank_used(
        chat_id INTEGER NOT NULL, question TEXT NOT NULL,
        PRIMARY KEY(chat_id,question)) WITHOUT ROWID""")
    db.commit()


@lru_cache(maxsize=32)
def prompt_clip(entry):
    logged=arena_quiz_voice.load(entry.key)
    if logged:return logged
    text=entry.prompt
    if entry.flag:
        # All flag questions are read the same way; the distinct flag is visual.
        text="لأي دولة يعود العلم الظاهر على الشاشة؟"
    cached=custom_prompt(text)
    if cached:return cached
    return arena_finish.quiz_prompt(text)


@lru_cache(maxsize=24)
def custom_prompt(text):
    encoded=million_result_voice.audio(text)
    if not encoded:return None
    with wave.open(io.BytesIO(base64.b64decode(encoded))) as wav:
        return encoded,wav.getnframes()/wav.getframerate()



def create(A, bot, chat, user):
    current = ACTIVE.get(chat.id)
    if current and current.get("phase") not in ("finished", "cancelled"):
        return current["id"]
    import arcade_live as live
    s = dict(id=secrets.token_urlsafe(15), cid=chat.id, chat=chat, bot=bot, host=user.id,
             players={}, phase="lobby", round=0, seen=set(), topics=[], version=0, roster_version=0, chat_open=True)
    live.invitation(s, "question_bank")
    add_player(A,s,user)
    s["used"]={row[0] for row in A.db().execute("SELECT question FROM tg_quiz_bank_used WHERE chat_id=?",(chat.id,))}
    ACTIVE[chat.id] = s
    arm(s, 240)
    million_result_voice.warm()
    return s["id"]


def can_join(s,uid):
    if "ended" in s or uid in s["departed"]:return False
    return s["phase"]=="lobby" or s["phase"] in CHAT_PHASES and uid not in s.get("bank_guests",{})


def add_player(A,s,user):
    if user.id not in s["players"]:
        first_round=s["round"]+1 if s["phase"]!="lobby" else 1
        s["players"][user.id]=dict(name=A.uidname(user),correct=0,speed=0.0,first_round=first_round)
        s["roster_version"]+=1


def arm(s, delay):
    s["deadline"] = time.monotonic() + delay
    s["version"] += 1
    version=s["version"]
    if s.get("timer"):
        s["timer"].cancel()
    s["timer"] = asyncio.get_running_loop().call_later(
        delay, lambda: asyncio.create_task(on_timer(s, version)))


def alive(s):
    import arcade_live as live
    return live.ROOMS.get(s["id"]) is s and "ended" not in s


async def on_timer(s,version):
    if not alive(s) or version != s["version"] or time.monotonic() < s["deadline"]-.02:
        return
    import arcade_live as live
    if not live.A.enabled(s["cid"]):
        return close(s,"أُوقفت الألعاب في القروب.")
    phase=s["phase"]
    if phase=="lobby": close(s,"انتهى وقت انتظار اللاعبين.")
    elif phase=="tie_intro": await question(s)
    elif phase=="reading":
        s["phase"]="open"
        s["opened_at"]=time.monotonic()
        arm(s, QUESTION_SECONDS)
        if COMPUTER_ID in eligible_players(s):
            start_computer_turn(s)
    elif phase=="open": grade(s,None)
    elif phase=="result": await after_result(s)


def drop(cid):
    s=ACTIVE.get(cid)
    if s:close(s,"أُوقفت الألعاب في القروب.")


def close(s, message):
    if not alive(s):return
    s["phase"]="cancelled"
    s["notice"]=message
    stop(s,message)


def stop(s,message):
    import arcade_live as live
    if s.get("timer"):s["timer"].cancel()
    cancel_computer_turn(s)
    s["deadline"]=0
    if ACTIVE.get(s["cid"]) is s:ACTIVE.pop(s["cid"])
    live.close(s,message)


def leave(s,uid):
    if uid not in s["players"]:return
    s["roster_version"]+=1
    if s["phase"]=="lobby":
        if uid==s["host"]:return close(s,"ألغى المنظّم المسابقة قبل البداية.")
        s["players"].pop(uid)
    elif not any(v!=COMPUTER_ID and v not in s["departed"] for v in s["players"]):
        close(s,"غادر جميع المتسابقين.")
    elif s.get("finalists") and uid in s["finalists"] and s.get("win") is None:
        eligible=eligible_players(s)
        if eligible:finish(s,winner=eligible[0])
        else:finish(s,tie_draw=True)
    elif s["phase"]=="open" and all(v in s["attempted"] for v in eligible_players(s)):
        grade(s,None)


def draw(s):
    import arcade_live as live
    choices=[q for q in QUESTIONS if q.key not in s["seen"] and q.key not in s["used"]]
    if not choices:
        if len(s["used"])<len(QUESTIONS):return None
        live.A.db().execute("DELETE FROM tg_quiz_bank_used WHERE chat_id=?",(s["cid"],))
        live.A.db().commit()
        s["used"].clear()
        choices=[q for q in QUESTIONS if q.key not in s["seen"]]
    level=4 if s.get("finalists") else min(4,s["round"]//6)
    different=[q for q in choices if q.topic not in s["topics"]]
    preferred=different or choices
    close=[q for q in preferred if abs(q.level-level)<=1]
    # Keep a healthy chance of less numerous subjects such as oceans and poetry.
    preferred=close or preferred
    topics=sorted({q.topic for q in preferred})
    if not topics:return None
    topic=random.choice(topics)
    return random.choice([q for q in preferred if q.topic==topic])


async def question(s):
    import arcade_live as live
    if not alive(s):return
    s.update(phase="loading",deadline=0,stamp=secrets.token_urlsafe(12), clip=None, win=None,
             prompt=None, flag="", choices=[], correct=None, attempted=set(), notice=None, applause_at=None,
             sound_job=None, speech=None)
    for _ in range(5):
        q=draw(s)
        if not q:break
        s["seen"].add(q.key)
        try:clip=await asyncio.wait_for(asyncio.to_thread(prompt_clip,q),4)
        except TimeoutError:clip=None
        if not alive(s):return
        if not clip:continue
        live.A.db().execute("INSERT OR IGNORE INTO tg_quiz_bank_used VALUES(?,?)",(s["cid"],q.key))
        live.A.db().commit()
        s["used"].add(q.key)
        if s.get("finalists"):s["tie_round"]+=1
        else:s["round"]+=1
        opts=[q.answer,*q.wrong]
        random.shuffle(opts)
        s["topics"]=(s["topics"]+[q.topic])[-5:]
        s.update(phase="reading", prompt=q.prompt, flag=q.flag, choices=opts, correct=opts.index(q.answer),
                 clip=clip[0], read_at=time.monotonic()+READ_LEAD, read_seconds=clip[1])
        arm(s,READ_LEAD+clip[1]+.15)
        return
    close(s,"تعذّر تحميل صوت الأسئلة؛ ابدأ مسابقة جديدة.")


def ranked(s):
    return sorted(s["players"], key=lambda u:(-s["players"][u]["correct"],s["players"][u]["speed"]))


def eligible_players(s):
    if s.get("finalists"):
        return [u for u in s["finalists"] if u not in s["departed"]]
    return [u for u,p in s["players"].items() if u not in s["departed"] and p.get("first_round",1)<=s["round"]]


def spoken_name(name, fallback):
    text=unicodedata.normalize("NFKC",name[:80])
    text=" ".join("".join(c if c.isalpha() or c.isspace() else " " for c in text).split())[:24].strip()
    return text or fallback


async def after_result(s):
    if s.get("finalists"):
        if s.get("win") is not None:
            return finish(s,winner=s["win"])
        if s["tie_round"]>=MAX_TIE_QUESTIONS:
            return finish(s,tie_draw=True)
        return await question(s)
    if s["round"]<ROUNDS:return await question(s)
    top=[u for u in ranked(s) if u not in s["departed"] and s["players"][u].get("first_round",1)<=s["round"]]
    if len(top)<2 or s["players"][top[0]]["correct"]!=s["players"][top[1]]["correct"]:
        return finish(s)
    # If several players share first place, only the two quickest qualify.
    first,second=top[:2]
    s.update(finalists=(first,second),tie_round=0,phase="tie_preparing",stamp=secrets.token_urlsafe(12),
             deadline=0,win=None,clip=None,prompt=None,flag="",choices=[],correct=None,attempted=set(),applause_at=None)
    stamp=s["stamp"]
    a=spoken_name(s["players"][first]["name"],"المتسابق الأول")
    b=spoken_name(s["players"][second]["name"],"المتسابق الثاني")
    phrase=f"انتهت الأسئلة الثلاثون بالتعادل بين {a}، و {b}. عندنا سؤال فاصل للمتسابقين فقط."
    def announcement():
        return custom_prompt(phrase) or arena_finish.quiz_prompt(phrase)
    try:clip=await asyncio.wait_for(asyncio.to_thread(announcement),6)
    except (TimeoutError, ValueError, wave.Error, EOFError):clip=None
    if not alive(s) or s["stamp"]!=stamp:return
    s.update(phase="tie_intro",clip=clip[0] if clip else None,read_at=time.monotonic()+READ_LEAD,
             read_seconds=clip[1] if clip else 2.5)
    arm(s,READ_LEAD+s["read_seconds"]+.2)


def speak(s, phrase):
    s["speech"]=phrase
    async def generate():
        return await asyncio.to_thread(lambda: million_result_voice.audio(phrase) or arena_finish.speech_wav(phrase))
    s["sound_job"]=asyncio.create_task(generate())


def cancel_computer_turn(s):
    task=s.pop("computer_task",None)
    if task and task is not asyncio.current_task() and not task.done():task.cancel()


def start_computer_turn(s):
    cancel_computer_turn(s)
    s["computer_task"]=asyncio.create_task(computer_answer(s,s["stamp"]))


async def computer_answer(s,stamp):
    try:
        await asyncio.sleep(random.uniform(6,18))
        if not alive(s) or s["stamp"]!=stamp or s["phase"]!="open" or time.monotonic()>=s["deadline"]:
            return
        difficulty=4 if s.get("finalists") else min(4,(s["round"]-1)//6)
        odds=.74-difficulty*.055
        choice=s["correct"] if random.random()<odds else random.choice([i for i in range(4) if i!=s["correct"]])
        answer(s,COMPUTER_ID,choice)
    except asyncio.CancelledError:
        return


def answer(s,uid,choice):
    if s["phase"]!="open" or uid not in eligible_players(s):return
    if time.monotonic()>=s["deadline"]:
        grade(s,None)
    elif uid not in s["attempted"] and type(choice) is int and 0<=choice<4:
        s["attempted"].add(uid)
        if choice==s["correct"]:grade(s,uid)
        elif all(v in s["attempted"] for v in eligible_players(s)):grade(s,None)


def grade(s,uid):
    if s["phase"]!="open":return
    cancel_computer_turn(s)
    s.update(phase="result",win=uid,clip=None,applause_at=time.monotonic()+2 if uid is not None else None)
    if uid is not None:
        p=s["players"][uid]
        p["correct"]+=1
        s["roster_version"]+=1
        p["speed"]+=time.monotonic()-s["opened_at"]
        speak(s,million_result_voice.phrase(p["name"],True,0))
    arm(s,12 if uid is not None else 5)


async def photo(s,uid):
    try:
        async with asyncio.timeout(7):
            pictures=await s["bot"].get_user_profile_photos(uid,limit=1)
            if not pictures.photos:return None
            image=min(pictures.photos[0],key=lambda p:p.width*p.height)
            if image.file_size and image.file_size>300_000:return None
            file=await s["bot"].get_file(image.file_id)
            if file.file_size and file.file_size>300_000:return None
            data=await file.download_as_bytearray()
            if len(data)>300_000:return None
            return await asyncio.to_thread(photo_data,data)
    except Exception:return None


def photo_data(data):
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        if im.width*im.height>2_000_000:return None
        im.thumbnail((128,128))
        out=io.BytesIO()
        im.convert("RGB").save(out,"JPEG",quality=77)
    return "data:image/jpeg;base64,"+base64.b64encode(out.getvalue()).decode("ascii")


def finish(s,winner=None,tie_draw=False):
    if not alive(s):return
    top=[u for u in ranked(s) if u not in s["departed"] and s["players"][u].get("first_round",1)<=s["round"]]
    if winner is None and not tie_draw and top and s["players"][top[0]]["correct"]>0:winner=top[0]
    if tie_draw:s["notice"]="انتهت المسابقة بالتعادل؛ لم تُسجّل إجابة صحيحة في الأسئلة الفاصلة."
    s.update(phase="finished",win=winner,stamp=secrets.token_urlsafe(12),speech=None,sound_job=None,
             applause_at=time.monotonic()+2 if winner is not None else None)
    if winner is not None:
        name=million_result_voice.phrase(s["players"][winner]["name"],True,0).split(". إجابة صحيحة.",1)[0].removeprefix("ممتاز").strip()
        speak(s,f"انتهت مسابقة بنك الأسئلة. ألف مبروك {name}، أنت الفائز!" if name else
              "انتهت مسابقة بنك الأسئلة. ألف مبروك للفائز!")
        if winner!=COMPUTER_ID:s["photo_job"]=asyncio.create_task(photo(s,winner))
    stop(s,"انتهت المسابقة.")


def view(s,uid,client_roster=None):
    p=s["players"].get(uid)
    winner=s["players"].get(s.get("win"))
    ranked_ids=ranked(s) if s["phase"]!="reading" and s["phase"]!="open" else []
    result=s["phase"]=="result"
    finalists=s.get("finalists",())
    show_question=p is not None and (not finalists or uid in finalists)
    waiting=bool(p and not finalists and s["phase"] in CHAT_PHASES and p.get("first_round",1)>s["round"] and s["round"]>0)
    chat_live=s["phase"] in CHAT_PHASES and p is not None
    chat=[dict(name=s["players"].get(sender,{}).get("name","لاعب"),mine=sender==uid,text=text) for sender,text in list(s["messages"])[-14:]] if chat_live else []
    people=[dict(name=p["name"],score=p["correct"],host=u==s["host"],computer=u==COMPUTER_ID,left=u in s["departed"]) for u,p in s["players"].items()] if client_roster!=s["roster_version"] else None
    return dict(phase=s["phase"], stamp=s.get("stamp",s["id"]), match=s["id"],
        round=s["round"], total=ROUNDS, tieRound=s.get("tie_round",0),
        finalists=[s["players"][u]["name"] for u in finalists], canAnswer=uid in eligible_players(s),
        canJoin=p is None and can_join(s,uid), waitingRound=waiting, left=max(0,s["deadline"]-time.monotonic()),
        count=sum(u not in s["departed"] for u in s["players"]),
        host=uid==s["host"], rosterVersion=s["roster_version"], people=people, chatLive=chat_live, chatOpen=chat_live and s["chat_open"], joined=p is not None, stoppedByHost=s.get("host_stopped",False), points=p["correct"] if p else 0,
        attempted=uid in s.get("attempted",()), notice=s.get("notice"),
        prompt=s.get("prompt") if show_question else None, flag=s.get("flag","") if show_question else "",
        options=s.get("choices",[]) if show_question and s["phase"] in ("open","result") else [], chat=chat,
        correct=s.get("correct") if show_question and result else None, applauseIn=(s["applause_at"]-time.monotonic()) if s.get("applause_at") else None, winner=winner["name"] if winner else None,
        winnerScore=winner["correct"] if winner else None,winnerComputer=s.get("win")==COMPUTER_ID,
        leaders=[dict(name=s["players"][u]["name"],points=s["players"][u]["correct"]) for u in ranked_ids[:8] if s["players"][u]["correct"]],
        share=f"https://t.me/{s['bot'].username}?start=arena_{s['id']}" if p and can_join(s,uid) else None)


async def play(A,s,user,action,body,denied):
    uid=user.id; p=s["players"].get(uid); stamp=body.get("stamp")
    phase=s["phase"]
    if not p and not can_join(s,uid):
        raise denied("الانضمام أثناء المسابقة متاح لأعضاء القروب فقط.")
    if action=="join" and not p and can_join(s,uid):
        if not body.get("page"):raise denied("أعد فتح اللعبة.")
        add_player(A,s,user)
        s["pages"][uid]=body["page"]
    elif action in ("bank_start","bank_start_computer") and phase=="lobby" and uid==s["host"]:
        if action=="bank_start_computer":
            s["players"][COMPUTER_ID]=dict(name=COMPUTER_NAME,correct=0,speed=0.0,first_round=1)
            s["roster_version"]+=1
        elif len(s["players"])<2:
            return dict(view(s,uid,body.get("roster")),notice="انتظر دخول لاعب آخر، أو ابدأ ضد الكمبيوتر.")
        if s.get("timer"):s["timer"].cancel()
        await question(s)
    elif action=="bank_stop" and uid==s["host"] and phase not in ("finished","cancelled"):
        s["host_stopped"]=True
        close(s,"أغلق مدير اللعبة المسابقة للجميع.")
    elif action=="bank_chat_toggle":
        if uid!=s["host"] or phase not in CHAT_PHASES:
            raise denied("التحكم بالدردشة لمدير الجلسة أثناء المسابقة فقط.")
        if type(body.get("open")) is not bool:
            raise denied("اختر فتح الدردشة أو قفلها.")
        s["chat_open"]=body["open"]
    elif action=="bank_chat":
        if not p or phase not in CHAT_PHASES:raise denied("الدردشة متاحة داخل المسابقة بعد بدايتها فقط.")
        if not s["chat_open"]:raise denied("قفل مدير اللعبة الدردشة الكتابية.")
        import arcade_live as live
        live.store_chat(s,uid,body.get("text"))
    elif action=="bank_answer" and p and phase=="open" and uid in eligible_players(s) and stamp==s.get("stamp"):
        answer(s,uid,body.get("choice"))
    elif action=="bank_prompt" and p and stamp==s.get("stamp"):
        if not (phase=="tie_intro" or phase=="reading" and uid in eligible_players(s)):
            return {"audio":None}
        return dict(audio=s["clip"], startsIn=s["read_at"]-time.monotonic(), duration=s["read_seconds"])
    elif action=="bank_announcement" and p and phase in ("result","finished") and stamp==s.get("stamp"):
        job=s.get("sound_job")
        data=None
        if job:
            try:data=await asyncio.wait_for(asyncio.shield(job),3)
            except TimeoutError:pass
        return dict(audio=data,speech=s.get("speech"))
    elif action=="bank_photo" and p and phase=="finished" and stamp==s.get("stamp"):
        job=s.get("photo_job")
        try:return {"photo":await asyncio.wait_for(asyncio.shield(job),8) if job else None}
        except TimeoutError:return {"photo":None}
    return view(s,uid,body.get("roster"))
