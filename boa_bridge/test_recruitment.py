import copy,unittest
from bridge import DiscordWrite,BridgeError
G='1542916735613673482';B='1543059170717343764';C='1543070807637360671';T='1583591529451360389';W='123456789012345678';M='123456789012345679';N='123456789012345680'
SEC=['## STAFF RECRUITMENT 骨','## EVENT HOST\nЗадачи и условия']
class Client:
 def __init__(self):self.rows=[{'id':M,'webhook_id':W,'author':{'username':'ANNOUNCEMENTS'},'components':[{'type':17,'accent_color':123,'components':[{'type':10,'content':'Original'}]}]}];self.calls=[]
 def guild(self):return {'id':G}
 def check_channel(self,g,cid):assert cid in [C,T]
 def fetch(self,path,query=None):
  if path=='/users/@me':return {'id':B,'bot':True}
  if path=='/channels/'+C+'/messages':return copy.deepcopy(self.rows)
  if path=='/channels/'+T+'/messages':return [{'id':M,'components':[{'type':1,'components':[{'type':2,'label':'Create ticket'}]}]}]
  if path=='/webhooks/'+W:return {'id':W,'channel_id':C,'guild_id':G,'token':'a'*25}
  if path=='/channels/'+C+'/messages/'+N:return copy.deepcopy(self.rows[0])
  if path.endswith('/messages/1587875919526371362'):raise BridgeError(404,'missing')
  raise AssertionError(path)
 def _fetch(self,path,query,auth,method,payload):
  assert not auth and method=='POST' and payload['flags']==32768 and payload['allowed_mentions']=={'parse':[]};self.calls.append('post');m={'id':N,'author':{'username':'ANNOUNCEMENTS'},'webhook_id':W,'components':payload['components']};self.rows.insert(0,m);return m
 def send(self,path,method,payload):assert path.startswith('/channels/'+C+'/messages/'+N+'/reactions/') and method=='PUT';self.calls.append('seed')
class RecruitmentTests(unittest.TestCase):
 def test_dry_style_actual_and_dedup(self):
  c=Client();w=DiscordWrite(c,B,[C],[],[],send=c.send);p='/v1/write/recruitment-card';body={'dry_run':True,'sections':SEC}
  plan=w.route(p,body);self.assertEqual(plan['mode'],'existing_webhook');self.assertEqual(plan['accent'],123);self.assertEqual(plan['ticket_panels'][0]['components'],['Create ticket']);self.assertEqual(c.calls,[])
  r=w.route(p,dict(body,dry_run=False));self.assertTrue(r['verified']);self.assertTrue(r['reaction_seeded']);self.assertEqual(c.calls,['post','seed']);self.assertTrue(w.route(p,dict(body,dry_run=False))['already_sent']);self.assertEqual(c.calls,['post','seed'])
 def test_role_post_must_be_scoped(self):
  c=Client();w=DiscordWrite(c,B,[],[],[],send=c.send)
  with self.assertRaises(BridgeError):w.route('/v1/write/recruitment-card',{'dry_run':False,'sections':SEC})
  self.assertEqual(c.calls,[])
