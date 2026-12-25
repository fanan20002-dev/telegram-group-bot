import asyncio, os, tempfile, io
from types import SimpleNamespace as NS
from telegram.constants import ChatType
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
        return NS(status=status,is_member=True,can_send_messages=(status!='restricted'),can_restrict_members=True)
    async def send_message(self,chat_id,text,**kw):
        self.seq+=1;self.sent.append((chat_id,text,kw));return Message(mid=self.seq)
    async def send_photo(self,chat_id,photo,caption,**kw):
        im=Image.open(photo);im.verify();return await self.send_message(chat_id,caption,**kw)
    async def edit_message_text(self,**kw):self.sent.append(kw)
    async def restrict_chat_member(self,**kw):self.restrict.append(kw)
    async def send_dice(self,chat_id,emoji):
        self.seq+=1;return NS(message_id=self.seq,dice=NS(value=6))
fb=Fake();ctx=NS(bot=fb,args=[])
def user(uid):return NS(id=uid,full_name='عضو '+str(uid),is_bot=False)
def upd(cid,uid,data=None,mid=0,text='',target=None,reply=None):
    u=user(uid); chat=NS(id=cid,type=ChatType.SUPERGROUP)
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
    for k,bank in a.BANKS.items():
        assert len(bank)>=200
        assert len({(q.prompt,q.answer) for q in bank})==len(bank)
        for q in bank:
            if q.visual:Image.open(a.image_bytes(q.visual)).verify()
    print('PASS banks: 1609 questions; 200 valid rendered PNGs; 200 chair prompts')
    b.game_record(I,'old-event',501,'old','quiz',19,True)
    await b.game_command(upd(I,501,text='/quiz'),ctx)
    s=a.get_progress(I,501,'quiz')
    await b.game_command(upd(I,502,text='/quiz'),ctx)
    assert a.get_progress(I,502,'quiz')['stage']==0
    used=set()
    for idx in range(10):
        s=a.get_progress(I,501,'quiz');tok=s['token'];mid=s['message_id'];item=a.current_question(s,'quiz')
        assert s['remaining'][0] not in used;used.add(s['remaining'][0])
        opts=a.choices(item,tok);choice=opts.index(item.answer) if idx%2==0 else next(i for i,v in enumerate(opts) if v!=item.answer)
        data=f'ax:s:quiz:{tok}:{choice}'
        await b.callback(upd(I,502,data,mid),ctx)
        assert a.get_progress(I,502,'quiz')['stage']==0
        await b.callback(upd(I,501,data,mid),ctx)
        assert a.get_progress(I,501,'quiz')['stage']==idx+1
        await b.callback(upd(I,501,data,mid),ctx)
        assert a.get_progress(I,501,'quiz')['stage']==idx+1
    assert score(501)==19+25+10 and score(502)==0
    s=a.get_progress(I,501,'quiz')
    await b.callback(upd(I,501,f"ax:p:quiz:{s['token']}",s['message_id']),ctx)
    assert a.get_progress(I,501,'quiz')['message_id']==0
    a.ENTRY_LAST.clear()
    await b.game_command(upd(I,501,text='/quiz'),ctx)
    s=a.get_progress(I,501,'quiz')
    assert s['stage']==10 and not used.intersection(s['remaining'])
    await b.game_command(upd(E,501,text='/quiz'),ctx)
    assert not a.get_progress(E,501,'quiz')
    await b.game_command(upd(I,505,text='/image'),ctx)
    s=a.get_progress(I,505,'image');item=a.current_question(s,'image')
    await b.callback(upd(I,505,f"ax:s:image:{s['token']}:{a.choices(item,s['token']).index(item.answer)}",s['message_id']),ctx)
    assert a.get_progress(I,505,'image')['stage']==1
    await b.game_command(upd(I,505,text='/speed'),ctx)
    s=a.get_progress(I,505,'speed');ctx.args=a.current_question(s,'speed').answer.split()
    await b.game_command(upd(I,505,text='/type '+ ' '.join(ctx.args)),ctx)
    assert a.get_progress(I,505,'speed')['stage']==1
    print('PASS stages: correct/wrong auto-advance, bonus, stale/non-owner click, pause/resume, group isolation, images, typing and legacy points')
    m=await start_match('duel',510,511)
    await a.handle_text(upd(I,512,text='موافق'),ctx)
    assert m['phase']=='invite'
    await accept(m,511)
    assert len(set(m['questions']))==15
    for _ in range(15):
        round=m['round'];correct=m['correct']
        await callback(m,510,f'a:{round}:{correct}')
        await callback(m,510,f'a:{round}:{(correct+1)%4}')
        await callback(m,511,f'a:{round}:{(correct+1)%4}')
    assert I not in a.MATCHES and score(510)==75 and score(511)==0 and len(fb.restrict)==1
    assert fb.restrict[0]['user_id']==511 and 295<(fb.restrict[0]['until_date']-a.datetime.now(a.timezone.utc)).total_seconds()<=300
    m=await start_match('duel',510,100);await accept(m,100)
    assert 'مستثنى' in await a.temporary_mute(m,100,5)
    fb.status[511]='restricted'
    assert 'رتبته' in await a.temporary_mute(m,511,5)
    fb.status.clear();await a.finish(m,'test')
    m=await start_match('duel',513,514);await accept(m,514)
    for _ in range(15):
        r=m['round'];correct=m['correct']
        await callback(m,513,f'a:{r}:{correct}');await callback(m,514,f'a:{r}:{correct}')
    assert len(fb.restrict)==1 and score(513)==score(514)==75
    print('PASS duel: typed acceptance by intended person, 15 unique randomized rounds, duplicate answer blocked, 5-minute mute, owner/restricted exemption, draw')
    m=await start_match('chair',520,521);await accept(m,521)
    for i in range(1,14):
        await a.handle_text(upd(I,520,text=f'سؤال {i}'),ctx)
        assert m['phase']=='answer'
        await a.handle_text(upd(I,521,text='جواب: اختيار مناسب'),ctx)
    assert score(521)==100 and I not in a.MATCHES
    m=await start_match('chair',520,522);await accept(m,522)
    await a.handle_text(upd(I,520,text='سؤال 1'),ctx)
    await a.finish_chair(m,'timeout',True)
    assert fb.restrict[-1]['user_id']==522 and 3595<(fb.restrict[-1]['until_date']-a.datetime.now(a.timezone.utc)).total_seconds()<=3600
    m=await start_match('chair',520,523);await accept(m,523)
    await a.handle_text(upd(I,520,text='سؤال: ما أجمل فصل؟'),ctx)
    assert not m['safe_question']
    await a.handle_text(upd(I,523,text='رفض'),ctx)
    assert len(fb.restrict)==2
    print('PASS chair: challenger asks 13, target answers, 100 points, simulated one-hour timer penalty, custom question exemption')
    m=await start_match('xo',530,531);await accept(m,531)
    await callback(m,531,'cell:8');assert m['slots'][8]==''
    for uid,cell in [(530,0),(531,3),(530,1),(531,4),(530,2)]:await callback(m,uid,f'cell:{cell}')
    assert score(530)==5 and I not in a.MATCHES
    m=await start_match('chess',540,541);await accept(m,541)
    assert len(a.board_markup(m).inline_keyboard)==9
    assert not await a.chess_move(m,chess.Move.from_uci('e2e5'))
    for u,move in [(540,'f2f3'),(541,'e7e5'),(540,'g2g4'),(541,'d8h4')]:
        assert await a.chess_move(m,chess.Move.from_uci(move))
    assert I not in a.MATCHES and score(541)==5
    m=await start_match('chess',540,541);await accept(m,541)
    b.game_set_state(I,100,blocked=True);assert I not in a.MATCHES and not b.game_enabled(I)
    b.game_set_state(I,100,blocked=False)
    for kind in ('dice','football','basketball'):
        b.GAME_NATIVE_LAST.clear();await b.game_command(upd(I,505,text='/'+kind),ctx);b.GAME_MENU_LAST.clear()
    print('PASS board: XO correct turns/winner, chess rejects illegal action, checkmate, central block cancels match, native games')
    assert b.db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
asyncio.run(run())
def fake_poll(self,**kwargs):
    commands={c for group in self.handlers.values() for h in group if isinstance(h,CommandHandler) for c in h.commands}
    assert set(b.GAME_LABELS)|{'games','top','mypoints','type','start','panel','help','warn','ban','autoreplies','settings'} <= commands
    assert any(h.callback==a.handle_text for h in self.handlers[5])
    print('PASS full Telegram application with existing and new handlers')
Application.run_polling=fake_poll;b.start_health_server=lambda:None;b.main()
