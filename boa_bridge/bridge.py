"""Discord bridge, scoped to one explicitly configured guild and dedicated bot.
Writes are separately authorized and allowlisted; no raw proxy or destructive routes.
No external libraries. No token, message, or request-header logging.
"""
import base64
import hashlib
import datetime as dt
import hmac
import json
import os
import re
import time
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API = 'https://discord.com/api/v10'
SNOWFLAKE = re.compile(r'^\d{17,20}$')
INVITE = re.compile(r'^[A-Za-z0-9_-]{2,64}$')

class BridgeError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message

class DiscordRead:
    def __init__(self, token, guild_id='', invite='', guild_name='BONES OF ADAM', fetch=None):
        self.token, self.guild_id, self.invite, self.guild_name = token, guild_id, invite, guild_name
        self.fetch = fetch or self._fetch
        if not (guild_id and SNOWFLAKE.fullmatch(guild_id)) and not (invite and INVITE.fullmatch(invite)):
            raise ValueError('Set BOA_GUILD_ID or BOA_INVITE_CODE')

    def _fetch(self, path, query=None, auth=True, method="GET", payload=None):
        url = API + path + ('?' + urllib.parse.urlencode(query) if query else '')
        headers = {'User-Agent':'BOAReadBridge/1.0','Accept':'application/json'}
        if auth: headers['Authorization'] = 'Bot ' + self.token
        if payload is not None: headers['Content-Type']='application/json'
        req = urllib.request.Request(url, headers=headers, method=method, data=json.dumps(payload).encode() if payload is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=12) as result:
                return None if result.status == 204 else json.load(result)
        except urllib.error.HTTPError as e:
            if e.code in (401,403): raise BridgeError(403, 'Discord bot lacks access or requested privileged intent') from None
            if e.code == 400: raise BridgeError(400, 'Discord rejected request parameters') from None
            if e.code == 404: raise BridgeError(404, 'Discord resource not found') from None
            if e.code == 429: raise BridgeError(429, 'Discord rate limited this request; retry later') from None
            raise BridgeError(503, 'Discord API request failed') from None
        except (urllib.error.URLError, TimeoutError, ValueError):
            raise BridgeError(503, 'Discord API unavailable') from None

    def post_new_year_png(self, cid, payload, png):
        # Only called by the exact, hash-verified holiday announcement route.
        boundary='boa-'+os.urandom(18).hex()
        head=('--'+boundary+'\r\nContent-Disposition: form-data; name="payload_json"\r\nContent-Type: application/json\r\n\r\n').encode()
        part=('\r\n--'+boundary+'\r\nContent-Disposition: form-data; name="files[0]"; filename="BOA-2027.png"\r\nContent-Type: image/png\r\n\r\n').encode()
        body=head+json.dumps(payload,ensure_ascii=False).encode()+part+png+('\r\n--'+boundary+'--\r\n').encode()
        req=urllib.request.Request(API+'/channels/'+cid+'/messages',data=body,headers={'Authorization':'Bot '+self.token,'User-Agent':'BOAReadBridge/1.0','Content-Type':'multipart/form-data; boundary='+boundary},method='POST')
        try:
            with urllib.request.urlopen(req,timeout=25) as result:return json.load(result)
        except urllib.error.HTTPError as e:
            if e.code==429:raise BridgeError(429,'Discord rate limited this request; retry later') from None
            raise BridgeError(503,'Discord upload failed; verify before retrying') from None
        except (urllib.error.URLError,TimeoutError,ValueError):raise BridgeError(503,'Discord upload outcome uncertain; verify before retrying') from None

    def guild(self):
        gid = self.guild_id
        if not gid:
            info = self.fetch('/invites/'+self.invite, {'with_counts':'true'}, False)
            item = info.get('guild') or {}
            if item.get('name','').casefold() != self.guild_name.casefold():
                raise BridgeError(403, 'Invite does not match configured server')
            gid = str(item.get('id',''))
            if not SNOWFLAKE.fullmatch(gid): raise BridgeError(403, 'No valid scoped guild')
        g = self.fetch('/guilds/'+gid, {'with_counts':'true'})
        if str(g.get('id','')) != gid or g.get('name','').casefold() != self.guild_name.casefold():
            raise BridgeError(403, 'Guild identity mismatch')
        self.guild_id = gid
        return g

    def roles(self,g):
        return [{'id':r['id'],'name':r['name'],'position':r.get('position')} for r in self.fetch('/guilds/'+g['id']+'/roles')]

    def channels(self,g):
        return [{'id':c['id'],'name':c.get('name'),'type':c['type'],'parent_id':c.get('parent_id'),'position':c.get('position')} for c in self.fetch('/guilds/'+g['id']+'/channels')]

    def member_roles(self,g,role_ids):
        allowed={r['id'] for r in self.roles(g)}
        if not role_ids or len(role_ids)>20 or not set(role_ids)<=allowed: raise BridgeError(400,'Use up to 20 existing scoped role IDs')
        # Bounded pagination, fails closed rather than returning an understated count.
        found={rid:[] for rid in role_ids}; after='0'; pages=0
        while True:
            data=self.fetch('/guilds/'+g['id']+'/members',{'limit':1000,'after':after}); pages+=1
            for m in data:
                u=m.get('user',{}); uid=u.get('id')
                if not uid or u.get('bot'): continue
                for role in set(m.get('roles',()))&set(role_ids):
                    found[role].append({'id':uid,'username':u.get('username'),'nick':m.get('nick')})
            if len(data)<1000: return found
            if pages>=20: raise BridgeError(503,'Member snapshot exceeds safe pagination limit')
            new_after=data[-1].get('user',{}).get('id')
            if not new_after or new_after==after: raise BridgeError(503,'Member pagination stalled')
            after=new_after

    def check_channel(self,g,cid):
        if not SNOWFLAKE.fullmatch(cid): raise BridgeError(400,'Invalid channel ID')
        if not any(c['id']==cid and c['type'] in (0,5) for c in self.channels(g)):
            raise BridgeError(403,'Channel is not a text/news channel in the scoped guild')

    def messages(self,g,cid,limit=20):
        self.check_channel(g,cid)
        rows=self.fetch('/channels/'+cid+'/messages',{'limit':min(50,max(1,limit))})
        return [{'id':m['id'],'timestamp':m.get('timestamp'),'author':{'id':m.get('author',{}).get('id'),'username':m.get('author',{}).get('username'),'bot':m.get('author',{}).get('bot',False)},'content':m.get('content','')[:4000],'reactions':[{'emoji':r.get('emoji'),'count':r.get('count')} for r in m.get('reactions',[])]} for m in rows]

    def reactions(self,g,cid,mid,emoji):
        self.check_channel(g,cid)
        if not SNOWFLAKE.fullmatch(mid) or emoji!='🎉': raise BridgeError(400,'Only the giveaway 🎉 reaction is supported')
        out=[]; after=None
        for _ in range(20):
            q={'limit':100}
            if after: q['after']=after
            data=self.fetch('/channels/'+cid+'/messages/'+mid+'/reactions/'+urllib.parse.quote(emoji,safe=''),q)
            out.extend({'id':u['id'],'username':u.get('username')} for u in data if not u.get('bot'))
            if len(data)<100: return out
            nxt=data[-1]['id']
            if nxt==after: raise BridgeError(503,'Reaction pagination stalled')
            after=nxt
        raise BridgeError(503,'Reaction snapshot exceeds safe pagination limit')

    def route(self,path,params):
        g=self.guild()
        if path=='/v1/identity':
            u=self.fetch('/users/@me'); return {'id':u.get('id'),'username':u.get('username'),'bot':u.get('bot',False)}
        if path=='/v1/bot-inbox':
            now=dt.datetime.now(dt.timezone.utc)
            since=timestamp(one(params,'since', (now-dt.timedelta(hours=2)).isoformat()))
            if since>now or since<now-dt.timedelta(hours=24):raise BridgeError(400,'Use a time within the past 24 hours')
            channels={c['id']:c for c in self.channels(g)}
            u=self.fetch('/users/@me');bot_id=u.get('id')
            if not u.get('bot') or bot_id!='1543059170717343764':raise BridgeError(403,'Dedicated bot identity mismatch')
            # Only ordinary participant-facing channels; never tickets, staff or DMs.
            scoped={'1543070811441729616','1568702734524354641','1568708823198203964','1568708976210743336','1543070807637360671','1543070817645105283','1543070819343667302','1543070814033678381'}
            inbox=[]; failed=[]
            for cid in sorted(scoped):
                if cid not in channels or channels[cid].get('type') not in (0,5):continue
                try: rows=self.fetch('/channels/'+cid+'/messages',{'limit':35})
                except BridgeError:failed.append(cid);continue
                items=direct_bot_replies(rows,bot_id,since)
                for item in items:inbox.append({'channel_id':cid,'channel_name':channels[cid]['name'],**item})
            return {'messages':sorted(inbox,key=lambda m:int(m['id'])),'failed_channels':failed,'scoped_channels':len(scoped)}
        if path=='/v1/ticket-nine':
            cid='1587935884840403118';self.check_channel(g,cid)
            channel=self.fetch('/channels/'+cid)
            if channel.get('guild_id')!=g['id'] or channel.get('name')!='ticket-9' or channel.get('type')!=0:raise BridgeError(403,'Ticket identity mismatch')
            rows=self.fetch('/channels/'+cid+'/messages',{'limit':15})
            return [{'id':m['id'],'author':m.get('author',{}).get('username'),'content':m.get('content','')[:2500],
                     'embeds':[{'title':e.get('title'),'description':(e.get('description') or '')[:2500],
                                'fields':[{'name':f.get('name'),'value':(f.get('value') or '')[:1200]} for f in e.get('fields',[])[:12]]} for e in m.get('embeds',[])[:4]],
                     'component_text':texts(m.get('components',[]))[:15]} for m in rows]
        if path=='/v1/stream-announcement-audit':
            cid='1568701102398906510'
            self.check_channel(g,cid)
            hooks=self.fetch('/channels/'+cid+'/webhooks')
            rows=self.fetch('/channels/'+cid+'/messages',{'limit':100})
            def compact(m):
                return {'id':m['id'],'timestamp':m.get('timestamp'),'author':m.get('author',{}).get('username'),'webhook_id':m.get('webhook_id'),
                        'mentions_roles':m.get('mention_roles',[]),'content':(m.get('content') or '')[:500],
                        'embeds':[{'title':e.get('title'),'url':e.get('url'),'provider':e.get('provider',{}).get('name'),'footer':e.get('footer',{}).get('text')} for e in m.get('embeds',[])[:3]],
                        'components':texts(m.get('components',[]))[:5]}
            result={'webhooks':[{'id':w['id'],'name':w.get('name'),'type':w.get('type'),'application_id':w.get('application_id'),
                'creator':(w.get('user') or {}).get('username'),'creator_bot':(w.get('user') or {}).get('bot',False)} for w in hooks if w.get('channel_id')==cid and w.get('guild_id')==g['id']],
                'messages':[compact(m) for m in rows]}
            try:
                integ=self.fetch('/guilds/'+g['id']+'/integrations')
                result['integrations']=[{'name':i.get('name'),'type':i.get('type'),'enabled':i.get('enabled'),'application':(i.get('application') or {}).get('name'),'account_name':(i.get('account') or {}).get('name')} for i in integ]
            except BridgeError:result['integrations']=None
            return result
        if path=='/v1/antinuke-status':
            return anti_nuke_snapshot(self,g)
        if path=='/v1/server-safety':
            return safety_snapshot(self,g)
        if path=='/v1/onboarding-audit':
            ob=self.fetch('/guilds/'+g['id']+'/onboarding'); channels=self.fetch('/guilds/'+g['id']+'/channels'); roles=self.fetch('/guilds/'+g['id']+'/roles')
            byid={c['id']:c for c in channels}; role_byid={r['id']:r for r in roles}; member='1543065447707189271'
            def permissions(c,rids):
                p=0
                for rid in rids:p|=int(role_byid.get(rid,{}).get('permissions','0'))
                for o in c.get('permission_overwrites',[]):
                    if o.get('id')==g['id']:p=(p&~int(o.get('deny','0')))|int(o.get('allow','0'))
                allow=deny=0
                for o in c.get('permission_overwrites',[]):
                    if o.get('type')==0 and o.get('id') in rids and o.get('id')!=g['id']:
                        allow|=int(o.get('allow','0'));deny|=int(o.get('deny','0'))
                return (p&~deny)|allow
            visible=[]
            for c in channels:
                if c.get('type') not in (0,2,5,13,15,16):continue
                pp=permissions(c,[g['id'],member]);ep=permissions(c,[g['id']]);
                if pp&(1<<10):visible.append({'id':c['id'],'name':c.get('name'),'type':c['type'],'parent_id':c.get('parent_id'),'default':c['id'] in ob.get('default_channel_ids',[]),'everyone_send':bool(ep&(1<<11)),'member_send_or_connect':bool(pp&((1<<20) if c['type'] in (2,13) else (1<<11)))})
            prompts=[{'title':p.get('title'),'required':p.get('required'),'in_onboarding':p.get('in_onboarding'),'options':[{'title':o.get('title'),'channels':[byid.get(x,{}).get('name',x) for x in o.get('channel_ids',[])],'roles':[role_byid.get(x,{}).get('name',x) for x in o.get('role_ids',[])]} for o in p.get('options',[])][:30]} for p in ob.get('prompts',[])]
            return {'enabled':ob.get('enabled',False),'mode':ob.get('mode'),'default_channels':[{'id':x,'name':byid.get(x,{}).get('name'),'type':byid.get(x,{}).get('type')} for x in ob.get('default_channel_ids',[])],'prompts':prompts,'member_accessible_channels':visible,'total_channels':len(channels),'role_count':len(roles),'system_channel_id':g.get('system_channel_id'),'rules_channel_id':g.get('rules_channel_id')}
        if path=='/v1/growth':
            # Current human members grouped by local join date; no names or IDs returned.
            tz=dt.timezone(dt.timedelta(hours=5)); now=dt.datetime.now(tz); cutoff=now.date()-dt.timedelta(days=59)
            daily={}; humans=0; after='0'; pages=0
            while True:
                rows=self.fetch('/guilds/'+g['id']+'/members',{'limit':1000,'after':after});pages+=1
                for m in rows:
                    u=m.get('user',{})
                    if not u.get('id') or u.get('bot'):continue
                    humans+=1
                    try:d=timestamp(m.get('joined_at')).astimezone(tz).date()
                    except BridgeError:continue
                    if d>=cutoff:daily[d.isoformat()]=daily.get(d.isoformat(),0)+1
                if len(rows)<1000:break
                if pages>=20:raise BridgeError(503,'Member analytics pagination exceeded')
                nxt=rows[-1].get('user',{}).get('id')
                if not nxt or nxt==after:raise BridgeError(503,'Member pagination stalled')
                after=nxt
            invite_error=None; invites=[]
            try:
                items=self.fetch('/guilds/'+g['id']+'/invites')
                invites=[{'code':i.get('code'),'uses':i.get('uses'),'created_at':i.get('created_at'),'max_age':i.get('max_age'),'max_uses':i.get('max_uses'),'channel_id':(i.get('channel') or {}).get('id')} for i in items]
            except BridgeError as e:invite_error=e.message
            return {'human_members':humans,'joined_current_members_by_day':dict(sorted(daily.items())),'current_member_joins_last_14_dates':sum(v for k,v in daily.items() if k>=(now.date()-dt.timedelta(days=13)).isoformat()),'active_invites':invites,'invite_error':invite_error,'timezone':'UTC+05:00','note':'Current members only; active invite counts are cumulative, not historical attribution.'}
        if path=='/v1/recruitment-interest':
            cid='1543070807637360671'; mid=sf(one(params,'message'))
            self.check_channel(g,cid); m=self.fetch('/channels/'+cid+'/messages/'+mid)
            if not any('STAFF RECRUITMENT' in x for x in texts(m.get('components',[]))): raise BridgeError(403,'Not the recruitment announcement')
            rows=self.fetch('/channels/'+cid+'/messages/'+mid+'/reactions/'+urllib.parse.quote('📩',safe=''),{'limit':100})
            if len(rows)>=100:raise BridgeError(503,'Reaction snapshot exceeds limit')
            return [{'id':u['id'],'username':u.get('username')} for u in rows if not u.get('bot')]
        if path=='/v1/news-sample':
            cid=one(params,'channel')
            if cid not in {'1578506280895512759','1578506419550818410'}: raise BridgeError(403,'News channel not allowlisted')
            self.check_channel(g,cid)
            rows=self.fetch('/channels/'+cid+'/messages',{'limit':min(25,max(1,int(one(params,'limit','15'))))})
            def compact(m):
                texts=[]; buttons=[]; media=0; colors=[]
                def walk(nodes):
                    nonlocal media
                    for n in nodes:
                        if n.get('type')==10: texts.append((n.get('content') or '')[:4000])
                        if n.get('type')==2:buttons.append({'label':n.get('label'),'url':n.get('url')})
                        if n.get('type') in (11,12,13):media+=1
                        if n.get('type')==17:colors.append(n.get('accent_color'))
                        walk(n.get('components',[]))
                        if isinstance(n.get('accessory'),dict):walk([n['accessory']])
                walk(m.get('components',[]))
                return {'id':m['id'],'timestamp':m.get('timestamp'),'content':m.get('content','')[:4000],'components_text':texts,'buttons':buttons,'component_media':media,'colors':colors,'attachments':len(m.get('attachments',[])),'embeds':[{'title':e.get('title'),'description':(e.get('description') or '')[:4000],'color':e.get('color'),'url':e.get('url'),'image':bool(e.get('image')),'thumbnail':bool(e.get('thumbnail')),'fields':[{'name':f.get('name'),'value':(f.get('value') or '')[:2000]} for f in e.get('fields',[])[:20]]} for e in m.get('embeds',[])[:5]],'reactions':sum(r.get('count',0) for r in m.get('reactions',[]))}
            return [compact(m) for m in rows]
        if path=='/v1/guide-source':
            cid=one(params,'channel')
            if cid not in {'1583791064026714213','1568700653864489231','1543070806139998229','1542917195502329967'}: raise BridgeError(403,'Guide source not allowlisted')
            self.check_channel(g,cid)
            pins=self.fetch('/channels/'+cid+'/messages/pins',{'limit':20})
            rows=self.fetch('/channels/'+cid+'/messages',{'limit':10})
            def compact(m):
                return {'id':m['id'],'content':m.get('content','')[:4000],'pinned':m.get('pinned',False),'embeds':[{'title':e.get('title'),'description':(e.get('description') or '')[:4000],'fields':[{'name':f.get('name'),'value':(f.get('value') or '')[:1500]} for f in e.get('fields',[])[:20]]} for e in m.get('embeds',[])[:5]],'components':[{'label':c.get('label'),'custom_id':c.get('custom_id'),'options':[{'label':o.get('label'),'description':o.get('description')} for o in c.get('options',[])[:25]]} for row in m.get('components',[]) for c in row.get('components',[])][:30]}
            return {'pins':[compact(x['message']) for x in pins.get('items',[])],'messages':[compact(m) for m in rows]}
        if path=='/v1/owner':
            uid=g.get('owner_id')
            u=self.fetch('/guilds/'+g['id']+'/members/'+sf(uid)).get('user',{})
            return {'id':uid,'username':u.get('username'),'global_name':u.get('global_name')}
        if path=='/v1/guild': return {k:g.get(k) for k in ('id','name','approximate_member_count')}
        if path=='/v1/roles': return self.roles(g)
        if path=='/v1/channels': return self.channels(g)
        if path=='/v1/role-members': return self.member_roles(g,params.get('role',[]))
        if path=='/v1/events': return [{k:e.get(k) for k in ('id','name','scheduled_start_time','scheduled_end_time','status','user_count')} for e in self.fetch('/guilds/'+g['id']+'/scheduled-events',{'with_user_count':'true'})]
        if path=='/v1/messages': return self.messages(g,one(params,'channel'),int(one(params,'limit','20')))
        if path=='/v1/reactions': return self.reactions(g,one(params,'channel'),one(params,'message'),one(params,'emoji','🎉'))
        raise BridgeError(404,'Unknown read-only route')

def direct_bot_replies(rows,bot_id,since):
    # The user's request is about responses to the bot, not general chat surveillance.
    # Return direct replies, mentions, and immediate follow-ups by a person the bot tagged.
    out=[];byid={m.get('id'):m for m in rows};last_target=None;last_bot_at=None
    for m in sorted(rows,key=lambda x:int(x['id'])):
        author=m.get('author',{});uid=author.get('id');content=(m.get('content') or '')[:1500]
        try:sent=timestamp(m.get('timestamp'))
        except BridgeError:continue
        mentions={u.get('id') for u in m.get('mentions',[])}
        if uid==bot_id:
            last_target=next(iter(mentions),None) if len(mentions)==1 else None
            last_bot_at=sent
            continue
        if not uid or author.get('bot'):continue
        referenced=m.get('referenced_message') or byid.get((m.get('message_reference') or {}).get('message_id'),{})
        direct=referenced.get('author',{}).get('id')==bot_id
        ping=bot_id in mentions
        follow=bool(uid==last_target and last_bot_at and dt.timedelta(0)<=sent-last_bot_at<=dt.timedelta(hours=2))
        if not follow and uid!=last_target:last_target=None
        if sent>=since and content and (direct or ping or follow):
            out.append({'id':m['id'],'timestamp':m['timestamp'],'author':author.get('username'),'content':content,'kind':'reply' if direct else 'mention' if ping else 'followup'})
    return out

def one(p,k,default=''):
    return p.get(k,[default])[0]

ROUTES={'/v1/stream-announcement-audit','/v1/antinuke-status','/v1/bot-inbox','/v1/ticket-nine','/v1/server-safety','/v1/onboarding-audit','/v1/growth','/v1/recruitment-interest','/v1/news-sample','/v1/guide-source','/v1/owner','/v1/identity','/v1/guild','/v1/roles','/v1/channels','/v1/role-members','/v1/events','/v1/messages','/v1/reactions'}

# Immutable deployment allowlists. No arbitrary URL, role edits, deletes, DMs,
# mass mentions, permissions changes, moderation, or cross-guild writes.
def texts(nodes):
    out=[]
    for n in nodes:
        if n.get('type')==10:out.append(n.get('content',''))
        if n.get('label'):out.append(n['label'])
        for opt in n.get('options',[]):
            if opt.get('label'):out.append(opt['label'])
            if opt.get('description'):out.append(opt['description'])
        out.extend(texts(n.get('components',[])))
        if isinstance(n.get('accessory'),dict):out.extend(texts([n['accessory']]))
    return out

WINTER_NAME='❄️ ᴡɪɴᴛᴇʀ ʙᴏɴᴇ · 2027 骨'
WINTER_COLOR=0xA7D8EC
WINTER_CID='1543070807637360671'
WINTER_MARKER='WINTER BONE · 2027'
WINTER_END=dt.datetime(2027,1,1,18,59,59,tzinfo=dt.timezone.utc)
WINTER_SECTIONS=['## ❄️ WINTER BONE · 2027 骨\n**Эксклюзивная новогодняя роль BONE OF ADAM.**\n\nПамять о том, что ты встретил этот Новый год вместе с нашим комьюнити.','## 🎄 КАК ПОЛУЧИТЬ\nПоставь реакцию 🎄 под этим сообщением. Роль выдаётся автоматически, обычно в течение двух минут.\n\n**Забрать можно до 1 января, 23:59 ЕКБ (21:59 МСК).** После этого роль больше не будет выдаваться, но останется у тех, кто успел.\n\nС наступающим, Bone Of Adam! 🦴']

class DiscordWrite:
    def __init__(self, client, bot_id, text_channels, voice_channels, roles, send=None):
        self.client=client
        self.bot_id=bot_id
        self.text_channels=set(text_channels)
        self.voice_channels=set(voice_channels)
        self.roles=set(roles)
        self.send=send or (lambda path,method,payload: client._fetch(path,method=method,payload=payload))
        self.lock=threading.Lock()

    def scope(self):
        g=self.client.guild()
        u=self.client.fetch('/users/@me')
        if not SNOWFLAKE.fullmatch(self.bot_id) or u.get('id')!=self.bot_id or u.get('bot') is not True:
            raise BridgeError(403,'Dedicated bot identity did not match')
        return g

    def route(self,path,body):
        if not isinstance(body,dict) or type(body.get('dry_run')) is not bool:
            raise BridgeError(400,'Explicit dry_run true or false is required')
        g=self.scope(); gid=g['id']; dry=body['dry_run']
        if path=='/v1/write/new-year-2027':
            keys(body,{'dry_run','content','png_base64'})
            cid='1543070807637360671'
            if gid!='1542916735613673482' or self.bot_id!='1543059170717343764':raise BridgeError(403,'Holiday announcement scope mismatch')
            if dt.datetime.now(dt.timezone.utc)>dt.datetime(2026,12,31,18,59,59,tzinfo=dt.timezone.utc):raise BridgeError(409,'Holiday preview expired; do not post')
            self.client.check_channel(g,cid)
            ch=self.client.fetch('/channels/'+cid)
            if ch.get('guild_id')!=gid or ch.get('type') not in (0,5):raise BridgeError(403,'News channel identity mismatch')
            content=bounded(body.get('content'),1,2000)
            if hashlib.sha256(content.encode()).hexdigest()!='058f29817ea36886eec7e51e7c171d2096debb7f4d686267924b828596936e43':raise BridgeError(403,'Message must match approved holiday copy')
            raw=body.get('png_base64')
            if not isinstance(raw,str) or len(raw)>3500000:raise BridgeError(400,'Invalid holiday image')
            try:png=base64.b64decode(raw,validate=True)
            except ValueError:raise BridgeError(400,'Invalid image encoding') from None
            if len(png)!=2557820 or hashlib.sha256(png).hexdigest()!='97c6b7415abdd8c172dd125186e592a08126c891ab0d15ba1f706c3a7dc5b9e0':raise BridgeError(403,'Image must match approved corrected card')
            payload={'content':content,'allowed_mentions':{'parse':[]},'nonce':'boa-newyear-2027','enforce_nonce':True,'attachments':[{'id':0,'filename':'BOA-2027.png'}]}
            if dry:return {'dry_run':True,'channel':cid,'image_size':len(png),'mass_mentions':False}
            with self.lock:
                base='/channels/'+cid+'/messages'
                rows=self.client.fetch(base,{'limit':50})
                prior=next((m for m in rows if m.get('author',{}).get('id')==self.bot_id and m.get('content')==content),None)
                sent=prior or self.client.post_new_year_png(cid,payload,png)
                check=self.client.fetch(base+'/'+sent['id'])
                attachments=check.get('attachments',[])
                if check.get('content')!=content or check.get('author',{}).get('id')!=self.bot_id or not any(a.get('filename')=='BOA-2027.png' and a.get('size')==len(png) for a in attachments):raise BridgeError(503,'Holiday post verification incomplete; inspect before retrying')
                return {'verified':True,'id':sent['id'],'channel':cid,'attachment_verified':True,'already_sent':bool(prior)}
        if path=='/v1/write/pulpit-avatar':
            keys(body,{'dry_run','png_base64','expected_avatar'})
            # Single exact user-approved original pet artwork, never arbitrary profile content.
            raw=body.get('png_base64')
            if not isinstance(raw,str) or len(raw)>1900000:raise BridgeError(400,'Invalid avatar payload')
            try:png=base64.b64decode(raw,validate=True)
            except ValueError:raise BridgeError(400,'Invalid avatar encoding') from None
            if len(png)!=1373367 or hashlib.sha256(png).hexdigest()!='10014d68faafc41ca4f8a4010b4f8944ed203d5e3a690cb86fee80f55be3588c':
                raise BridgeError(403,'Avatar must match approved Pulpit artwork')
            with self.lock:
                # Set the guild-specific avatar only, so no other servers are affected.
                member_path='/guilds/'+gid+'/members/'+self.bot_id
                before=self.client.fetch(member_path)
                avatar=before.get('avatar')
                user=before.get('user') or {}
                if user.get('id')!=self.bot_id or not user.get('bot'):raise BridgeError(403,'Guild bot identity changed')
                if dry:return {'dry_run':True,'bot_id':self.bot_id,'username':user.get('username'),'avatar_before':avatar,'scope':'guild'}
                if 'expected_avatar' not in body or avatar!=body['expected_avatar']:
                    raise BridgeError(409,'Avatar changed since preview; inspect before retrying')
                result=self.send('/guilds/'+gid+'/members/@me','PATCH',{'avatar':'data:image/png;base64,'+raw})
                after=self.client.fetch(member_path)
                if (after.get('user') or {}).get('id')!=self.bot_id or not result.get('avatar') or result['avatar']!=after.get('avatar') or avatar==after.get('avatar'):
                    raise BridgeError(503,'Avatar verification incomplete')
                return {'verified':True,'bot_id':self.bot_id,'avatar':after['avatar'],'username':user.get('username'),'scope':'guild'}
        if path=='/v1/write/server-safety':
            keys(body,{'dry_run'})
            with self.lock:
                before=safety_snapshot(self.client,g)
                plan=safety_plan(before)
                if dry:return {'dry_run':True,'before':before,'plan':plan}
                # Guild profile and built-in Discord AutoMod only; never ban, timeout or delete.
                base='/guilds/'+gid
                if plan['guild']:
                    self.send(base,'PATCH',plan['guild'])
                for op in plan['rules']:
                    self.send(base+'/auto-moderation/rules'+('/'+sf(op['id']) if op.get('id') else ''),op['method'],op['payload'])
                after=safety_snapshot(self.client,self.client.guild())
                remaining=safety_plan(after)
                if remaining['guild'] or remaining['rules']:
                    raise BridgeError(503,'Safety verification incomplete; inspect server-safety before retrying')
                return {'verified':True,'before':before,'after':after,'applied':plan}
        if path=='/v1/write/winter-card':
            keys(body,{'dry_run'})
            cid=WINTER_CID; self.client.check_channel(g,cid)
            if cid not in self.text_channels or dt.datetime.now(dt.timezone.utc)>WINTER_END:raise BridgeError(403,'Winter card inactive')
            base='/channels/'+cid+'/messages'
            with self.lock:
                roles=self.client.fetch('/guilds/'+gid+'/roles'); matches=[r for r in roles if r.get('name')==WINTER_NAME]
                if len(matches)>1:raise BridgeError(409,'Duplicate winter roles; no actions taken')
                role=matches[0] if matches else None
                if role and (role.get('managed') or int(role.get('permissions','-1'))!=0):raise BridgeError(403,'Existing winter role is not cosmetic')
                rows=self.client.fetch(base,{'limit':100}); earlier=next((m for m in rows if m.get('author',{}).get('id')==self.bot_id and all(sec in texts(m.get('components',[])) for sec in WINTER_SECTIONS)),None)
                if dry:return {'dry_run':True,'existing_role':role.get('id') if role else None,'existing_post':earlier.get('id') if earlier else None,'color':WINTER_COLOR,'ends_at':WINTER_END.isoformat()}
                if not role:
                    role=self.send('/guilds/'+gid+'/roles','POST',{'name':WINTER_NAME,'permissions':'0','color':WINTER_COLOR,'hoist':False,'mentionable':False})
                if int(role.get('permissions','-1'))!=0 or role.get('name')!=WINTER_NAME:raise BridgeError(503,'Created role verification failed')
                check=self.client.fetch('/guilds/'+gid+'/roles'); role=next((r for r in check if r['id']==role['id'] and r['name']==WINTER_NAME and int(r['permissions'])==0),None)
                if not role:raise BridgeError(503,'Winter role not verified')
                if earlier:sent=earlier
                else:sent=self.send(base,'POST',{'flags':32768,'components':[{'type':17,'accent_color':WINTER_COLOR,'components':[{'type':10,'content':sec} for sec in WINTER_SECTIONS]}],'allowed_mentions':{'parse':[]}})
                verify=self.client.fetch(base+'/'+sent['id'])
                if verify.get('author',{}).get('id')!=self.bot_id or not all(sec in texts(verify.get('components',[])) for sec in WINTER_SECTIONS):raise BridgeError(503,'Winter post not verified')
                self.send(base+'/'+sent['id']+'/reactions/'+urllib.parse.quote('🎄',safe='')+'/@me','PUT',None)
                return {'role_id':role['id'],'name':role['name'],'color':role.get('color'),'post_id':sent['id'],'verified':True,'ends_at':WINTER_END.isoformat()}
        if path=='/v1/write/approved-staff':
            keys(body,{'dry_run','target'})
            assignments={'moderator':('866715727608414269','_exclusive44',['1543065513498779648','1568702986119807026']),'dungeon_master':('533307079545585674','superdrocher228',['1568781680414564502'])}
            if body.get('target') not in assignments:raise BridgeError(403,'Staff assignment not explicitly allowlisted')
            uid,username,targets=assignments[body['target']]
            member=self.client.fetch('/guilds/'+gid+'/members/'+uid)
            if member.get('user',{}).get('id')!=uid or member.get('user',{}).get('username')!=username or member.get('user',{}).get('bot'):
                raise BridgeError(403,'Approved member identity mismatch')
            roles=self.client.fetch('/guilds/'+gid+'/roles'); byid={r['id']:r for r in roles}
            actor=self.client.fetch('/guilds/'+gid+'/members/'+self.bot_id)
            actor_roles=set(actor.get('roles',[])); highest=max((r['position'] for r in roles if r['id'] in actor_roles),default=-1)
            # Never grant roles that administer the server or grant other roles/webhooks.
            prohibited=(1<<3)|(1<<5)|(1<<28)|(1<<29)
            result=[]
            with self.lock:
                for rid in targets:
                    r=byid.get(rid)
                    if not r:raise BridgeError(403,'Approved role no longer exists')
                    perms=int(r.get('permissions','-1'))
                    state='already_present' if rid in member.get('roles',[]) else 'allowed'
                    if state=='allowed':
                        if r.get('managed') or perms<0 or perms&prohibited:state='blocked_permissions'
                        elif r['position']>=highest:state='blocked_hierarchy'
                    item={'id':rid,'name':r['name'],'position':r['position'],'permissions':str(perms),'state':state}
                    if not dry and state=='allowed':
                        self.send('/guilds/'+gid+'/members/'+uid+'/roles/'+rid,'PUT',None)
                        check=self.client.fetch('/guilds/'+gid+'/members/'+uid)
                        if rid not in check.get('roles',[]):raise BridgeError(503,'Role grant could not be verified')
                        item['state']='granted'
                    result.append(item)
            return {'dry_run':dry,'member':username,'bot_position':highest,'roles':result}
        if path=='/v1/write/terrarium-command-guard':
            keys(body,{'dry_run'})
            if gid!='1542916735613673482' or self.bot_id!='1543059170717343764':raise BridgeError(403,'Terrarium guard scope mismatch')
            # Temporary native message filter until the existing live world can be backed up.
            # Read-only and personal adoption commands deliberately unaffected; no timeouts.
            name='BOA · Terrarium: защита управления'
            patterns=[r'(?i)^!(?:reset|god|tick|remove|add|rename|job|order|say|pause|resume)(?:\s|$)',r'(?i)^!directive\s+\S']
            base='/guilds/'+gid+'/auto-moderation/rules'
            payload={'name':name,'event_type':1,'trigger_type':1,'trigger_metadata':{'regex_patterns':patterns},'actions':[{'type':1,'metadata':{'custom_message':'Команды управления Terrarium доступны администрации. Опека и просмотр мира по-прежнему доступны всем.'}}],'enabled':True,'exempt_roles':[],'exempt_channels':[]}
            with self.lock:
                before=self.client.fetch(base);same=[r for r in before if r.get('name')==name]
                def matches(r):
                    return r.get('trigger_type')==1 and r.get('event_type')==1 and r.get('enabled') is True and r.get('trigger_metadata',{}).get('regex_patterns')==patterns and [a.get('type') for a in r.get('actions',[])]==[1] and not r.get('exempt_roles') and not r.get('exempt_channels')
                if len(same)>1 or same and not matches(same[0]):raise BridgeError(409,'Existing Terrarium rule was changed; no action taken')
                if not same and sum(r.get('trigger_type')==1 for r in before)>=6:raise BridgeError(409,'No free keyword-rule slot')
                if dry:return {'dry_run':True,'rule_exists':bool(same),'patterns':patterns,'actions':['block_message'],'no_timeouts':True}
                result=same[0] if same else self.send(base,'POST',payload)
                check=self.client.fetch(base);rule=next((r for r in check if r.get('id')==result.get('id')),None)
                if not rule or not matches(rule):raise BridgeError(503,'Terrarium guard readback failed; do not retry blindly')
                return {'verified':True,'rule_id':rule['id'],'enabled':True,'already_present':bool(same),'admin_exempt_native':True,'no_timeouts':True}
        if path=='/v1/write/terrarium-guide':
            keys(body,{'dry_run'})
            cid='1583791064026714213';source_id='1583792905565511845'
            self.client.check_channel(g,cid);base='/channels/'+cid+'/messages'
            original=self.client.fetch(base+'/'+source_id)
            source=original.get('content','')
            if original.get('id')!=source_id or not original.get('pinned') or not all(cmd in source for cmd in ('!list','!adopt','!my','!unadopt','!bio','!tree','!status','!chronicle','https://digital-terrarium-production.up.railway.app/')):
                raise BridgeError(409,'Terrarium command reference changed')
            sections=[
                '## 🌿 TERRARIUM · С ЧЕГО НАЧАТЬ 骨\n'
                '**Это живой мир, а не просто коллекция питомцев.** Жители колонии самостоятельно живут, работают, знакомятся, строят отношения и переживают события. Ты можешь наблюдать за ними и стать опекуном одного жителя. Не нужно постоянно сидеть в чате или фармить сообщения.',
                '## 1. ВЫБЕРИ ПОДОПЕЧНОГО\n'
                '• Напиши `!list` в этом канале. Бот покажет жителей и их параметры.\n'
                '• Найди того, кто тебе понравился, и напиши `!adopt <имя или ID>`. Например, `!adopt pawn_1`, если такой житель есть в списке.\n'
                '• Через `!my` следи за своим подопечным. При опеке бот отправляет уведомления.\n'
                '• Если захочешь отказаться от опеки, используй `!unadopt`.',
                '## 2. СЛЕДИ ЗА ИСТОРИЕЙ\n'
                '`!bio <имя или ID>` — биография жителя.\n'
                '`!tree` — отношения и семейное древо.\n'
                '`!status` — состояние колонии.\n'
                '`!chronicle` — летопись событий.\n'
                'Делись историями своих подопечных и обсуждай происходящее с другими участниками.\n\n'
                '**[Открыть живой мир](https://digital-terrarium-production.up.railway.app/)** · [Полный справочник команд](https://discord.com/channels/1542916735613673482/1583791064026714213/1583792905565511845)'
            ]
            with self.lock:
                pins=self.client.fetch(base+'/pins',{'limit':50})
                rows=self.client.fetch(base,{'limit':50})
                candidates=[x['message'] for x in pins.get('items',[])]+rows
                prior=next((m for m in candidates if m.get('author',{}).get('id')==self.bot_id and all(sec in texts(m.get('components',[])) for sec in sections)),None)
                if dry:return {'dry_run':True,'channel':cid,'source':source_id,'already_sent':prior.get('id') if prior else None,'sections':sections}
                sent=prior or self.send(base,'POST',{'flags':32768,'components':[{'type':17,'accent_color':0x800000,'components':[{'type':10,'content':sec} for sec in sections]}],'allowed_mentions':{'parse':[]},'nonce':'boa-terrarium-guide-v1','enforce_nonce':True})
                mid=sf(sent['id']);check=self.client.fetch(base+'/'+mid)
                if not all(sec in texts(check.get('components',[])) for sec in sections) or check.get('author',{}).get('id')!=self.bot_id:raise BridgeError(503,'Guide not verified; inspect before retrying')
                if not check.get('pinned'):
                    try:self.send(base+'/pins/'+mid,'PUT',None)
                    except BridgeError:pass
                check=self.client.fetch(base+'/'+mid)
                return {'verified':True,'channel':cid,'id':mid,'pinned':bool(check.get('pinned')),'original_reference_preserved':True}
        if path=='/v1/write/game-onboarding':
            keys(body,{'dry_run','expected_digest'})
            path='/guilds/'+gid+'/onboarding'
            game_ids={'1543065460713594910','1543065462408085610','1543065464039809046','1543065467256574045','1543065468611330201','1543065469983002745','1543065472025497660','1543065474923897043','1543065476253360210','1543065477272834051','1543065478765748254','1543065479948533881','1543065481307627610'}
            def normalized(config):
                prompts=[]
                for p in config.get('prompts',[]):
                    q={k:p[k] for k in ('id','title','type','single_select','required','in_onboarding')}
                    opts=[]
                    for o in p.get('options',[]):
                        v={k:o[k] for k in ('id','title','role_ids','channel_ids')}
                        v['description']=o.get('description')
                        e=o.get('emoji') or {}
                        if e or o.get('emoji_id') or o.get('emoji_name'):
                            v.update(emoji_id=e.get('id',o.get('emoji_id')),emoji_name=e.get('name',o.get('emoji_name')),emoji_animated=bool(e.get('animated',o.get('emoji_animated',False))))
                        opts.append(v)
                    q['options']=opts;prompts.append(q)
                return {'enabled':config.get('enabled'),'mode':config.get('mode'),'default_channel_ids':config.get('default_channel_ids',[]),'prompts':prompts}
            with self.lock:
                before=normalized(self.client.fetch(path))
                if before['enabled'] is not True:raise BridgeError(409,'Onboarding no longer enabled')
                target=[p for p in before['prompts'] if p['title']=='В какие игры вы играете?']
                if len(target)!=1:raise BridgeError(409,'Expected existing game prompt missing')
                options=target[0]['options']
                if len(options)!=13 or any(len(o['role_ids'])!=1 or o['channel_ids'] for o in options) or {o['role_ids'][0] for o in options}!=game_ids:raise BridgeError(409,'Game options unexpectedly changed')
                digest=hashlib.sha256(json.dumps(before,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                after=json.loads(json.dumps(before));updated=next(p for p in after['prompts'] if p['id']==target[0]['id'])
                updated.update(in_onboarding=True,required=False,single_select=False)
                result={'id':updated['id'],'expected_digest':digest,'already_updated':after==before,'options':[o['title'] for o in options],'default_channel_count':len(before['default_channel_ids']),'other_prompts':len(before['prompts'])-1}
                if dry:return {'dry_run':True,**result}
                if body.get('expected_digest')!=digest:raise BridgeError(409,'Onboarding changed since preview')
                if after!=before:
                    self.send(path,'PUT',{'prompts':after['prompts']})
                check=normalized(self.client.fetch(path))
                if check!=after:raise BridgeError(503,'Onboarding readback differs; inspect before retrying')
                return {**result,'verified':True,'in_onboarding':True,'required':False,'single_select':False}
        if path=='/v1/write/game-role-guide':
            keys(body,{'dry_run','expected_digest'})
            cid='1543070806139998229';mid='1568969442145210470'
            self.client.check_channel(g,cid)
            base='/channels/'+cid+'/messages';original_path=base+'/'+mid
            section=('## 🎮 GAME ROLES 骨\n'
                     'Выбери игры, в которые ты играешь, чтобы другим участникам было проще найти тебя для пати.\n\n'
                     '**Открой <id:customize> → «В какие игры вы играете?»** и отметь нужные варианты. '
                     'Если ссылка не открывается на телефоне, выбери «Каналы и роли» в списке каналов сервера. '
                     'Можно менять выбор в любое время.\n\n'
                     '💥 CS2 · 🎯 VALORANT · ⛏ Minecraft · 🌟 Brawl Stars · 🌾 Stardew Valley · ⚡ Fortnite · 🧱 Roblox · 🌸 Genshin Impact · 🚗 GTA · 🧟 Rust · ⚔ League of Legends · 🏹 Apex Legends · 🔪 Dead by Daylight\n\n'
                     'Ищи напарников в <#1543070819343667302>.')
            with self.lock:
                original=self.client.fetch(original_path);components=original.get('components',[])
                if original.get('id')!=mid or not components:raise BridgeError(409,'Original roles card changed')
                before=texts(components);digest=hashlib.sha256(json.dumps(components,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                rows=self.client.fetch(base,{'limit':15})
                existing=next((m for m in rows if section in texts(m.get('components',[])) and (m.get('id')==mid or m.get('author',{}).get('id')==self.bot_id)),None)
                accent=next((n.get('accent_color') for n in components if n.get('type')==17 and isinstance(n.get('accent_color'),int)),0x800000)
                wid=original.get('webhook_id');hook=None;own=original.get('author',{}).get('id')==self.bot_id
                if isinstance(wid,str) and SNOWFLAKE.fullmatch(wid):
                    try:
                        w=self.client.fetch('/webhooks/'+wid);tok=w.get('token','')
                        if w.get('id')==wid and w.get('channel_id')==cid and w.get('guild_id')==gid and re.fullmatch(r'[A-Za-z0-9_.-]{20,200}',tok):hook=tok
                    except BridgeError:pass
                edit=(hook or own) and len(components)==1 and components[0].get('type')==17 and len(components[0].get('components',[]))<9 and sum(map(len,before))+len(section)<3800
                result={'expected_digest':digest,'existing_id':existing.get('id') if existing else None,'mode':'edit_original' if edit else 'separate_card','original_text':before,'section':section}
                if dry:return {'dry_run':True,**result}
                if body.get('expected_digest')!=digest:raise BridgeError(409,'Roles card changed since preview')
                if existing:sent_id=existing['id']
                elif edit:
                    components[0]['components'].append({'type':10,'content':section})
                    payload={'components':components,'allowed_mentions':{'parse':[]}}
                    if hook:self.client._fetch('/webhooks/'+wid+'/'+hook+'/messages/'+mid,{'with_components':'true'},False,method='PATCH',payload=payload)
                    else:self.send(original_path,'PATCH',payload)
                    sent_id=mid
                else:
                    payload={'flags':32768,'components':[{'type':17,'accent_color':accent,'components':[{'type':10,'content':section}]}],'allowed_mentions':{'parse':[]}}
                    sent_id=self.send(base,'POST',payload)['id']
                check=self.client.fetch(base+'/'+sent_id)
                if section not in texts(check.get('components',[])) or sent_id==mid and not all(s in texts(check.get('components',[])) for s in before):
                    raise BridgeError(503,'Game roles guide not verified; inspect before retrying')
                return {'id':sent_id,'verified':True,'mode':result['mode'],'already_updated':bool(existing)}
        if path=='/v1/write/expand-recruitment':
            keys(body,{'dry_run','expected_digest'})
            cid='1543070807637360671';mid='1587876566778773605'
            self.client.check_channel(g,cid)
            if cid not in self.text_channels:raise BridgeError(403,'News channel not allowlisted')
            path='/channels/'+cid+'/messages/'+mid
            section=('## ЕЩЁ ОТКРЫТЫЕ ВАКАНСИИ 骨\n'
                     '**WARDEN — модераторы.** Порядок в чатах и войсах, жалобы, соблюдение правил.\n'
                     '**HELPER — помощники.** Встреча новичков, ответы на вопросы и помощь с навигацией.\n'
                     '**TECH — техническая команда.** Боты, автоматизация, анти-рейд и поддержка сервера.\n'
                     '**MEDIA — редакторы и дизайнеры.** Новости, оформление, анонсы и контент.\n'
                     '**PR — продвижение.** Поиск партнёров, рекламы и коллабораций.\n'
                     '**TOURNAMENT HOST — организаторы турниров.** Регламент, регистрации и проведение матчей.\n'
                     '**DUNGEON MASTER — мастера НРИ.** Подготовка и проведение партий D&D и других настольных ролевых игр.\n\n'
                     'Оплата работы обсуждается индивидуально в зависимости от задач и нагрузки. Доступы выдаются по результатам отбора.')
            with self.lock:
                original=self.client.fetch(path);components=original.get('components',[])
                if len(components)!=1 or components[0].get('type')!=17 or not any('STAFF RECRUITMENT' in x for x in texts(components)):
                    raise BridgeError(409,'Original recruitment card changed')
                children=components[0].get('components',[])
                if not children or any(n.get('type')!=10 for n in children):raise BridgeError(409,'Unexpected recruitment card layout')
                before=texts(components);digest=hashlib.sha256(json.dumps(components,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                already=section in before
                wid=original.get('webhook_id');hook=None;own=original.get('author',{}).get('id')==self.bot_id
                if isinstance(wid,str) and SNOWFLAKE.fullmatch(wid):
                    w=self.client.fetch('/webhooks/'+wid);tok=w.get('token','')
                    if w.get('id')==wid and w.get('channel_id')==cid and w.get('guild_id')==gid and re.fullmatch(r'[A-Za-z0-9_.-]{20,200}',tok):hook=tok
                if not (hook or own or already):raise BridgeError(403,'Cannot edit the original recruitment card')
                if not already:
                    insert=next((i for i,n in enumerate(children) if i>0 and ('📩' in n.get('content','') or '<#1583591529451360389>' in n.get('content',''))),len(children))
                    children.insert(insert,{'type':10,'content':section})
                expected=texts(components)
                if sum(map(len,expected))>3800:raise BridgeError(409,'Expanded card too long')
                if dry:return {'dry_run':True,'id':mid,'expected_digest':digest,'before':before,'after':expected,'already_updated':already}
                if body.get('expected_digest')!=digest:raise BridgeError(409,'Card changed since preview')
                if not already:
                    payload={'components':components,'allowed_mentions':{'parse':[]}}
                    if hook:self.client._fetch('/webhooks/'+wid+'/'+hook+'/messages/'+mid,{'with_components':'true'},False,method='PATCH',payload=payload)
                    else:self.send(path,'PATCH',payload)
                check=self.client.fetch(path)
                if check.get('id')!=mid or texts(check.get('components',[]))!=expected:raise BridgeError(503,'Recruitment card edit not verified; inspect before retrying')
                return {'id':mid,'verified':True,'already_updated':already,'reaction_count':sum(r.get('count',0) for r in check.get('reactions',[]) if r.get('emoji',{}).get('name')=='📩'),'sections':expected}
        if path=='/v1/write/recruitment-card':
            keys(body,{'dry_run','sections'})
            cid='1543070807637360671'; tickets='1583591529451360389'
            self.client.check_channel(g,cid);self.client.check_channel(g,tickets)
            if cid not in self.text_channels: raise BridgeError(403,'News channel not allowlisted')
            sections=body.get('sections',[])
            if not isinstance(sections,list) or not 1<=len(sections)<=6: raise BridgeError(400,'Use 1-6 sections')
            sections=[bounded(x,1,1600) for x in sections]
            if sum(map(len,sections))>3800 or 'STAFF RECRUITMENT' not in sections[0]:raise BridgeError(400,'Invalid recruitment card')
            base='/channels/'+cid+'/messages'
            with self.lock:
                rows=self.client.fetch(base,{'limit':30}); panels=self.client.fetch('/channels/'+tickets+'/messages',{'limit':5})
                ticket_info=[{'id':m['id'],'content':m.get('content','')[:1000],'components':texts(m.get('components',[]))[:25],'embeds':[{'title':e.get('title'),'description':(e.get('description') or '')[:1000]} for e in m.get('embeds',[])[:3]]} for m in panels]
                earlier=next((m for m in rows if all(sec in texts(m.get('components',[])) for sec in sections)),None)
                accent=0x800000; hook=None;wid=None;author=None
                for m in rows:
                    w_id=m.get('webhook_id')
                    if not isinstance(w_id,str) or not SNOWFLAKE.fullmatch(w_id):continue
                    try:
                        w=self.client.fetch('/webhooks/'+w_id);tok=w.get('token','')
                        if w.get('id')==w_id and w.get('channel_id')==cid and w.get('guild_id')==gid and re.fullmatch(r'[A-Za-z0-9_.-]{20,200}',tok):
                            wid=w_id;hook=tok;author=m.get('author',{}).get('username');accent=next((c.get('accent_color') for c in m.get('components',[]) if c.get('type')==17 and isinstance(c.get('accent_color'),int)),accent);break
                    except BridgeError:continue
                if dry:return {'dry_run':True,'ticket_panels':ticket_info,'mode':'existing_webhook' if hook else 'dedicated_bot','author':author,'accent':accent,'already_sent':earlier.get('id') if earlier else None}
                if earlier:sent=earlier
                else:
                    payload={'flags':32768,'components':[{'type':17,'accent_color':accent,'components':[{'type':10,'content':sec} for sec in sections]}],'allowed_mentions':{'parse':[]}}
                    if hook:sent=self.client._fetch('/webhooks/'+wid+'/'+hook,{'wait':'true','with_components':'true'},False,method='POST',payload=payload)
                    else:sent=self.send(base,'POST',payload)
                verify=self.client.fetch(base+'/'+sent['id'])
                if not all(sec in texts(verify.get('components',[])) for sec in sections):raise BridgeError(503,'Card readback failed; do not retry before checking')
                reaction_ok=any(r.get('emoji',{}).get('name')=='📩' and r.get('me') for r in verify.get('reactions',[]))
                if not earlier:
                    try:self.send(base+'/'+sent['id']+'/reactions/'+urllib.parse.quote('📩',safe='')+'/@me','PUT',None);reaction_ok=True
                    except BridgeError:pass
                # Owner explicitly moved our own post from announcements to news. Only the exact redundant bot-authored card can be removed, after verification above.
                old_cid='1568701102398906510'; old_mid='1587875919526371362'; old_path='/channels/'+old_cid+'/messages/'+old_mid
                old=None; previous=[];removed=False
                try:old=self.client.fetch(old_path)
                except BridgeError as exc:
                    if exc.status!=404:raise
                if old and old.get('author',{}).get('id')==self.bot_id and all(sec in texts(old.get('components',[])) for sec in sections):
                    self.client.check_channel(g,old_cid)
                    users=self.client.fetch(old_path+'/reactions/'+urllib.parse.quote('📩',safe=''),{'limit':100})
                    if len(users)>=100:raise BridgeError(503,'Old interest snapshot too large; old post kept')
                    previous=[{'id':u['id'],'username':u.get('username')} for u in users if not u.get('bot')]
                    self.send(old_path,'DELETE',None);removed=True
                return {'id':sent['id'],'verified':True,'already_sent':bool(earlier),'author':verify.get('author',{}).get('username'),'reaction_seeded':reaction_ok,'old_removed':removed,'previous_interest':previous}
        if path=='/v1/write/refresh-giveaway':
            keys(body,{'dry_run'})
            cid='1585393294207221842'; mid='1585572846132920392'
            self.client.check_channel(g,cid)
            if cid not in self.text_channels: raise BridgeError(403,'Giveaway channel not allowlisted')
            base='/channels/'+cid+'/messages'; link='https://discord.com/channels/'+gid+'/'+cid+'/'+mid
            reminder=('||@everyone||\n\n**🎁 ПОСЛЕДНИЙ ШАНС ПОЛУЧИТЬ NITRO! 🎄**\n\n'
                      'До окончания новогоднего розыгрыша остался один день! На кону **Discord Nitro Full на 3 месяца**.\n\n'
                      'Условие стало проще: поставь реакцию 🎉 под [основным постом]('+link+'). **5-й уровень Juniper больше не требуется!**\n\n'
                      '⏰ Приём участников заканчивается **31 декабря**. Победителя объявим и вручим приз **2 января**.\n\n'
                      'Успей принять участие! ❤️\n**BONE OF ADAM**')
            marker='ПОСЛЕДНИЙ ШАНС ПОЛУЧИТЬ NITRO!'
            def reaction_count(m):return sum(r.get('count',0) for r in m.get('reactions',[]) if r.get('emoji',{}).get('name')=='🎉')
            with self.lock:
                original=self.client.fetch(base+'/'+mid); content=original.get('content',''); updated=content
                old_line='• Достигни хотя бы 5 уровня в боте Juniper до окончания розыгрыша — 31 декабря 2026 года.'
                start='Необязательно иметь 5 уровень прямо сейчас'; end='⏰ Итоги'
                already='5-й уровень Juniper не требуется.' in content
                if not already:
                    if old_line not in content or start not in content or end not in content or 'NEW YEAR NITRO GIVEAWAY' not in content:
                        raise BridgeError(409,'Original giveaway text unexpectedly changed; no action taken')
                    updated=content.replace(old_line,'• **5-й уровень Juniper не требуется.**',1)
                    before,tail=updated.split(start,1)
                    _,after=tail.split(end,1);updated=before+end+after
                    updated=updated.replace('завершается приём участников и проверка условий','завершается приём участников',1)
                wid=original.get('webhook_id'); hook=None
                if isinstance(wid,str) and SNOWFLAKE.fullmatch(wid):
                    try:
                        w=self.client.fetch('/webhooks/'+wid); tok=w.get('token','')
                        if w.get('id')==wid and w.get('channel_id')==cid and w.get('guild_id')==gid and re.fullmatch(r'[A-Za-z0-9_.-]{20,200}',tok):hook=tok
                    except BridgeError: pass
                own=original.get('author',{}).get('id')==self.bot_id
                can_edit=already or own or hook is not None
                recent=self.client.fetch(base,{'limit':50})
                earlier=next((m for m in recent if marker in m.get('content','') and link in m.get('content','') and (m.get('author',{}).get('id')==self.bot_id or (wid and m.get('webhook_id')==wid))),None)
                result={'dry_run':dry,'can_edit':can_edit,'already_edited':already,'reactions_before':reaction_count(original),'prior_reminder':earlier.get('id') if earlier else None}
                if dry:return result
                if not already and can_edit:
                    if hook:self.client._fetch('/webhooks/'+wid+'/'+hook+'/messages/'+mid,None,False,method='PATCH',payload={'content':updated,'allowed_mentions':{'parse':[]}})
                    else:self.send(base+'/'+mid,'PATCH',{'content':updated,'allowed_mentions':{'parse':[]}})
                check=self.client.fetch(base+'/'+mid)
                edited=check.get('content')==updated and (already or can_edit)
                if can_edit and not edited: raise BridgeError(503,'Original edit not verified; reminder not sent')
                result.update({'original_id':mid,'edited':edited,'reactions_after':reaction_count(check)})
                if earlier:return {**result,'reminder_id':earlier['id'],'mention_everyone':earlier.get('mention_everyone',False),'already_sent':True}
                payload={'content':reminder,'allowed_mentions':{'parse':['everyone']}}
                if hook:sent=self.client._fetch('/webhooks/'+wid+'/'+hook,{'wait':'true'},False,method='POST',payload=payload)
                else:sent=self.send(base,'POST',payload)
                verified=self.client.fetch(base+'/'+sent['id'])
                if verified.get('content')!=reminder: raise BridgeError(503,'Reminder read-back did not match; do not retry blindly')
                return {**result,'reminder_id':sent['id'],'mention_everyone':verified.get('mention_everyone',False),'already_sent':False}
        if path=='/v1/write/repair-navigator':
            keys(body,{'dry_run','sections'})
            cid='1568700653864489231'; original_id='1568770726629216327'; own_id='1587864047938830416'
            sections=body.get('sections')
            if not isinstance(sections,list) or not 1<=len(sections)<=5: raise BridgeError(400,'Use 1-5 sections')
            sections=[bounded(x,1,1600) for x in sections]
            if sum(map(len,sections))>3500: raise BridgeError(400,'Guide too long')
            self.client.check_channel(g,cid)
            if cid not in self.text_channels: raise BridgeError(403,'Navigator not allowlisted')
            base='/channels/'+cid+'/messages/'
            with self.lock:
                original=self.client.fetch(base+original_id)
                own=None
                try: own=self.client.fetch(base+own_id)
                except BridgeError as exc:
                    if exc.status!=404: raise
                if own and own.get('author',{}).get('id')!=self.bot_id: raise BridgeError(403,'New guide not authored by dedicated bot')
                components=original.get('components',[])
                nodes=[]
                def flatten(cs):
                    for c in cs:
                        if c.get('type')==10: nodes.append(c)
                        flatten(c.get('components',[]))
                flatten(components)
                accent=next((x.get('accent_color') for x in components if x.get('type')==17 and isinstance(x.get('accent_color'),int)),0x992d22)
                already=all(any(node.get('content')==sec for node in nodes) for sec in sections)
                hook=None; wid=original.get('webhook_id')
                if isinstance(wid,str) and SNOWFLAKE.fullmatch(wid) and len(components)==1 and components[0].get('type')==17:
                    try:
                        candidate=self.client.fetch('/webhooks/'+wid)
                        tok=candidate.get('token','')
                        if candidate.get('id')==wid and candidate.get('channel_id')==cid and candidate.get('guild_id')==gid and re.fullmatch(r'[A-Za-z0-9_.-]{20,200}',tok): hook=tok
                    except BridgeError: pass
                # If old card belongs to a usable incoming webhook, update it in place.
                if hook is not None or already:
                    if dry: return {'dry_run':True,'mode':'original_card','accent_color':accent,'already_updated':already,'original_components':len(nodes),'remove_own_duplicate_after_verify':bool(own)}
                    if not already:
                        present={c['id'] for c in self.client.channels(g)}
                        for node in nodes:
                            lines=node.get('content','').splitlines()
                            node['content']='\n'.join(line for line in lines if not ('рейтинг активных участников сервера' in line and any(x not in present for x in re.findall(r'<#(\d+)>',line))))
                        components[0]['components'].extend({'type':10,'content':sec} for sec in sections)
                        self.client._fetch('/webhooks/'+wid+'/'+hook+'/messages/'+original_id,{'with_components':'true'},False,method='PATCH',payload={'components':components,'allowed_mentions':{'parse':[]}})
                    check=self.client.fetch(base+original_id);nodes.clear();flatten(check.get('components',[]))
                    if not all(any(node.get('content')==sec for node in nodes) for sec in sections): raise BridgeError(503,'Original card update not verified; duplicate kept')
                    if own: self.send(base+own_id,'DELETE',None)
                    return {'mode':'original_card','id':original_id,'verified':True,'duplicate_removed':bool(own)}
                # Other bot messages cannot be edited. Restyle only our own original post.
                if own is None: raise BridgeError(404,'Own navigator update not found')
                if dry: return {'dry_run':True,'mode':'own_card','accent_color':accent}
                description='\n\n'.join(sections)
                payload={'content':'','embeds':[{'color':accent,'description':description}],'allowed_mentions':{'parse':[]}}
                self.send(base+own_id,'PATCH',payload)
                check=self.client.fetch(base+own_id)
                ok=any(e.get('color')==accent and e.get('description')==description for e in check.get('embeds',[])) and not check.get('content')
                if not ok: raise BridgeError(503,'Card styling was not verified')
                return {'mode':'own_card','id':own_id,'verified':True,'duplicate_removed':False}
        if path=='/v1/write/reorder-boa-categories':
            keys(body,{'dry_run'})
            # Specific owner-approved move only: Entertainment and Bot directly before Voice.
            targets=['1568716560498163712','1568718073198809099']; anchor='1543070827346395188'
            with self.lock:
                rows=[c for c in self.client.channels(g) if c['type']==4]
                if any(type(c.get('position')) is not int for c in rows): raise BridgeError(503,'Category positions unavailable')
                rows.sort(key=lambda c:(c['position'],int(c['id'])))
                old=[c['id'] for c in rows]
                if not set(targets+[anchor])<=set(old): raise BridgeError(403,'Expected categories missing')
                new=[x for x in old if x not in targets]; i=new.index(anchor); new[i:i]=targets
                changes=[{'id':cid,'position':pos} for pos,cid in enumerate(new) if old!=new and rows[old.index(cid)]['position']!=pos]
                output={'before':old,'after':new,'changes':changes,'dry_run':dry}
                if dry or old==new:return output
                self.send('/guilds/'+gid+'/channels','PATCH',changes)
                fresh=[c for c in self.client.channels(g) if c['type']==4];fresh.sort(key=lambda c:(c['position'],int(c['id'])))
                actual=[c['id'] for c in fresh]
                return {**output,'actual':actual,'verified':actual==new}
        if path=='/v1/write/staff-operator-checkin':
            keys(body,{'dry_run','candidate','content','nonce'})
            # Exact owner-authorized staff-only check-in; no generic access or role mutations.
            cid='1543070840789401621';uid='866715727608414269';candidate=sf(body.get('candidate'))
            self.client.check_channel(g,cid)
            ch=self.client.fetch('/channels/'+cid)
            if ch.get('guild_id')!=gid or ch.get('parent_id')!='1543070838859898880' or ch.get('type')!=0:raise BridgeError(403,'Staff chat identity mismatch')
            byid={r['id']:r for r in self.client.fetch('/guilds/'+gid+'/roles')};view=1<<10;staff=(1<<3)|(1<<5)|(1<<13)|(1<<40)
            ow=ch.get('permission_overwrites',[])
            if not any(o.get('id')==gid and int(o.get('deny','0'))&view for o in ow):raise BridgeError(403,'Staff chat private access not established')
            for o in ow:
                if not int(o.get('allow','0'))&view:continue
                oid=o.get('id')
                if o.get('type')==0 and oid!=gid and (oid in POLL_STAFF_IDS or int(byid.get(oid,{}).get('permissions','0'))&staff):continue
                if o.get('type')==1 and oid in (uid,g.get('owner_id'),self.bot_id):continue
                raise BridgeError(403,'Staff channel has unexpected view grant')
            member=self.client.fetch('/guilds/'+gid+'/members/'+uid)
            if member.get('user',{}).get('id')!=uid or not set(member.get('roles',[]))&{'1543065513498779648','1568702986119807026'}:raise BridgeError(403,'Moderator role not verified')
            novice=self.client.fetch('/guilds/'+gid+'/members/'+candidate)
            if novice.get('user',{}).get('id')!=candidate or '1568701235656130803' not in novice.get('roles',[]):raise BridgeError(409,'Operator role not verified')
            text=bounded(body.get('content'),1,1500)
            if re.search(r'<[@#]|@everyone|@here',text,re.I):raise BridgeError(400,'Only verified moderator mention allowed')
            nonce=bounded(body.get('nonce'),1,25)
            if not re.fullmatch(r'[A-Za-z0-9_-]+',nonce):raise BridgeError(400,'Invalid nonce')
            content=f'<@{uid}> '+text
            payload={'content':content,'allowed_mentions':{'parse':[],'users':[uid]},'nonce':nonce,'enforce_nonce':True}
            if dry:return {'dry_run':True,'channel':cid,'target':uid,'private_staff_verified':True,'role_verified':True,'content':content}
            with self.lock:
                rows=self.client.fetch('/channels/'+cid+'/messages',{'limit':50})
                prior=next((m for m in rows if m.get('author',{}).get('id')==self.bot_id and m.get('content')==content),None)
                sent=prior or self.send('/channels/'+cid+'/messages','POST',payload)
                check=self.client.fetch('/channels/'+cid+'/messages/'+sent['id'])
                if check.get('content')!=content or check.get('author',{}).get('id')!=self.bot_id:raise BridgeError(503,'Staff message verification incomplete')
                return {'verified':True,'id':sent['id'],'channel':cid}
        if path=='/v1/write/operator-interview':
            keys(body,{'dry_run'})
            cid='1543070840789401621';uid='866715727608414269';ticket='1587935884840403118'
            self.client.check_channel(g,cid);self.client.check_channel(g,ticket)
            ch=self.client.fetch('/channels/'+cid)
            if ch.get('guild_id')!=gid or ch.get('parent_id')!='1543070838859898880' or ch.get('type')!=0:raise BridgeError(403,'Staff chat identity mismatch')
            rs=self.client.fetch('/guilds/'+gid+'/roles')
            byid={r['id']:r for r in rs}; view=1<<10; staff=(1<<3)|(1<<5)|(1<<13)|(1<<40)
            ow=ch.get('permission_overwrites',[])
            if not any(o.get('id')==gid and int(o.get('deny','0'))&view for o in ow):raise BridgeError(403,'Staff chat private access not established')
            # Explicit channel view grants must be staff roles or owner/approved moderator only.
            for o in ow:
                if not int(o.get('allow','0'))&view:continue
                oid=o.get('id')
                if o.get('type')==0 and oid!=gid and (oid in POLL_STAFF_IDS or int(byid.get(oid,{}).get('permissions','0'))&staff):continue
                if o.get('type')==1 and oid in (uid,g.get('owner_id'),self.bot_id):continue
                raise BridgeError(403,'Staff channel has unexpected view grant')
            member=self.client.fetch('/guilds/'+gid+'/members/'+uid)
            if member.get('user',{}).get('id')!=uid or not set(member.get('roles',[]))&{'1543065513498779648','1568702986119807026'}:raise BridgeError(403,'Moderator role not verified')
            # Verified private target; questions only, no candidate personal data or commitments.
            content=f"""<@{uid}> По заявке на **Operator** в <#{ticket}>: предлагаю задать кандидату эти вопросы.

1. На каких серверах ты работал и за что именно отвечал? Какой результат можешь привести?
2. В какие дни и часы обычно можешь быть онлайн? Насколько стабильно получится уделять серверу 2–3 часа?
3. Представь, что на сервере много новичков, но чат и войсы пустые. Что конкретно сделаешь за первые три дня?
4. Как встретишь нового участника, который пока никого не знает? Приведи пример первого сообщения.
5. Какие две регулярные активности предложишь BOA, чтобы люди возвращались без розыгрышей?
6. Если в чате конфликт или провокация, как разберёшься и когда передашь ситуацию модератору?
7. Готов ли начать с знакомства с командой и небольшой практической задачи без расширенных прав? Какие условия сотрудничества для тебя важны?

Главное — конкретные примеры, инициативность и адекватная коммуникация. Не обещаем оплату или расширенные права до согласования с Яном."""
            data={'content':content,'allowed_mentions':{'parse':[],'users':[uid]},'nonce':'operator-int9-exclusive','enforce_nonce':True}
            if dry:return {'dry_run':True,'channel':cid,'target':uid,'private_staff_verified':True}
            with self.lock:
                rows=self.client.fetch('/channels/'+cid+'/messages',{'limit':50})
                prior=next((m for m in rows if m.get('author',{}).get('id')==self.bot_id and m.get('content')==content),None)
                sent=prior or self.send('/channels/'+cid+'/messages','POST',data)
                check=self.client.fetch('/channels/'+cid+'/messages/'+sent['id'])
                if check.get('content')!=content or check.get('author',{}).get('id')!=self.bot_id:raise BridgeError(503,'Interview guide verification incomplete')
                return {'verified':True,'id':sent['id'],'channel':cid}
        if path=='/v1/write/polls-readonly':
            keys(body,{'dry_run'})
            cid='1568708976210743336'; self.client.check_channel(g,cid)
            with self.lock:
                channel=self.client.fetch('/channels/'+cid)
                if channel.get('guild_id')!=gid or channel.get('name')!='╚📊-ᴘᴏʟʟs-文-骨' or channel.get('type')!=0:
                    raise BridgeError(403,'Polls channel identity mismatch')
                roles=self.client.fetch('/guilds/'+gid+'/roles')
                original=channel.get('permission_overwrites',[])
                patched,staff=polls_overwrites(gid,original,roles)
                # Existing member-specific access or restrictions remain unchanged except
                # posting grants to non-staff; no new membership or view rights.
                if dry:return {'dry_run':True,'channel':cid,'before':original,'after':patched,'staff':staff}
                if normalized_overwrites(original)!=normalized_overwrites(patched):
                    self.send('/channels/'+cid,'PATCH',{'permission_overwrites':patched})
                read=self.client.fetch('/channels/'+cid)
                if normalized_overwrites(read.get('permission_overwrites',[]))!=normalized_overwrites(patched):
                    raise BridgeError(503,'Polls permission verification incomplete; inspect before retrying')
                return {'verified':True,'channel':cid,'staff':staff,'ordinary_posting':False,'view_and_reaction_bits_preserved':True}
        if path=='/v1/write/thanks-aether':
            keys(body,{'dry_run'})
            cid='1568708823198203964';mid='1586814651046559836';uid='1118999900466712607'
            self.client.check_channel(g,cid)
            source=self.client.fetch('/channels/'+cid+'/messages/'+mid)
            if source.get('id')!=mid or source.get('channel_id')!=cid or source.get('author',{}).get('id')!=uid or source.get('author',{}).get('bot'):
                raise BridgeError(403,'Approved suggestion no longer matches')
            text='Спасибо большое за предложения! Прислушались: дополнили навигатор информацией о Terrarium, ролях и владельце сервера, а категории Entertainment и Bot подняли выше войсов. Спасибо за помощь в развитии сервера! 🖤'
            payload={'content':'<@'+uid+'> '+text,'allowed_mentions':{'parse':[],'users':[uid],'replied_user':False},
                     'message_reference':{'message_id':mid,'channel_id':cid,'guild_id':gid,'fail_if_not_exists':True},
                     'nonce':'thanks-aether-boa','enforce_nonce':True}
            if dry:return {'dry_run':True,'channel':cid,'target':uid,'reply_to':mid}
            with self.lock:
                rows=self.client.fetch('/channels/'+cid+'/messages',{'limit':50})
                prior=next((m for m in rows if m.get('author',{}).get('id')==self.bot_id and m.get('content')==payload['content']),None)
                sent=prior or self.send('/channels/'+cid+'/messages','POST',payload)
                check=self.client.fetch('/channels/'+cid+'/messages/'+sent['id'])
                if check.get('content')!=payload['content'] or check.get('author',{}).get('id')!=self.bot_id:raise BridgeError(503,'Thank-you verification incomplete')
                return {'verified':True,'id':sent['id'],'channel':cid}
        if path=='/v1/write/nitro-race-winner-ping':
            # One owner-authorized winner notification, not general mention permission.
            keys(body,{'dry_run','target'})
            cid='1585393294207221842';mid='1588486056842362890';rid='1583239462501097492';uid=sf(body.get('target'))
            if gid!='1542916735613673482' or self.bot_id!='1543059170717343764':raise BridgeError(403,'Winner scope mismatch')
            if dt.datetime.now(dt.timezone.utc)>dt.datetime(2027,1,2,18,59,59,tzinfo=dt.timezone.utc):raise BridgeError(409,'Winner notification expired')
            if cid not in self.text_channels:raise BridgeError(403,'Channel not allowlisted')
            self.client.check_channel(g,cid)
            source=self.client.fetch('/channels/'+cid+'/messages/'+mid)
            if source.get('id')!=mid or source.get('channel_id')!=cid or source.get('author',{}).get('id')!=self.bot_id or '**1 место — Инкари: 7 фанатов**' not in source.get('content',''):raise BridgeError(403,'Winner announcement mismatch')
            audience=self.client.member_roles(g,[rid]).get(rid,[])
            if len(audience)!=1 or audience[0].get('id')!=uid:raise BridgeError(403,'Winner identity not uniquely verified')
            content=f'<@{uid}> поздравляем с победой в New Year Nitro Race! 🏆❤️'
            payload={'content':content,'allowed_mentions':{'parse':[],'users':[uid],'replied_user':False},
                    'message_reference':{'message_id':mid,'channel_id':cid,'guild_id':gid,'fail_if_not_exists':True},
                    'nonce':'nitro-race-winner-ping','enforce_nonce':True}
            if dry:return {'dry_run':True,'channel':cid,'target':uid,'reply_to':mid}
            with self.lock:
                rows=self.client.fetch('/channels/'+cid+'/messages',{'limit':50})
                prior=next((m for m in rows if m.get('author',{}).get('id')==self.bot_id and m.get('content')==content and (m.get('message_reference') or {}).get('message_id')==mid),None)
                sent=prior or self.send('/channels/'+cid+'/messages','POST',payload)
                check=self.client.fetch('/channels/'+cid+'/messages/'+sent['id'])
                if check.get('content')!=content or check.get('author',{}).get('id')!=self.bot_id or {u.get('id') for u in check.get('mentions',[])}!={uid}:raise BridgeError(503,'Winner mention verification incomplete')
                return {'verified':True,'id':sent['id'],'channel':cid,'target':uid}
        if path=='/v1/write/message':
            keys(body,{'dry_run','channel','content','nonce','reply_to'})
            cid=sf(body.get('channel')); content=bounded(body.get('content'),1,2000)
            nonce=bounded(body.get('nonce'),1,25)
            if not re.fullmatch(r'[A-Za-z0-9_-]+',nonce): raise BridgeError(400,'Invalid nonce')
            if cid not in self.text_channels: raise BridgeError(403,'Channel not allowlisted')
            self.client.check_channel(g,cid)
            payload={'content':content,'allowed_mentions':{'parse':[]},'nonce':nonce,'enforce_nonce':True}
            target=None
            if 'reply_to' in body:
                mid=sf(body['reply_to'])
                incoming=self.client.fetch('/channels/'+cid+'/messages/'+mid)
                author=incoming.get('author') or {}
                if incoming.get('id')!=mid or incoming.get('channel_id')!=cid or author.get('bot') or incoming.get('webhook_id'):
                    raise BridgeError(403,'Reply must target a human message in this channel')
                target=sf(author.get('id'))
                payload['content']=bounded('<@'+target+'> '+content,1,2000)
                payload['allowed_mentions']={'parse':[],'users':[target],'replied_user':False}
                payload['message_reference']={'message_id':mid,'channel_id':cid,'guild_id':gid,'fail_if_not_exists':True}
            if dry: return {'dry_run':True,'channel':cid,'mass_mentions':False,**({'target_user':target,'reply_to':mid} if target else {})}
            result=self.send('/channels/'+cid+'/messages','POST',payload)
            return {'id':result['id'],'channel':cid}
        if path=='/v1/write/event':
            keys(body,{'dry_run','channel','name','description','start','end'})
            cid=sf(body.get('channel')); name=bounded(body.get('name'),1,100)
            if cid not in self.voice_channels: raise BridgeError(403,'Voice channel not allowlisted')
            ch=next((x for x in self.client.channels(g) if x['id']==cid and x['type'] in (2,13)),None)
            if ch is None: raise BridgeError(403,'Not a scoped voice/stage channel')
            start=timestamp(body.get('start'))
            if start<=dt.datetime.now(dt.timezone.utc): raise BridgeError(400,'Event must start in the future')
            p={'name':name,'channel_id':cid,'privacy_level':2,'entity_type':2 if ch['type']==2 else 1,'scheduled_start_time':start.isoformat()}
            if body.get('description') is not None: p['description']=bounded(body['description'],0,1000)
            if body.get('end') is not None:
                end=timestamp(body['end'])
                if end<=start: raise BridgeError(400,'End must be after start')
                p['scheduled_end_time']=end.isoformat()
            with self.lock:
                existing=self.client.fetch('/guilds/'+gid+'/scheduled-events')
                if any(e.get('name')==name and e.get('channel_id')==cid and timestamp(e.get('scheduled_start_time'))==start and e.get('status') in (1,2) for e in existing):
                    raise BridgeError(409,'Event with same name, channel and start already exists')
                if dry: return {'dry_run':True,'name':name,'channel':cid,'start':start.isoformat()}
                result=self.send('/guilds/'+gid+'/scheduled-events','POST',p)
            return {'id':result['id'],'name':name}
        if path=='/v1/write/role':
            keys(body,{'dry_run','member','role'})
            uid=sf(body.get('member')); rid=sf(body.get('role'))
            if rid==gid or rid not in self.roles: raise BridgeError(403,'Role not allowlisted')
            roles=self.client.fetch('/guilds/'+gid+'/roles')
            role=next((r for r in roles if r['id']==rid),None)
            if not role or role.get('managed') or int(role.get('permissions','-1'))!=0:
                raise BridgeError(403,'Role is managed or carries guild permissions')
            actor=self.client.fetch('/guilds/'+gid+'/members/'+self.bot_id)
            actor_roles=set(actor.get('roles',()))
            highest=max((r['position'] for r in roles if r['id'] in actor_roles),default=-1)
            if role['position']>=highest: raise BridgeError(403,'Role above bot hierarchy')
            member=self.client.fetch('/guilds/'+gid+'/members/'+uid)
            if member.get('user',{}).get('bot') or member.get('user',{}).get('id')!=uid or uid==g.get('owner_id'):
                raise BridgeError(403,'Member not eligible')
            if rid in member.get('roles',()): return {'member':uid,'role':rid,'already_present':True,'dry_run':dry}
            if dry: return {'dry_run':True,'member':uid,'role':rid}
            self.send('/guilds/'+gid+'/members/'+uid+'/roles/'+rid,'PUT',None)
            return {'member':uid,'role':rid,'granted':True}
        raise BridgeError(404,'Unknown write route')

# Restrict only posting-related capabilities in the existing polls channel.
POLL_POST=(1<<11)|(1<<35)|(1<<36)|(1<<38)|(1<<49)
POLL_STAFF_POST=(1<<11)|(1<<49)
POLL_STAFF_IDS={'1543065511427047485','1543065513498779648','1543065515356983326','1543065516598362212','1568701235656130803','1568701381802459287','1568702986119807026','1568781680414564502'}
def normalized_overwrites(rows):
    return sorted((str(o['id']),int(o['type']),int(o.get('allow','0')),int(o.get('deny','0'))) for o in rows)

def polls_overwrites(gid,original,roles):
    lookup={r['id']:r for r in roles}
    staff={rid:r['name'] for rid,r in lookup.items() if rid in POLL_STAFF_IDS and not r.get('managed')}
    admins={r['id'] for r in roles if int(r.get('permissions','0'))&(1<<3)}
    old={(o['id'],int(o['type'])):{'id':o['id'],'type':int(o['type']),'allow':str(o.get('allow','0')),'deny':str(o.get('deny','0'))} for o in original}
    patched={k:dict(v) for k,v in old.items()}
    def modify(key,allow_bits=0,deny_bits=0,clear_allow=0):
        o=patched.setdefault(key,{'id':key[0],'type':key[1],'allow':'0','deny':'0'})
        o['allow']=str((int(o['allow'])&~(deny_bits|clear_allow))|allow_bits)
        o['deny']=str((int(o['deny'])&~allow_bits)|deny_bits)
    modify((gid,0),deny_bits=POLL_POST)
    # An allowed role or member overwrite outweighs @everyone deny.
    # Strip ordinary posting grants, without affecting view, history, reactions or unrelated bits.
    for key,o in old.items():
        rid,typ=key
        if key==(gid,0):continue
        if typ==0 and (rid in staff or rid in admins):continue
        if int(o['allow'])&POLL_POST:modify(key,clear_allow=POLL_POST)
    for rid in staff:
        if rid not in admins:modify((rid,0),allow_bits=POLL_STAFF_POST)
    return list(patched.values()),staff

BOA_DESCRIPTION='BONES OF ADAM 骨 — русскоязычное игровое сообщество. Собирай пати, общайся в войсах, участвуй в турнирах, D&D и совместных просмотрах. Новости игр и аниме, стримеры и мероприятия. Найди свою компанию.'
BOA_MOD_LOG='1543070845373649090'

def safety_snapshot(client,g):
    base='/guilds/'+g['id']
    rules=client.fetch(base+'/auto-moderation/rules')
    channels=client.fetch(base+'/channels')
    roles=client.fetch(base+'/roles')
    # Only use a known staff-only text channel, with explicit everyone deny and
    # view grants limited to moderation-capable roles (no member-specific grants).
    log=next((c for c in channels if c.get('id')==BOA_MOD_LOG and c.get('type')==0),None)
    rmap={r['id']:int(r.get('permissions','0')) for r in roles}
    view=1<<10; staff=(1<<3)|(1<<5)|(1<<13)|(1<<40)
    ow=log.get('permission_overwrites',[]) if log else []
    private=bool(log and any(o.get('id')==g['id'] and int(o.get('deny','0'))&view for o in ow)
            and all(o.get('type')==0 and o.get('id')!=g['id'] and rmap.get(o.get('id'),0)&staff
                    for o in ow if int(o.get('allow','0'))&view))
    return {'guild':{k:g.get(k) for k in ('id','name','description','verification_level','default_message_notifications','explicit_content_filter','features')},
            'private_mod_log':BOA_MOD_LOG if private else None,
            'rules':[{k:r.get(k) for k in ('id','name','event_type','trigger_type','trigger_metadata','actions','enabled','exempt_roles','exempt_channels')} for r in rules]}

def safety_plan(snapshot):
    g=snapshot['guild']; changes={}; ops=[]; notes=[]
    if g.get('description')!=BOA_DESCRIPTION: changes['description']=BOA_DESCRIPTION
    if g.get('verification_level')==0: changes['verification_level']=1
    if g.get('default_message_notifications')==0: changes['default_message_notifications']=1
    log=snapshot.get('private_mod_log')
    for trigger,name in ((3,'BOA · Антиспам'),(5,'BOA · Массовые упоминания')):
        matches=[r for r in snapshot['rules'] if r.get('trigger_type')==trigger]
        if len(matches)>1:raise BridgeError(409,'Duplicate native AutoMod rule type')
        existing=matches[0] if matches else None
        if existing and existing.get('event_type')!=1:raise BridgeError(409,'Unexpected native AutoMod event type')
        if existing and not existing.get('enabled') and any(a.get('type') not in (1,2) for a in existing.get('actions') or []):
            notes.append({'rule':existing['name'],'reason':'Existing disabled rule has punitive actions; left unchanged'})
            continue
        actions=list(existing.get('actions') or []) if existing else []
        original=actions.copy()
        if not any(a.get('type')==1 for a in actions):actions.append({'type':1})
        if log and not any(a.get('type')==2 for a in actions):actions.append({'type':2,'metadata':{'channel_id':log}})
        if existing:
            payload={}
            if not existing.get('enabled'):payload['enabled']=True
            if actions!=original:payload['actions']=actions
            if payload:ops.append({'method':'PATCH','id':existing['id'],'payload':payload})
        else:
            payload={'name':name,'event_type':1,'trigger_type':trigger,'enabled':True,'actions':actions}
            if trigger==5:payload['trigger_metadata']={'mention_total_limit':8,'mention_raid_protection_enabled':True}
            ops.append({'method':'POST','payload':payload})
    return {'guild':changes,'rules':ops,'notes':notes}

def sf(v):
    if not isinstance(v,str) or not SNOWFLAKE.fullmatch(v): raise BridgeError(400,'Invalid ID')
    return v

def keys(body,allowed):
    if set(body)-allowed: raise BridgeError(400,'Unexpected request field')

def bounded(value,minimum,maximum):
    if not isinstance(value,str) or not minimum<=len(value)<=maximum or (minimum and not value.strip()):
        raise BridgeError(400,'Invalid text length')
    return value

def timestamp(value):
    if not isinstance(value,str): raise BridgeError(400,'Use ISO timestamp with timezone')
    try:
        t=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
        if t.tzinfo is None: raise ValueError()
        return t.astimezone(dt.timezone.utc)
    except ValueError: raise BridgeError(400,'Use ISO timestamp with timezone') from None

WRITE_ROUTES={'/v1/write/nitro-race-winner-ping','/v1/write/new-year-2027','/v1/write/staff-operator-checkin','/v1/write/terrarium-command-guard','/v1/write/terrarium-guide','/v1/write/game-onboarding','/v1/write/game-role-guide','/v1/write/expand-recruitment','/v1/write/operator-interview','/v1/write/polls-readonly','/v1/write/thanks-aether','/v1/write/pulpit-avatar','/v1/write/server-safety','/v1/write/winter-card','/v1/write/approved-staff','/v1/write/recruitment-card','/v1/write/refresh-giveaway','/v1/write/repair-navigator','/v1/write/reorder-boa-categories','/v1/write/message','/v1/write/event','/v1/write/role'}

def handler_factory(client, secret, writer=None, write_secret=None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def reply(self,status,data):
            body=json.dumps(data,ensure_ascii=False).encode()
            self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        def do_GET(self):
            url=urllib.parse.urlsplit(self.path)
            if url.path=='/health': return self.reply(200,{'ok':True})
            if not hmac.compare_digest(self.headers.get('Authorization',''), 'Bearer '+secret):
                return self.reply(401,{'error':'Unauthorized'})
            if url.path not in ROUTES: return self.reply(404,{'error':'Unknown read-only route'})
            try:
                params=urllib.parse.parse_qs(url.query,max_num_fields=40)
                data=client.route(url.path,params)
                self.reply(200,{'data':data,'captured_at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())})
            except BridgeError as e: self.reply(e.status,{'error':e.message})
            except (ValueError,TypeError): self.reply(400,{'error':'Invalid request parameters'})
            except Exception: self.reply(503,{'error':'Read bridge request failed'})
        def do_POST(self):
            if not writer or self.path not in WRITE_ROUTES: return self.reply(405,{'error':'Route not enabled'})
            if not write_secret or not hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+write_secret):
                return self.reply(401,{'error':'Unauthorized'})
            try:
                if self.headers.get('Content-Type','').split(';')[0]!='application/json': raise BridgeError(415,'JSON required')
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=(3505000 if self.path=='/v1/write/new-year-2027' else 1901000 if self.path=='/v1/write/pulpit-avatar' else 16384): raise BridgeError(413,'Invalid request body size')
                self.connection.settimeout(10)
                data=writer.route(self.path,json.loads(self.rfile.read(n)))
                self.reply(200,{'data':data})
            except BridgeError as e: self.reply(e.status,{'error':e.message})
            except (ValueError,TypeError): self.reply(400,{'error':'Invalid request parameters'})
            except Exception: self.reply(503,{'error':'Request failed; verify state before retrying'})
        def do_PUT(self): self.reply(405,{'error':'Method not allowed'})
        do_DELETE=do_PUT
        do_PATCH=do_PUT
    return Handler

def winter_claim_once(writer,final=False):
    if dt.datetime.now(dt.timezone.utc)>WINTER_END+dt.timedelta(seconds=120 if final else 0):return {'active':False,'granted':0}
    g=writer.scope(); gid=g['id']; base='/channels/'+WINTER_CID+'/messages'
    writer.client.check_channel(g,WINTER_CID)
    with writer.lock:
        roles=writer.client.fetch('/guilds/'+gid+'/roles'); matches=[r for r in roles if r.get('name')==WINTER_NAME]
        if len(matches)!=1:return {'active':True,'granted':0}
        role=matches[0];rid=role['id']
        if role.get('managed') or int(role.get('permissions','-1'))!=0:return {'active':False,'granted':0}
        actor=writer.client.fetch('/guilds/'+gid+'/members/'+writer.bot_id);ar=set(actor.get('roles',[])); highest=max((r['position'] for r in roles if r['id'] in ar),default=-1)
        if role['position']>=highest:return {'active':False,'granted':0}
        rows=writer.client.fetch(base,{'limit':100}); post=next((m for m in rows if m.get('author',{}).get('id')==writer.bot_id and all(sec in texts(m.get('components',[])) for sec in WINTER_SECTIONS)),None)
        if post is None:return {'active':True,'granted':0}
        # Bounded pagination, all human reaction signups. Only one exact cosmetic role can be granted.
        reactors=set();after=None
        for _ in range(10):
            params={'limit':100}
            if after:params['after']=after
            page=writer.client.fetch(base+'/'+post['id']+'/reactions/'+urllib.parse.quote('🎄',safe=''),params)
            reactors.update(u['id'] for u in page if u.get('id') and not u.get('bot'))
            if len(page)<100:break
            nxt=page[-1]['id']
            if nxt==after:raise BridgeError(503,'Winter reaction pagination stalled')
            after=nxt
        else:raise BridgeError(503,'Winter reaction page limit')
        if not reactors:return {'active':True,'granted':0}
        members=writer.client.fetch('/guilds/'+gid+'/members',{'limit':1000})
        if len(members)>=1000:raise BridgeError(503,'Winter claim member page limit')
        granted=0
        for m in members:
            u=m.get('user',{}); uid=u.get('id')
            if uid in reactors and not u.get('bot') and rid not in m.get('roles',[]):
                writer.send('/guilds/'+gid+'/members/'+uid+'/roles/'+rid,'PUT',None);granted+=1
        return {'active':True,'granted':granted}

def winter_worker(writer):
    while True:
        now=dt.datetime.now(dt.timezone.utc); final=now>=WINTER_END
        if final and now>WINTER_END+dt.timedelta(seconds=120):break
        try:
            result=winter_claim_once(writer,final=final)
            if result.get('granted'):print('Winter roles granted:',result['granted'],flush=True)
        except Exception:print('Winter claim check unavailable',flush=True)
        if final:break
        remaining=(WINTER_END-dt.datetime.now(dt.timezone.utc)).total_seconds()
        time.sleep(max(0,min(120,remaining)))

# Scoped anti-nuke protection: no arbitrary moderation API, no bans/unbans.
# A confirmed burst by a human moderator can suspend only the two known
# moderation roles, never owner/director, bots, or unrelated member roles.
ANTI_GUILD='1542916735613673482'
ANTI_BOT='1543059170717343764'
ANTI_MOD_ROLES={'1568702986119807026','1543065513498779648'}
ANTI_EXEMPT_ROLES={'1543065516598362212','1543065515356983326'}
ANTI_BAN=1<<2
ANTI_ADMIN=1<<3
ANTI_MANAGE_ROLES=1<<28
ANTI_VIEW_AUDIT=1<<7
ANTI_THRESHOLD=4
ANTI_WINDOW=30
ANTI_POLL=5
ANTI_HEALTH={'enabled':False,'last_ok':None,'last_error':None,'incidents':0}
DISCORD_EPOCH=1420070400000

def snowflake_seconds(s):
    if not isinstance(s,str) or not SNOWFLAKE.fullmatch(s):return None
    return ((int(s)>>22)+DISCORD_EPOCH)/1000

def private_mod_log(gid,channels,roles):
    log=next((c for c in channels if c.get('id')==BOA_MOD_LOG and c.get('type')==0),None)
    rmap={r['id']:int(r.get('permissions','0')) for r in roles}
    ow=log.get('permission_overwrites',[]) if log else []
    staff=(1<<3)|(1<<5)|(1<<13)|(1<<40);view=1<<10
    return bool(log and any(o.get('id')==gid and int(o.get('deny','0'))&view for o in ow)
            and all(o.get('type')==0 and o.get('id')!=gid and rmap.get(o.get('id'),0)&staff
                    for o in ow if int(o.get('allow','0'))&view))

def anti_nuke_snapshot(client,g):
    if g.get('id')!=ANTI_GUILD:raise BridgeError(403,'Anti-nuke guild scope mismatch')
    base='/guilds/'+ANTI_GUILD
    bot=client.fetch('/users/@me')
    if bot.get('id')!=ANTI_BOT or not bot.get('bot'):raise BridgeError(403,'Anti-nuke bot scope mismatch')
    roles=client.fetch(base+'/roles');lookup={r['id']:r for r in roles}
    member=client.fetch(base+'/members/'+ANTI_BOT)
    if member.get('user',{}).get('id')!=ANTI_BOT:raise BridgeError(403,'Anti-nuke member scope mismatch')
    br=[lookup[r] for r in member.get('roles',()) if r in lookup]
    top=max((r['position'] for r in br),default=-1)
    permissions=int(lookup.get(ANTI_GUILD,{}).get('permissions','0'))
    for r in br:permissions|=int(r.get('permissions','0'))
    audit_ok=False
    try:
        log=client.fetch(base+'/audit-logs',{'action_type':22,'limit':1})
        audit_ok=isinstance(log.get('audit_log_entries'),list)
    except BridgeError:pass
    private=private_mod_log(ANTI_GUILD,client.fetch(base+'/channels'),roles)
    return {'worker':dict(ANTI_HEALTH),'audit_access':audit_ok,'private_mod_log':private,
            'manage_roles':bool(permissions&(ANTI_MANAGE_ROLES|ANTI_ADMIN)),'bot_top_position':top,
            'bot_top_roles':[r['name'] for r in br if r['position']==top],
            'mod_roles':[{'id':r['id'],'name':r['name'],'position':r['position'],
                          'ban_or_admin':bool(int(r.get('permissions','0'))&(ANTI_BAN|ANTI_ADMIN)),
                          'manageable':not r.get('managed') and r['position']<top and bool(permissions&(ANTI_MANAGE_ROLES|ANTI_ADMIN))}
                         for r in roles if r['id'] in ANTI_MOD_ROLES],
            'threshold':ANTI_THRESHOLD,'window_seconds':ANTI_WINDOW,'poll_seconds':ANTI_POLL}

def anti_bursts(entries,now,started):
    # Audit log attributes the action; count distinct target IDs, never free text.
    groups={}
    for e in entries:
        uid=e.get('user_id');target=e.get('target_id');stamp=snowflake_seconds(e.get('id'))
        if e.get('action_type')!=22 or stamp is None or stamp<max(started,now-ANTI_WINDOW) or stamp>now+5:continue
        if not isinstance(uid,str) or not SNOWFLAKE.fullmatch(uid) or uid==ANTI_BOT:continue
        if not isinstance(target,str) or not SNOWFLAKE.fullmatch(target):continue
        groups.setdefault(uid,{})[target]=e['id']
    return {uid:targets for uid,targets in groups.items() if len(targets)>=ANTI_THRESHOLD}

def anti_removal_plan(roles,bot_member,target,uid,owner):
    lookup={r['id']:r for r in roles}
    if uid==owner or uid==ANTI_BOT or target.get('user',{}).get('id')!=uid or target.get('user',{}).get('bot'):
        return [],'protected_account'
    tr=set(target.get('roles',()))
    if tr&ANTI_EXEMPT_ROLES:return [],'protected_leadership'
    actor_roles=set(bot_member.get('roles',()))
    if not tr<=set(lookup) or not actor_roles<=set(lookup):return [],'role_state_changed'
    highest=max((lookup[r]['position'] for r in actor_roles),default=-1)
    target_top=max((lookup[r]['position'] for r in tr),default=0)
    actor_perms=int(lookup.get(ANTI_GUILD,{}).get('permissions','0'))
    for rid in actor_roles:actor_perms|=int(lookup[rid].get('permissions','0'))
    if target_top>=highest or not actor_perms&(ANTI_MANAGE_ROLES|ANTI_ADMIN):return [],'hierarchy_or_permission'
    candidates=[rid for rid in sorted(tr&ANTI_MOD_ROLES) if not lookup[rid].get('managed') and int(lookup[rid].get('permissions','0'))&(ANTI_BAN|ANTI_ADMIN)]
    if not candidates:return [],'no_eligible_moderator_role'
    return candidates,'eligible'

def anti_handle_burst(writer,g,uid,targets):
    if g['id']!=ANTI_GUILD or writer.bot_id!=ANTI_BOT:raise BridgeError(403,'Anti-nuke scope mismatch')
    if uid==g.get('owner_id') or uid==ANTI_BOT:return {'ignored':True}
    client=writer.client;base='/guilds/'+ANTI_GUILD
    roles=client.fetch(base+'/roles');channels=client.fetch(base+'/channels')
    if not private_mod_log(ANTI_GUILD,channels,roles):raise BridgeError(409,'Private moderation log unavailable; no roles changed')
    owner=sf(g.get('owner_id'))
    bot=client.fetch(base+'/members/'+ANTI_BOT)
    if bot.get('user',{}).get('id')!=ANTI_BOT:raise BridgeError(403,'Anti-nuke bot identity mismatch')
    try:target=client.fetch(base+'/members/'+uid)
    except BridgeError as e:
        if e.status!=404:raise
        target={}
    candidates,reason=anti_removal_plan(roles,bot,target,uid,owner)
    # Owner is notified in the verified private log before any restrictive action.
    logbase='/channels/'+BOA_MOD_LOG+'/messages'
    lines=['<@'+owner+'> ⚠️ **BOA Anti-nuke: серия банов**','Исполнитель: <@'+uid+'>. За короткий промежуток: '+str(len(targets))+' разных участников.',
           'ID записей журнала: '+', '.join(sorted(targets.values(),key=int)[:12]),
           'Проверка полномочий: '+('подходящие роли модерации найдены; пытаюсь временно снять' if candidates else 'автоматическое снятие недоступно; нужна ручная проверка ('+reason+')')+'.']
    content='\n'.join(lines)
    alert=writer.send(logbase,'POST',{'content':content,'allowed_mentions':{'parse':[],'users':[owner]},'nonce':'anti-'+max(targets.values(),key=int),'enforce_nonce':True})
    mid=sf(alert.get('id'))
    removed=[];failed=[]
    for rid in candidates:
        try:writer.send(base+'/members/'+uid+'/roles/'+rid,'DELETE',None);removed.append(rid)
        except BridgeError:failed.append(rid)
    verified=[];residual=None
    if candidates:
        try:
            after=client.fetch(base+'/members/'+uid)
            remaining=set(after.get('roles',[]));verified=[rid for rid in removed if rid not in remaining]
            lookup={r['id']:int(r.get('permissions','0')) for r in client.fetch(base+'/roles')}
            perms=lookup.get(ANTI_GUILD,0)
            for rid in remaining:perms|=lookup.get(rid,0)
            residual=bool(perms&(ANTI_ADMIN|ANTI_BAN))
        except BridgeError:pass
    verdict='\n\nСнятые и проверенные роли: '+(', '.join('<@&'+r+'>' for r in verified) if verified else 'нет')+'.'
    if failed or set(removed)!=set(verified):verdict+=' Не все изменения подтвердились.'
    if residual is True:verdict+=' **Права на бан остались через другие роли!**'
    if candidates and residual is None:verdict+=' Остаточные права не удалось проверить.'
    verdict+=' Возврат прав только вручную после проверки владельцем; баны автоматически не отменяются.'
    try:writer.send(logbase+'/'+mid,'PATCH',{'content':content+verdict,'allowed_mentions':{'parse':[]}})
    except BridgeError:pass
    return {'alert_id':mid,'removed':verified,'residual_ban':residual,'reason':reason}

def anti_nuke_worker(writer):
    ANTI_HEALTH['enabled']=True
    started=time.time();last_alert={};g=None
    while True:
        try:
            if g is None:
                g=writer.scope()
                if g.get('id')!=ANTI_GUILD or writer.bot_id!=ANTI_BOT:raise BridgeError(403,'Anti-nuke scope mismatch')
            data=writer.client.fetch('/guilds/'+ANTI_GUILD+'/audit-logs',{'action_type':22,'limit':100})
            entries=data.get('audit_log_entries')
            if not isinstance(entries,list):raise BridgeError(503,'Audit log response unavailable')
            now=time.time()
            for uid,targets in anti_bursts(entries,now,started).items():
                if uid==g.get('owner_id') or now-last_alert.get(uid,0)<60:continue
                try:
                    result=anti_handle_burst(writer,g,uid,targets)
                    last_alert[uid]=now;ANTI_HEALTH['incidents']+=1
                except BridgeError:
                    # Fail closed, back off before another attempt; never blind mass removal.
                    last_alert[uid]=now;raise
            ANTI_HEALTH['last_ok']=dt.datetime.now(dt.timezone.utc).isoformat();ANTI_HEALTH['last_error']=None
            last_alert={k:v for k,v in last_alert.items() if now-v<300}
            time.sleep(ANTI_POLL)
        except BridgeError as exc:
            ANTI_HEALTH['last_error']='Discord/guard check unavailable ('+str(exc.status)+')'
            g=None;time.sleep(30 if exc.status in (403,429) else 10)
        except Exception:
            ANTI_HEALTH['last_error']='Guard check unavailable';g=None;time.sleep(15)

def main():
    token=os.environ['DISCORD_BOT_TOKEN']; secret=os.environ['BOA_BRIDGE_SECRET']
    if len(secret)<32: raise ValueError('Bridge credential must contain at least 32 characters')
    client=DiscordRead(token,os.getenv('BOA_GUILD_ID',''),os.getenv('BOA_INVITE_CODE',''),os.getenv('BOA_GUILD_NAME','BONES OF ADAM'))
    write_secret=os.getenv('BOA_WRITE_SECRET','')
    writer=None
    if write_secret:
        if len(write_secret)<32 or hmac.compare_digest(write_secret,secret): raise ValueError('Separate strong write credential required')
        writer=DiscordWrite(client,os.getenv('BOA_BOT_ID',''),
            os.getenv('BOA_WRITE_TEXT_CHANNELS','').split(','),os.getenv('BOA_WRITE_VOICE_CHANNELS','').split(','),os.getenv('BOA_WRITE_ROLES','').split(','))
    if writer and os.getenv('BOA_WINTER_ENABLED')=='true' and dt.datetime.now(dt.timezone.utc)<=WINTER_END+dt.timedelta(seconds=120):
        threading.Thread(target=winter_worker,args=(writer,),daemon=True).start()
    if writer and os.getenv('BOA_ANTINUKE_ENABLED')=='true':
        threading.Thread(target=anti_nuke_worker,args=(writer,),daemon=True).start()
    ThreadingHTTPServer(('0.0.0.0',int(os.getenv('PORT','8080'))),handler_factory(client,secret,writer,write_secret)).serve_forever()

if __name__=='__main__': main()
