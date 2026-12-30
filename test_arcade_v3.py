import asyncio, os, tempfile, io
from types import SimpleNamespace as NS
from telegram.constants import ChatType
from telegram import ChatPermissions
from telegram.ext import Application, CommandHandler
from PIL import Image
import bot as b
import arcade_v3 as a
import chess
I,E=-100101,-100202
for cid,external,owner in [(I,0,100),(E,1,201)]:
    b.db.execute("INSERT INTO external_group_control(chat_id,title,is_external,added_by,created_at,updated_at) VALUES(?,?,?,?,?,?)",(cid,str(cid),external,owner,b.now(),b.now()))
b.db.execute("INSERT INTO watched_groups(chat_id,title,added_at) VALUES(?,?,?)",(I,'internal',b.now()))
b.db.commit()
assert not b.game_enabled(I) and b.game_enabled(E)
b.game_set_state(E,201,enabled=False)
assert not b.game_enabled(E)
b.game_set_state(E,201,enabled=True)
assert b.game_enabled(E)
b.game_set_state(E,201,enabled=False)
assert b.game_can_manage(100,I) and b.game_can_manage(100,E)
assert b.game_can_manage(201,E) and not b.game_can_manage(201,I)
b.game_set_state(I,100,enabled=True)
assert b.game_enabled(I) and not b.game_enabled(E)
class Message:
    def __init__(self,text='',mid=0,reply=None):
        self.text=text;self.message_id=mid;self.responses=[];self.reply_to_message=reply
    async def reply_text(self,text,**kw): self.responses.append((text,kw))
class Query:
    def __init__(self,data,mid,user):
        self.data=data;self.message=Message(mid=mid);self.from_user=user;self.answers=[];self.edits=[]
    async def answer(self,*args,**kw):self.answers.append((args,kw))
    async def edit_message_text(self,text,**kw):self.edits.append((text,kw))
    async def edit_message_caption(self,**kw):self.edits.append(kw)
    async def edit_message_reply_markup(self,**kw):pass
class Fake:
    id=999
    def __init__(self):self.seq=0;self.sent=[];self.status={};self.restrict=[]
    async def get_chat_member(self,chat_id,user_id):
        status=self.status.get(user_id,'administrator' if user_id==self.id else 'member')
        return NS(status=status,is_member=True,can_send_messages=(status!='restricted'),can_restrict_members=True,user=user(user_id))
    async def send_message(self,chat_id,text,**kw):
        self.seq+=1;self.sent.append((chat_id,text,kw));return Message(mid=self.seq)
    async def send_photo(self,chat_id,photo,caption,**kw):
        im=Image.open(photo);im.verify();return await self.send_message(chat_id,caption,**kw)
    async def edit_message_text(self,**kw):self.sent.append(kw)
    async def edit_message_caption(self,**kw):self.sent.append(kw)
    async def get_chat(self,chat_id):return NS(permissions=ChatPermissions(can_send_messages=True,can_invite_users=True))
    async def restrict_chat_member(self,*args,**kw):
        if args:kw.update(chat_id=args[0],user_id=args[1])
        self.restrict.append(kw);return True
    async def send_dice(self,chat_id,emoji):
        self.seq+=1;return NS(message_id=self.seq,dice=NS(value=6))
fb=Fake();ctx=NS(bot=fb,args=[])
def user(uid):return NS(id=uid,full_name='عضو '+str(uid),username=None,is_bot=False)
def upd(cid,uid,data=None,mid=0,text='',target=None,reply=None):
    u=user(uid); chat=NS(id=cid,type=ChatType.SUPERGROUP,title=str(cid))
    q=Query(data,mid,u) if data else None
    msg=q.message if q else Message(text,reply=NS(from_user=user(target)) if target else reply)
    return NS(effective_chat=chat,effective_user=u,callback_query=q,effective_message=msg)
def score(uid,cid=I):
    r=b.game_scores(cid,uid=uid)
    return r[0][1] if r else 0
async def callback(m,uid,action):
    await b.callback(upd(I,uid,a.mkey(m,action),m['message_id']),ctx)
async def start_match(kind,first,second=None):
    a.ENTRY_LAST.clear()
    await b.game_start_round(upd(I,first,target=second),ctx,kind)
    return a.MATCHES[I]
async def accept(m,uid):
    await a.handle_text(upd(I,uid,text='موافق'),ctx)
    assert m['b']==uid
async def run():
    g=a.group
    for k,bank in a.BANKS.items():
        assert len(bank)>=200,(k,len(bank))
        assert len({(q.prompt,q.answer,q.visual) for q in bank})==len(bank),k
        if not k.startswith("logo_"):
            for q in bank:
                if q.visual:Image.open(g.render_color(q.visual) if q.visual[0]=="color" else a.image_bytes(q.visual)).verify()
    assert {k:len(a.BANKS[k]) for k in ("letters","colors","scramble","whoami")}=={"letters":250,"colors":200,"scramble":228,"whoami":223}
    Image.open(g.banner()).verify()
    assert set(k for _,ks in g.CATEGORIES.values() for k in ks)|{"million"}==set(b.GAME_LABELS)
    print("PASS 23 games, 901 new questions, bank diversity, category coverage, visual rendering")
    b.game_record(I,'old-event',501,'old','quiz',19,True)
    await b.game_command(upd(I,501,text='/quiz'),ctx)
    s=g.SESSIONS[I];used=set()
    async def next_question(s):
        g.cancel(s)
        if g.SESSIONS.get(s["cid"]) is s:await g.show_question(s)
    async def answer(s,uid,correct=True,cid=I):
        n=s["options"].index(s["item"].answer)
        if not correct:n=next(i for i,v in enumerate(s["options"]) if v!=s["item"].answer)
        await b.callback(upd(cid,uid,f"ax:g:{s['token']}:{n}",s["mid"]),ctx)
    for idx in range(15):
        assert (s["item"].prompt,s["item"].answer) not in used
        used.add((s["item"].prompt,s["item"].answer))
        # Cross-group and stale clicks cannot claim a question. First valid
        # answer advances whether correct or wrong, and only it is scored.
        await answer(s,503,cid=E)
        assert score(503,E)==0
        uid=502 if idx%2==0 else 504
        old=score(uid)
        data=f"ax:g:{s['token']}:{s['options'].index(s['item'].answer)}";mid=s["mid"]
        await answer(s,uid,correct=(idx%2==1))
        assert score(uid)==old+(1 if idx%2==0 else 3)
        await b.callback(upd(I,501,data,mid),ctx)
        assert score(501)==19
        await next_question(s)
        await b.callback(upd(I,501,data,mid),ctx)
        assert score(501)==19
    assert I not in g.SESSIONS and score(504)==21 and score(502)==8
    a.ENTRY_LAST.clear()
    await a.start_round(upd(I,501),ctx,"quiz")
    assert (g.SESSIONS[I]["item"].prompt,g.SESSIONS[I]["item"].answer) not in used
    b.game_set_state(I,100,blocked=True);assert I not in g.SESSIONS
    b.game_set_state(I,100,blocked=False)
    await a.start_round(upd(E,501),ctx,"quiz");assert E not in g.SESSIONS
    for kind in ("letters","scramble","colors","whoami","image","speed","duel"):
        a.ENTRY_LAST.clear()
        await a.start_round(upd(I,501),ctx,kind);s=g.SESSIONS[I];item=s["item"]
        if item.kind=="text":
            await a.handle_text(upd(I,505,text="جواب: "+item.answer),ctx)
        elif item.kind=="typing":
            ctx.args=item.answer.split();await b.game_command(upd(I,505,text="/type "+item.answer),ctx)
        else:await answer(s,505)
        assert s["scores"][505]==3,(kind,s)
        if kind!="duel":
            await next_question(s);item=s["item"]
            if item.kind=="text":
                await a.handle_text(upd(I,507,text="جواب: إجابة خاطئة 999999"),ctx)
            elif item.kind=="typing":
                ctx.args=["wrong999"];await b.game_command(upd(I,507,text="/type wrong999"),ctx)
            else:await answer(s,507,False)
            assert s["scores"][507]==1 and s["phase"]=="between"
        if kind=="duel":
            for k in range(14):
                await next_question(s);await answer(s,506)
            assert I not in g.SESSIONS and score(506)==42
        else:g.drop(I)
    assert score(505)==21 and score(507)==6 and not fb.restrict
    print("PASS community first-answer scoring +3/+1, cumulative points, stale buttons, 15 rounds, text/visual/speed, persistent deck, central disable")
    a.ENTRY_LAST.clear();await a.start_round(upd(I,501),ctx,"quiz");s=g.SESSIONS[I]
    before=score(501);s["deadline"]=a.time.monotonic()-1
    await answer(s,501);assert score(501)==before
    await g.timeout(s);assert s["phase"]=="between" and score(501)==before
    g.drop(I)
    for kind in ("dice","football","basketball"):
        await a.start_round(upd(I,505),ctx,kind);s=g.SESSIONS[I]
        for uid in (501,502,503):
            await b.callback(upd(I,uid,f"ax:g:{s['token']}:roll",s["mid"]),ctx)
        assert len(s["rolls"])==3
        await b.callback(upd(I,501,f"ax:g:{s['token']}:roll",s["mid"]),ctx)
        assert len(s["rolls"])==3
        winner=max(s["rolls"],key=s["rolls"].get);old={u:score(u) for u in s["rolls"]}
        await g.native_finish(s)
        for u in old:assert score(u)==old[u]+(3 if u==winner else 1)
        await g.native_finish(s)
        for u in old:assert score(u)==old[u]+(3 if u==winner else 1)
    print("PASS communal native games")
    m=await start_match('chair',520,521);await accept(m,521)
    for i in range(1,14):
        await a.handle_text(upd(I,520,text=f'سؤال {i}'),ctx)
        assert m['phase']=='answer'
        await a.handle_text(upd(I,521,text='جواب: اختيار مناسب'),ctx)
    assert score(521)==3 and I not in a.MATCHES
    m=await start_match('chair',520,522);await accept(m,522)
    await a.handle_text(upd(I,520,text='سؤال 1'),ctx)
    await a.finish_chair(m,'timeout',True)
    assert fb.restrict[-1]['user_id']==522 and 895<(fb.restrict[-1]['until_date']-a.datetime.now(a.timezone.utc)).total_seconds()<=900
    m=await start_match('chair',520,523);await accept(m,523)
    await a.handle_text(upd(I,520,text='سؤال: ما أجمل فصل؟'),ctx)
    assert not m['safe_question']
    await a.handle_text(upd(I,523,text='رفض'),ctx)
    assert len(fb.restrict)==1 and score(522)==1 and score(523)==1
    print('PASS chair: challenger asks 13, target answers, +3 win/+1 loss, simulated 15-minute timer penalty, custom question exemption')
    m=await start_match('xo',530,531);await accept(m,531)
    await callback(m,531,'cell:8');assert m['slots'][8]==''
    for uid,cell in [(530,0),(531,3),(530,1),(531,4),(530,2)]:await callback(m,uid,f'cell:{cell}')
    assert score(530)==3 and score(531)==1 and I not in a.MATCHES
    m=await start_match('chess',540,541);await accept(m,541)
    assert len(a.board_markup(m).inline_keyboard)==9
    assert not await a.chess_move(m,chess.Move.from_uci('e2e5'))
    for u,move in [(540,'f2f3'),(541,'e7e5'),(540,'g2g4'),(541,'d8h4')]:
        assert await a.chess_move(m,chess.Move.from_uci(move))
    assert I not in a.MATCHES and score(541)==3 and score(540)==1
    m=await start_match('xo',532,533);await accept(m,533)
    for uid,cell in [(532,0),(533,1),(532,2),(533,4),(532,3),(533,5),(532,7),(533,6),(532,8)]:await callback(m,uid,f'cell:{cell}')
    assert score(532)==2 and score(533)==2 and I not in a.MATCHES
    m=await start_match('chess',540,541);await accept(m,541)
    b.game_set_state(I,100,blocked=True);assert I not in a.MATCHES and not b.game_enabled(I)
    b.game_set_state(I,100,blocked=False)
    print('PASS board: XO correct turns/winner, chess rejects illegal action, checkmate, central block cancels match, native games')
    # Titles and automatic virtual totals use legacy score events without resetting them.
    e=a.extra
    assert len(b.GAME_LABELS)==23 and len(a.BANKS["logos"])==1200
    assert all(len(a.BANKS["logo_"+k])==200 for k in a.logos.TITLES)
    assert "لاعب جديد" in e.title(0) and "مبتدئ" in e.title(50) and "إمبراطور" in e.title(10000)
    assert all(str(n) in e.ladder().replace(",","") for n,_ in e.TITLES)
    b.game_record(I,"titlelegacy",600,"لاعب تجريبي","quiz",49,False)
    b.game_record(I,"titlelevel",600,"لاعب تجريبي","quiz",1,True)
    assert e.total(I,600)==50 and "مبتدئ" in e.mytitle(I,600)
    b.game_record(I,"titlelevel",600,"لاعب تجريبي","quiz",1,True)
    assert e.total(I,600)==50
    u=upd(I,600,"ax:t:elite",777);await a.callback(u,ctx)
    assert e.BOARDS[I][0]==777 and "أفضل 10" in u.callback_query.edits[-1][0]
    assert len(b.game_scores(I))<=10
    u=upd(I,600,"ax:t:ladder",777);await a.callback(u,ctx)
    assert I not in e.BOARDS and "إمبراطور" in u.callback_query.edits[-1][0]
    # Test the logo category button via callback, then score a real visual question.
    u=upd(I,600,"ax:l:cars",778);await a.callback(u,ctx)
    s=g.SESSIONS[I];assert s["kind"]=="logo_cars"
    await answer(s,600)
    assert e.total(I,600)==53
    g.drop(I)
    # Safe chair withdrawal/refusal: target loses and receives individual 15-minute restriction.
    m=await start_match("chair",520,524);await accept(m,524)
    await a.handle_text(upd(I,520,text="سؤال 4"),ctx)
    await a.handle_text(upd(I,524,text="تجاوز"),ctx)
    assert fb.restrict[-1]["user_id"]==524 and I not in a.MATCHES and score(524)==1
    assert fb.restrict[-1]["permissions"].can_invite_users is True
    assert fb.restrict[-1]["permissions"].can_send_messages is False
    assert await b.release_arcade_mute(fb,I,524)
    assert fb.restrict[-1]["permissions"].can_send_messages is True
    assert not b.db.execute("SELECT 1 FROM tg_arcade_v4_mutes WHERE chat_id=? AND user_id=?",(I,524)).fetchone()
    # Snake: correct-owner actions only, reverse direction invalid, food immediately persisted.
    await a.start_round(upd(I,610),ctx,"snake")
    sn=e.SNAKES[(I,0)]
    sn["food"]=(4,4)
    data=f"ax:n:{sn['id']}:{sn['step']}:r"
    await b.callback(upd(I,611,data,sn["mid"]),ctx)
    assert sn["step"]==1 and e.total(I,611)==3
    await b.callback(upd(I,610,data,sn["mid"]),ctx)
    assert sn["step"]==1 and e.total(I,610)==0
    await b.callback(upd(I,610,f"ax:n:{sn['id']}:{sn['step']}:u",sn["mid"]),ctx)
    assert sn["step"]==2
    assert e.snake_move(sn,"d")=="reverse"
    sn["body"]=[(0,0),(0,1),(0,2)];sn["dir"]="u"
    data=f"ax:n:{sn['id']}:{sn['step']}:u"
    await b.callback(upd(I,612,data,sn["mid"]),ctx)
    assert score(612)==1 and (I,0) not in e.SNAKES
    await b.callback(upd(I,612,data,sn["mid"]),ctx)
    assert score(612)==1
    # Baloot: four distinct people, protected DM play, all cards legal, 8 tricks/32 cards.
    await a.start_round(upd(I,620),ctx,"baloot")
    m=e.BALLOTS[I]
    for k in (621,622,623):
        await b.callback(upd(I,k,e.baloot_key(m,"join"),m["mid"]),ctx)
    assert len(m["players"])==4 and len(set(m["players"]))==4 and m["phase"]=="bid"
    assert all(len(h)==5 for h in m["hands"])
    assert len(set(sum(m["hands"],[])+[m["upcard"]]+m["stock"]))==32
    seat=m["turn"];uid=m["players"][seat]
    await b.callback(upd(I,uid,e.baloot_key(m,"sun"),m["mid"]),ctx)
    assert m["phase"]=="play" and all(len(h)==8 for h in m["hands"])
    m["scores"]=[152,0]
    # Verify group cannot submit a private card.
    seat=m["turn"];uid=m["players"][seat];c=e.legal_cards(m["hands"][seat],m["trick"],seat,m["trump"])[0]
    data=e.baloot_key(m,"c"+str(c[0])+str(c[1]))
    await b.callback(upd(I,uid,data,m["mid"]),ctx)
    assert len(m["hands"][seat])==8
    for _ in range(32):
        seat=m["turn"];uid=m["players"][seat];c=e.legal_cards(m["hands"][seat],m["trick"],seat,m["trump"])[0]
        u=upd(uid,uid,e.baloot_key(m,"c"+str(c[0])+str(c[1])),999);u.effective_chat.type=ChatType.PRIVATE
        await b.callback(u,ctx)
    assert all(not h for h in m["hands"]) and sum(m["raw"])==130 and sum(m["tricks"])==8
    assert I not in e.BALLOTS and e.total(I,620)==3 and e.total(I,622)==3
    assert e.total(I,621)==e.total(I,623)==1
    # Pure rules regression, 50 deals for both contracts, scoring conservation.
    for variant in (None,0,1,2,3):
        for _ in range(10):
            mm={"dealer":0};e.deal_state(mm);e.finalize_contract(mm,1,variant)
            for j in range(32):
                seat=mm["turn"];legal=e.legal_cards(mm["hands"][seat],mm["trick"],seat,mm["trump"])
                assert legal
                result=e.play_card(mm,seat,legal[0])
            assert result=="hand" and sum(mm["tricks"])==8
            assert sum(mm["raw"])==(130 if variant is None else 162)
            assert sum(e.hand_score(mm))>= (26 if variant is None else 16)
    print("PASS titles, top 10, category quiz, protected game mute/unmute, snake, Baloot private play and 50 rule simulations")
    mod=a.moderation
    b.db.execute("INSERT INTO deputy_owners(user_id,added_by,added_at) VALUES(?,?,?)",(301,100,b.now()))
    b.db.execute("INSERT INTO deputy_owners(user_id,added_by,added_at) VALUES(?,?,?)",(302,100,b.now()))
    b.db.execute("INSERT INTO staff_capabilities VALUES(?,?,?,?,?)",(301,"members",I,100,b.now()))
    b.db.execute("INSERT OR REPLACE INTO external_group_capabilities(chat_id,capability,enabled,granted_at) VALUES(?,?,?,?)",(E,"members",1,b.now()))
    b.db.execute("INSERT INTO group_mutes VALUES(?,?,?,?)",(I,701,100,b.now()))
    b.db.execute("INSERT INTO group_mutes VALUES(?,?,?,?)",(E,701,201,b.now()))
    b.db.commit()
    fb.status[201]="creator"
    fb.status[701]="restricted"
    assert await mod.allowed(fb,100,I)
    assert await mod.allowed(fb,301,I)
    assert not await mod.allowed(fb,302,I)
    assert await mod.allowed(fb,201,E)
    assert not await mod.allowed(fb,201,I)
    assert not await mod.allowed(fb,100,E)
    assert not await mod.allowed(fb,701,I)
    text,mark=await mod.list_card(fb,I,0)
    assert "701" in text and "كتم إداري" in text and "عضو 701" in text
    await mod.release(fb,I,701,301)
    assert not b.db.execute("SELECT 1 FROM group_mutes WHERE chat_id=? AND user_id=701",(I,)).fetchone()
    assert b.db.execute("SELECT 1 FROM group_mutes WHERE chat_id=? AND user_id=701",(E,)).fetchone()
    u=upd(I,301,f"ax:mod:id:{I}",778);await b.callback(u,ctx)
    u=upd(I,301,text="ID",reply=NS(from_user=user(704)))
    assert await mod.handle_text(u,ctx) and fb.sent[-1][0]==301 and "704" in fb.sent[-1][1] and not u.effective_message.responses
    u=upd(I,100,text="/start");ctx.args=[]
    await b.start(u,ctx)
    launch=u.effective_message.responses[-1][1]["reply_markup"]
    assert not any(x.callback_data==f"ax:mod:id:{I}" for row in launch.inline_keyboard for x in row)
    assert any(x.callback_data=="gm:menu" for row in launch.inline_keyboard for x in row)
    assert {f"svc:open:{k}" for k in ("clock","calendar","morning","evening")} <= {x.callback_data for row in launch.inline_keyboard for x in row}
    ordinary=upd(E,709,text="/start");await b.start(ordinary,ctx)
    ext_markup=ordinary.effective_message.responses[-1][1]["reply_markup"]
    assert "svc:open:calendar" in {x.callback_data for row in ext_markup.inline_keyboard for x in row}
    await b.ArabicTextCommand(upd(I,709,text="الوقت"),ctx)
    assert any(isinstance(x,tuple) and x[0]==I and "الساعة الرقمية" in x[1] for x in fb.sent)
    await b.ArabicTextCommand(upd(E,709,text="التاريخ"),ctx)
    assert any(isinstance(x,tuple) and x[0]==E and "الساعة الرقمية" in x[1] for x in fb.sent)
    print("PASS scoped mute list, names, release from one group, reply ID, deputy grants, external isolation, start menu and public services")
    # Expired automatic protection mutes: don't write to Telegram if already
    # expired, preserve overlapping manual/game mutes, and retain failed releases.
    due="2026-01-01T00:00:00+00:00"
    for uid in (801,802,803,804,805,806,807,808):
        b.db.execute("INSERT INTO automatic_mutes(chat_id,user_id,muted_until,reason,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
            (I,uid,due,"test","active",b.now(),b.now()))
    b.db.execute("INSERT INTO group_mutes VALUES(?,?,?,?)",(I,803,100,b.now()))
    b.db.execute("INSERT INTO tg_arcade_v4_mutes VALUES(?,?,?,?)",(I,804,int(a.time.time())+900,"chair"))
    b.db.commit()
    for uid,status in ((801,"member"),(802,"left"),(803,"restricted"),(804,"restricted"),(805,"restricted"),(806,"kicked"),(807,"restricted")):fb.status[uid]=status
    before=len(fb.restrict)
    for uid,expected in ((801,"already_expired"),(802,"already_expired"),(803,"other_mute"),(804,"other_mute"),(806,"already_expired")):
        assert await b.automatic_unmute_due(fb,I,uid,due,"")==expected
    assert len(fb.restrict)==before
    assert b.db.execute("SELECT 1 FROM group_mutes WHERE chat_id=? AND user_id=803",(I,)).fetchone()
    assert b.db.execute("SELECT 1 FROM tg_arcade_v4_mutes WHERE chat_id=? AND user_id=804",(I,)).fetchone()
    assert await b.automatic_unmute_due(fb,I,805,due,"")=="restored"
    assert len(fb.restrict)==before+1 and fb.restrict[-1]["user_id"]==805
    class RefusedBot(Fake):
        async def restrict_chat_member(self,*args,**kwargs):return False
    refused=RefusedBot();refused.status[807]="restricted"
    try:await b.automatic_unmute_due(refused,I,807,due,"")
    except RuntimeError:pass
    else:raise AssertionError("Telegram refusal must not clear mute")
    assert b.db.execute("SELECT status FROM automatic_mutes WHERE chat_id=? AND user_id=807",(I,)).fetchone()[0]=="active"
    class NewRestriction(Fake):
        async def get_chat_member(self,chat_id,user_id):
            return NS(status="restricted",can_send_messages=False,until_date=a.datetime.now(a.timezone.utc)+a.timedelta(days=1))
    new_mute=NewRestriction()
    assert await b.automatic_unmute_due(new_mute,I,808,due,"")=="other_mute"
    assert not new_mute.restrict
    print("PASS automatic unmute: expired and departed accounts, overlapping manual/game mutes, confirmed recovery, retry on Telegram refusal")
    # Million: anyone in an enabled group may launch; visible as its own button.
    mil=a.million
    assert any(x.callback_data=="gm:play:million" for row in g.menu().inline_keyboard for x in row)
    launch=upd(I,901,text="/start");ctx.args=[]
    await b.start(launch,ctx)
    assert any(x.callback_data=="gm:play:million" for row in launch.effective_message.responses[-1][1]["reply_markup"].inline_keyboard for x in row)
    assert [len(level) for level in mil.LOOKUP]==[200]*5
    assert len({item.prompt for level in mil.LOOKUP for item in level.values()})==1000
    for level in mil.LOOKUP:
        assert all(len(set([item.answer,*item.wrong]))==4 for item in level.values())
    for r in range(1,16):Image.open(mil.art("question",r)).verify()
    Image.open(mil.art("winner",15)).verify()
    a.ENTRY_LAST.clear()
    await b.game_command(upd(I,901,text="/million"),ctx)
    state=mil.SESSIONS[I]
    assert state["phase"]=="lobby" and not state["players"]
    async def mclick(uid,act,cid=I,stamp=None,mid=None):
        q=upd(cid,uid,f"ax:mil:{stamp or state['stamp']}:{act}",mid or state["mid"])
        await b.callback(q,ctx);return q
    # Mismatch group can't join, consent is explicit and not shared.
    await mclick(907,"join",cid=E)
    assert not state["players"]
    for uid in (901,902,903,904,905):await mclick(uid,"join")
    assert len(state["players"])==5
    await mclick(905,"decline");assert 905 not in state["players"]
    await mclick(901,"begin");assert state["phase"]=="open"
    assert state["deadline"]-a.time.monotonic()<=15
    used=set()
    for r in range(1,16):
        assert state["round"]==r and state["phase"]=="open"
        k=state["item"].prompt;assert k not in used;used.add(k)
        right=str(state["correct"]);wrong=str((state["correct"]+1)%4)
        if r==1:
            # Spectator can submit real audience vote; lifelines private and one-use.
            await mclick(908,right);assert 908 in state["audience"] and 908 not in state["players"]
            await mclick(901,"half");assert state["players"][901]["half"]
            await mclick(901,"audience");assert state["players"][901]["audience"]
            await mclick(903,wrong);await mclick(903,right)
            assert state["answers"][903]==int(wrong)
            await mclick(901,right);await mclick(902,right)
            # 904 never answers; deadline eliminates the player.
            await mil.resolve(state)
            assert state["players"][903]["status"]=="eliminated" and state["players"][904]["status"]=="eliminated"
        else:
            await mclick(901,right);await mclick(901,wrong);await mclick(902,right)
        if r==3:
            assert state["players"][901]["provisional"]==50000
        if r<15:
            assert state["phase"]=="between"
            mil.cancel_timer(state);await mil.show(state)
    assert I not in mil.SESSIONS
    assert state["players"][901]["earned"]==1000000 and state["players"][902]["earned"]==1000000
    assert state["players"][903]["earned"]==0 and state["players"][904]["earned"]==0
    assert a.extra.total(I,901)==75 and a.extra.total(I,902)==15
    assert "مليونير الألعاب" in a.extra.mytitle(I,901)
    assert "1,000,000" in mil.scoreboard(I,"all") and "1,000,000" in mil.scoreboard(I,"mine",901)
    assert mil.scoreboard(E,"mine",901).startswith("💰 رصيدك: 0")
    assert any(isinstance(m,tuple) and "فوز بالمليون" in m[1] for m in fb.sent)
    # New session does not reuse any previous question; expiry even before callback
    # arrival is enforced and central disable cancels provisional balance.
    a.ENTRY_LAST.clear();await b.game_start_round(upd(I,901),ctx,"million")
    state=mil.SESSIONS[I];await mclick(901,"join");await mclick(901,"begin")
    assert state["item"].prompt not in used
    state["deadline"]=a.time.monotonic()-0.01
    await mclick(901,str(state["correct"]));assert not state["answers"]
    await mil.resolve(state);assert I not in mil.SESSIONS
    assert "1,000,000" in mil.scoreboard(I,"mine",901)
    a.ENTRY_LAST.clear();await b.game_start_round(upd(I,901),ctx,"million")
    state=mil.SESSIONS[I];await mclick(901,"join")
    b.game_set_state(I,100,blocked=True);assert I not in mil.SESSIONS
    b.game_set_state(I,100,blocked=False)
    # All 200 questions in a level are unique across draws, per group.
    seen=set()
    for j in range(200):
        key,_=mil.draw(-100888,0);assert key not in seen;seen.add(key)
    assert len(seen)==200
    assert b.db.execute("SELECT cycle FROM tg_million_decks WHERE chat_id=? AND level=0",(-100888,)).fetchone()[0]==1
    mil.draw(-100888,0)
    assert b.db.execute("SELECT cycle FROM tg_million_decks WHERE chat_id=? AND level=0",(-100888,)).fetchone()[0]==2
    print("PASS Million: visible to ordinary member, 1000 questions/5 stages, consent, 15s deadline, one answer, lifelines, elimination, two winners, saved cash/points/title, group and deck isolation")
    # Stop is creator-only, independent of rotating question/turn tokens.
    # Even the bot owner cannot use another member's stop button; central
    # game management is still separately authorized.
    stopper=930;other_uid=931
    a.ENTRY_LAST.clear();await a.start_round(upd(I,stopper),ctx,"quiz")
    s=g.SESSIONS[I];stop_data=g.stop_key(s);old_mid=s["mid"]
    for uid in (other_uid,100):
        u=upd(I,uid,stop_data,old_mid);await b.callback(u,ctx)
        assert I in g.SESSIONS and "بدأها فقط" in u.callback_query.answers[-1][0][0]
    await answer(s,other_uid);assert score(other_uid)==3
    assert s["phase"]=="between";await next_question(s)
    assert g.stop_key(s)==stop_data and s["mid"]!=old_mid
    # Even if Telegram's callback answer has expired, stopping still completes.
    async def expired(*args,**kwargs):raise RuntimeError("Query is too old")
    u=upd(I,stopper,stop_data,old_mid);u.callback_query.answer=expired
    await b.callback(u,ctx)
    assert I not in g.SESSIONS and I not in g.TIMERS and score(other_uid)==3
    a.ENTRY_LAST.clear();await a.start_round(upd(I,stopper),ctx,"quiz")
    fresh=g.SESSIONS[I]
    await b.callback(upd(I,stopper,stop_data,old_mid),ctx)
    assert g.SESSIONS[I] is fresh
    await b.callback(upd(I,stopper,g.stop_key(fresh),fresh["mid"]),ctx)
    for kind in ("riddle","math","guess","whoami","letters","scramble","colors","image","speed","poetry","duel","challenge","dice","football","basketball"):
        a.ENTRY_LAST.clear();await a.start_round(upd(I,stopper),ctx,kind)
        s=g.SESSIONS[I];data=g.stop_key(s)
        await b.callback(upd(I,100,data,s["mid"]),ctx);assert I in g.SESSIONS
        await b.callback(upd(I,stopper,data,s["mid"]),ctx);assert I not in g.SESSIONS
    # XO, chess and chair: separate manual stop from scored forfeit/refusal.
    for kind in ("xo","chess","chair"):
        m=await start_match(kind,stopper,other_uid if kind=="chair" else None)
        await accept(m,other_uid)
        if kind=="chair":await a.handle_text(upd(I,stopper,text="سؤال 1"),ctx)
        old=(score(stopper),score(other_uid));mute_count=len(fb.restrict)
        await callback(m,100,"stop");await callback(m,other_uid,"stop")
        assert I in a.MATCHES
        await callback(m,stopper,"stop")
        assert I not in a.MATCHES and I not in a.MATCH_TIMERS
        assert (score(stopper),score(other_uid))==old and len(fb.restrict)==mute_count
    m=await start_match("xo",stopper,other_uid);await accept(m,other_uid)
    old=(score(stopper),score(other_uid));await callback(m,other_uid,"resign")
    assert I not in a.MATCHES and (score(stopper),score(other_uid))==(old[0]+3,old[1]+1)
    a.ENTRY_LAST.clear();await a.start_round(upd(I,stopper),ctx,"snake")
    sn=e.SNAKES[(I,0)];data=f"ax:n:{sn['id']}:stop:end";sn["food"]=(4,4)
    await b.callback(upd(I,other_uid,f"ax:n:{sn['id']}:{sn['step']}:r",sn["mid"]),ctx)
    saved=score(other_uid);assert sn["step"]==1
    await b.callback(upd(I,100,data,sn["mid"]),ctx);assert (I,0) in e.SNAKES
    await b.callback(upd(I,stopper,data,sn["mid"]),ctx)
    assert (I,0) not in e.SNAKES and score(other_uid)==saved
    a.ENTRY_LAST.clear();await a.start_round(upd(I,stopper),ctx,"baloot")
    m=e.BALLOTS[I];data=e.baloot_key(m,"stop")
    for i in (other_uid,932,933):await b.callback(upd(I,i,e.baloot_key(m,"join"),m["mid"]),ctx)
    assert m["phase"]=="bid" and data==e.baloot_key(m,"stop")
    await b.callback(upd(I,other_uid,e.baloot_key(m,"quit"),m["mid"]),ctx)
    await b.callback(upd(I,100,data,m["mid"]),ctx)
    assert I in e.BALLOTS
    await b.callback(upd(I,stopper,data,m["mid"]),ctx)
    assert I not in e.BALLOTS and m["id"] not in e.BALLOT_IDS and I not in e.BALLOT_TIMERS
    a.ENTRY_LAST.clear();await a.start_round(upd(I,stopper),ctx,"million")
    state=mil.SESSIONS[I];data=mil.cb(state,"stop");lobby_mid=state["mid"]
    await b.callback(upd(I,100,data,lobby_mid),ctx);assert I in mil.SESSIONS
    await mclick(other_uid,"join");await mclick(stopper,"begin")
    await mclick(other_uid,str(state["correct"]));await mil.resolve(state)
    saved=score(other_uid)
    assert state["phase"]=="between" and mil.cb(state,"stop")==data
    await b.callback(upd(I,other_uid,data,lobby_mid),ctx);assert I in mil.SESSIONS
    mil.cancel_timer(state);await mil.show(state)
    assert state["phase"]=="open" and state["mid"]!=lobby_mid
    await b.callback(upd(I,stopper,data,lobby_mid),ctx)
    assert I not in mil.SESSIONS and I not in mil.TIMERS and score(other_uid)==saved
    assert b.db.execute("SELECT status FROM tg_million_games WHERE chat_id=? AND session=?",(I,state["id"])).fetchone()[0]=="cancelled"
    print("PASS creator-only stop across group questions, native games, XO, chess, chair, Snake, Baloot and Million; stale callback, saved scores, no revived timer")
    assert b.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok' 
asyncio.run(run())
def fake_poll(self,**kwargs):
    commands={c for group in self.handlers.values() for h in group if isinstance(h,CommandHandler) for c in h.commands}
    assert set(b.GAME_LABELS)|set(b.member_services.COMMANDS)|{'games','top','mypoints','type','start','panel','help','warn','ban','autoreplies','settings'} <= commands
    assert any(h.callback==a.handle_text for h in self.handlers[5])
    print('PASS full Telegram application with existing and new handlers')
Application.run_polling=fake_poll;b.start_health_server=lambda:None;b.main()
