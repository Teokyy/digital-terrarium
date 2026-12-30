import copy,unittest
from bridge import DiscordWrite, BridgeError
G='1542916735613673482';B='1543059170717343764';C='1568700653864489231';O='1568770726629216327';N='1587864047938830416';W='123456789012345678'
class Client:
 def __init__(self,webhook=True):
  self.old={'id':O,'webhook_id':W,'components':[{'type':17,'accent_color':123,'components':[{'type':10,'content':'Original'}]}]};self.own={'id':N,'author':{'id':B},'content':'old'};self.hook=webhook;self.calls=[]
 def guild(self): return {'id':G}
 def check_channel(self,g,cid): assert cid==C
 def channels(self,g): return [{'id':C}]
 def fetch(self,path):
  if path=='/users/@me': return {'id':B,'bot':True}
  if path.endswith('/messages/'+O):return copy.deepcopy(self.old)
  if path.endswith('/messages/'+N):
   if self.own is None:raise BridgeError(404,'missing')
   return copy.deepcopy(self.own)
  if path=='/webhooks/'+W: return {'id':W,'channel_id':C,'guild_id':G,'token':'a'*24 if self.hook else ''}
  raise AssertionError(path)
 def _fetch(self,path,query,auth,method,payload):
  assert path.endswith('/messages/'+O) and auth is False and method=='PATCH';self.calls.append('webhook edit');self.old['components']=copy.deepcopy(payload['components'])
 def send(self,path,method,payload):
  assert path.endswith('/messages/'+N)
  if method=='DELETE':self.calls.append('own delete');self.own=None
  elif method=='PATCH':self.calls.append('own edit');self.own.update(payload)
  else:raise AssertionError(method)
class NavigatorTests(unittest.TestCase):
 def test_original_and_remove_own_after_verify(self):
  c=Client();w=DiscordWrite(c,B,[C],[],[],send=c.send);p='/v1/write/repair-navigator';body={'dry_run':True,'sections':['## New section']}
  self.assertEqual(w.route(p,body)['mode'],'original_card');self.assertEqual(c.calls,[])
  self.assertTrue(w.route(p,dict(body,dry_run=False))['verified']);self.assertEqual(c.calls,['webhook edit','own delete']);self.assertEqual(c.old['components'][0]['components'][0]['content'],'Original')
 def test_fallback(self):
  c=Client(False);w=DiscordWrite(c,B,[C],[],[],send=c.send);r=w.route('/v1/write/repair-navigator',{'dry_run':False,'sections':['## New section']});self.assertTrue(r['verified']);self.assertEqual(c.calls,['own edit']);self.assertEqual(c.own['embeds'][0]['color'],123)
 def test_other_authorship_denied(self):
  c=Client();c.own['author']['id']=W;w=DiscordWrite(c,B,[C],[],[],send=c.send)
  with self.assertRaises(BridgeError):w.route('/v1/write/repair-navigator',{'dry_run':False,'sections':['new']})
  self.assertEqual(c.calls,[])
