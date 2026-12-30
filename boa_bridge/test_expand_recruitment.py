import copy,unittest
from bridge import DiscordWrite,BridgeError
G='1542916735613673482';B='1543059170717343764';C='1543070807637360671';M='1587876566778773605';W='123456789012345678'
P='/v1/write/expand-recruitment'
class Client:
 def __init__(self):
  self.m={'id':M,'webhook_id':W,'author':{'id':W},'components':[{'type':17,'accent_color':0x800000,'components':[{'type':10,'content':'## STAFF RECRUITMENT 骨'},{'type':10,'content':'EVENT HOST & OPERATOR'},{'type':10,'content':'📩 Подай заявку'}]}],'reactions':[{'emoji':{'name':'📩'},'count':3}]};self.calls=0
 def guild(self):return {'id':G}
 def check_channel(self,g,cid):assert cid==C
 def fetch(self,path,query=None):
  if path=='/users/@me':return {'id':B,'bot':True}
  if path=='/channels/'+C+'/messages/'+M:return copy.deepcopy(self.m)
  if path=='/webhooks/'+W:return {'id':W,'channel_id':C,'guild_id':G,'token':'a'*25}
  raise AssertionError(path)
 def _fetch(self,path,query,auth,method,payload):
  assert path.endswith('/messages/'+M) and not auth and method=='PATCH' and payload['allowed_mentions']=={'parse':[]}
  self.calls+=1;self.m['components']=copy.deepcopy(payload['components'])
class TestExpand(unittest.TestCase):
 def test_dry_then_edit_preserves_card_and_reactions(self):
  c=Client();w=DiscordWrite(c,B,[C],[],[])
  preview=w.route(P,{'dry_run':True});self.assertEqual(c.calls,0);self.assertEqual(preview['before'][-1],preview['after'][-1]);self.assertEqual(preview['before'][1],preview['after'][1])
  result=w.route(P,{'dry_run':False,'expected_digest':preview['expected_digest']});self.assertTrue(result['verified']);self.assertEqual(result['reaction_count'],3);self.assertEqual(c.calls,1)
  p=w.route(P,{'dry_run':True});self.assertTrue(w.route(P,{'dry_run':False,'expected_digest':p['expected_digest']})['already_updated']);self.assertEqual(c.calls,1)
 def test_changed_card_blocked(self):
  c=Client();w=DiscordWrite(c,B,[C],[],[])
  p=w.route(P,{'dry_run':True});c.m['components'][0]['components'][1]['content']='changed'
  with self.assertRaises(BridgeError):w.route(P,{'dry_run':False,'expected_digest':p['expected_digest']})
  self.assertEqual(c.calls,0)
