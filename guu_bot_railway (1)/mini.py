import hashlib,hmac,json,time,os,io
from urllib.parse import parse_qsl
from aiohttp import web
import bot as b

async def start_web(bot):
    app=web.Application(client_max_size=6*1024**2)
    @web.middleware
    async def auth(req, handler):
        if not req.path.startswith('/api/'): return await handler(req)
        try:
            d=dict(parse_qsl(req.headers.get('X-Telegram-Init-Data',''),strict_parsing=True)); sig=d.pop('hash'); secret=hmac.digest(b'WebAppData',b.TOKEN.encode(),'sha256'); check='\n'.join(f'{k}={v}' for k,v in sorted(d.items())); assert hmac.compare_digest(sig,hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()); assert 0<=time.time()-int(d['auth_date'])<86400; req['user']=json.loads(d['user']); req['uid']=int(req['user']['id'])
        except Exception: raise web.HTTPUnauthorized(text='Откройте приложение через Telegram')
        u=await b.get_user(req['uid'])
        if u and u['banned']: raise web.HTTPForbidden(text='Анкета заблокирована')
        return await handler(req)
    app.middlewares.append(auth)
    def public(u):
        return {k:u[k] for k in ('id','name','age','course','institute','goal','interests','about','active')} if u else None
    async def me(r): return web.json_response(public(await b.get_user(r['uid'])))
    async def save(r):
        p=await r.post(); uid=r['uid']; old=await b.get_user(uid); vals=[]
        for k,lo,hi in [('name',2,30),('institute',2,80),('interests',2,150),('about',2,300)]:
            v=str(p.get(k,'')).strip()
            if not lo<=len(v)<=hi or b.is_bad(v): raise web.HTTPBadRequest(text='Проверьте поле '+k)
            vals.append(v)
        try: age=int(p.get('age',''))
        except ValueError: raise web.HTTPBadRequest(text='Возраст')
        if not 18<=age<=60 or p.get('course') not in b.COURSES or p.get('goal') not in b.GOALS: raise web.HTTPBadRequest(text='Проверьте возраст (18–60), курс и цель')
        photo=old['photo'] if old else None
        if isinstance(p.get('photo'),web.FileField):
            from aiogram.types import BufferedInputFile
            f=p['photo']; data=f.file.read(); msg=await bot.send_photo(uid,BufferedInputFile(data,filename='profile.jpg'),caption='Фото анкеты обновлено'); photo=msg.photo[-1].file_id
        if not photo: raise web.HTTPBadRequest(text='Добавьте фото')
        await b.run('''INSERT INTO users(id,username,name,age,course,institute,goal,interests,about,photo,active,banned,created) VALUES(?,?,?,?,?,?,?,?,?,?,1,0,?) ON CONFLICT(id) DO UPDATE SET username=excluded.username,name=excluded.name,age=excluded.age,course=excluded.course,institute=excluded.institute,goal=excluded.goal,interests=excluded.interests,about=excluded.about,photo=excluded.photo''',uid,r['user'].get('username'),vals[0],age,p['course'],vals[1],p['goal'],vals[2],vals[3],photo,int(time.time()))
        return await me(r)
    async def eligible(r):
        u=await b.get_user(r['uid'])
        if not u or u['age']<18: raise web.HTTPForbidden(text='Нужна анкета 18+')
        return u
    async def feed(r):
        u=await eligible(r); uid=r['uid']; n=await b.one('SELECT COUNT(*) c FROM reactions WHERE from_id=? AND created>?',uid,int(time.time())-86400)
        if n['c']>=b.DAILY_REACTION_LIMIT: return web.json_response(None)
        v=await b.one('''SELECT * FROM users WHERE active=1 AND banned=0 AND age>=18 AND id!=? AND id NOT IN (SELECT to_id FROM reactions WHERE from_id=?) AND id NOT IN (SELECT from_id FROM reports WHERE to_id=?) ORDER BY (goal=? OR goal='any' OR ?='any') DESC,RANDOM() LIMIT 1''',uid,uid,uid,u['goal'],u['goal']); return web.json_response(public(v))
    async def react(r):
        await eligible(r); uid=r['uid']; p=await r.json(); tid=p.get('id'); action=p.get('action'); other=await b.get_user(tid) if isinstance(tid,int) else None
        if not other or tid==uid or other['banned'] or not other['active'] or other['age']<18 or action not in ('like','skip','report'): raise web.HTTPBadRequest()
        n=await b.one('SELECT COUNT(*) c FROM reactions WHERE from_id=? AND created>?',uid,int(time.time())-86400)
        if n['c']>=b.DAILY_REACTION_LIMIT: raise web.HTTPTooManyRequests()
        await b.run('INSERT OR IGNORE INTO reactions VALUES(?,?,?,?)',uid,tid,int(action=='like'),int(time.time()))
        if action=='report':
            await b.run('INSERT OR IGNORE INTO reports VALUES(?,?,?)',uid,tid,int(time.time())); n=await b.one('SELECT COUNT(*) c FROM reports WHERE to_id=?',tid)
            if n['c']>=b.REPORTS_TO_BAN: await b.run('UPDATE users SET banned=1 WHERE id=?',tid)
        match=action=='like' and bool(await b.one('SELECT 1 FROM reactions a JOIN reactions z ON a.from_id=z.to_id AND a.to_id=z.from_id WHERE a.from_id=? AND a.to_id=? AND a.value=1 AND z.value=1',uid,tid)); return web.json_response({'match':match})
    async def matches(r):
        await eligible(r); uid=r['uid']; rows=await b.db.execute_fetchall('''SELECT u.* FROM users u JOIN reactions a ON a.to_id=u.id JOIN reactions z ON z.from_id=u.id AND z.to_id=a.from_id WHERE a.from_id=? AND a.value=1 AND z.value=1 AND u.banned=0 AND u.active=1 AND u.age>=18 AND NOT EXISTS(SELECT 1 FROM reports WHERE (from_id=? AND to_id=u.id) OR (from_id=u.id AND to_id=?))''', (uid,uid,uid)); return web.json_response([dict(public(u),username=u['username']) for u in rows])
    async def toggle(r):
        await eligible(r); await b.run('UPDATE users SET active=1-active WHERE id=?',r['uid']); return await me(r)
    async def photo(r):
        uid=r['uid']; tid=int(r.match_info['id']); u=await b.get_user(tid)
        if not u or (tid!=uid and (not u['active'] or u['banned'] or u['age']<18)): raise web.HTTPNotFound()
        if tid!=uid: await eligible(r)
        f=await bot.get_file(u['photo']); buf=io.BytesIO(); await bot.download_file(f.file_path,buf); return web.Response(body=buf.getvalue(),content_type='image/jpeg',headers={'Cache-Control':'private, no-store'})
    for method,path,fn in [('GET','me',me),('POST','me',save),('GET','feed',feed),('POST','react',react),('GET','matches',matches),('POST','toggle',toggle),('GET','photo/{id}',photo)]: app.router.add_route(method,'/api/'+path,fn)
    async def index(r): return web.FileResponse(os.path.join(os.path.dirname(__file__),'web/index.html'))
    app.router.add_get('/',index); runner=web.AppRunner(app); await runner.setup(); await web.TCPSite(runner,'0.0.0.0',int(os.getenv('PORT') or os.getenv('WEB_PORT','8080'))).start(); return runner
