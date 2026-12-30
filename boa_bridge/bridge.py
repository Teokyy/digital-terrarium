"""Read-only Discord bridge, scoped to one explicitly configured guild.
Uses only official bot-authenticated GET routes, never the Discord user token.
No external libraries. No token, message, or request-header logging.
"""
import hmac
import json
import os
import re
import time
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

    def _fetch(self, path, query=None, auth=True):
        url = API + path + ('?' + urllib.parse.urlencode(query) if query else '')
        headers = {'User-Agent':'BOAReadBridge/1.0','Accept':'application/json'}
        if auth: headers['Authorization'] = 'Bot ' + self.token
        req = urllib.request.Request(url, headers=headers, method='GET')
        try:
            with urllib.request.urlopen(req, timeout=12) as result:
                return json.load(result)
        except urllib.error.HTTPError as e:
            if e.code in (401,403): raise BridgeError(403, 'Discord bot lacks access or requested privileged intent') from None
            if e.code == 404: raise BridgeError(404, 'Discord resource not found') from None
            if e.code == 429: raise BridgeError(429, 'Discord rate limited this request; retry later') from None
            raise BridgeError(503, 'Discord API request failed') from None
        except (urllib.error.URLError, TimeoutError, ValueError):
            raise BridgeError(503, 'Discord API unavailable') from None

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
        return [{'id':c['id'],'name':c.get('name'),'type':c['type'],'parent_id':c.get('parent_id')} for c in self.fetch('/guilds/'+g['id']+'/channels')]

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
        if path=='/v1/guild': return {k:g.get(k) for k in ('id','name','approximate_member_count')}
        if path=='/v1/roles': return self.roles(g)
        if path=='/v1/channels': return self.channels(g)
        if path=='/v1/role-members': return self.member_roles(g,params.get('role',[]))
        if path=='/v1/events': return [{k:e.get(k) for k in ('id','name','scheduled_start_time','scheduled_end_time','status','user_count')} for e in self.fetch('/guilds/'+g['id']+'/scheduled-events',{'with_user_count':'true'})]
        if path=='/v1/messages': return self.messages(g,one(params,'channel'),int(one(params,'limit','20')))
        if path=='/v1/reactions': return self.reactions(g,one(params,'channel'),one(params,'message'),one(params,'emoji','🎉'))
        raise BridgeError(404,'Unknown read-only route')

def one(p,k,default=''):
    return p.get(k,[default])[0]

ROUTES={'/v1/guild','/v1/roles','/v1/channels','/v1/role-members','/v1/events','/v1/messages','/v1/reactions'}

def handler_factory(client, secret):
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
        def do_POST(self): self.reply(405,{'error':'Read only'})
        do_PUT=do_POST
        do_DELETE=do_POST
        do_PATCH=do_POST
    return Handler

def main():
    token=os.environ['DISCORD_BOT_TOKEN']; secret=os.environ['BOA_BRIDGE_SECRET']
    if len(secret)<32: raise ValueError('Bridge credential must contain at least 32 characters')
    client=DiscordRead(token,os.getenv('BOA_GUILD_ID',''),os.getenv('BOA_INVITE_CODE',''),os.getenv('BOA_GUILD_NAME','BONES OF ADAM'))
    ThreadingHTTPServer(('0.0.0.0',int(os.getenv('PORT','8080'))),handler_factory(client,secret)).serve_forever()

if __name__=='__main__': main()
