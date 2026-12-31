import unittest,copy
from bridge import DiscordWrite,BridgeError
G='1542916735613673482';B='1543059170717343764';C='1583791064026714213';S='1583792905565511845';M='123456789012345678';P='/v1/write/terrarium-guide'
class Client:
 def __init__(self):
  self.source={'id':S,'content':'!list !adopt !my !unadopt !bio !tree !status !chronicle https://digital-terrarium-production.up.railway.app/','pinned':True};self.m=None;self.calls=[]
 def guild(self):return {'id':G}
 def check_channel(self,g,cid):assert cid==C
 def fetch(self,path,query=None):
  if path=='/users/@me':return {'id':B,'bot':True}
  if path.endswith('/messages/'+S):return copy.deepcopy(self.source)
  if path.endswith('/messages/'+M):return copy.deepcopy(self.m)
  if path.endswith('/messages/pins'):return {'items':[{'message':self.source}]+([{'message':self.m}] if self.m and self.m['pinned'] else [])}
  if path.endswith('/messages'):return [copy.deepcopy(self.m)] if self.m else []
  raise AssertionError(path)
 def send(self,path,method,data):
  self.calls.append((path,method))
  if method=='POST':
   self.m={'id':M,'author':{'id':B},'components':copy.deepcopy(data['components']),'pinned':False};return self.m
  assert path.endswith('/messages/pins/'+M);self.m['pinned']=True
class TestGuide(unittest.TestCase):
 def test_publish_pin_dedupe(self):
  c=Client();w=DiscordWrite(c,B,[],[],[],send=c.send)
  p=w.route(P,{'dry_run':True});self.assertEqual(c.calls,[]);self.assertIsNone(p['already_sent'])
  r=w.route(P,{'dry_run':False});self.assertTrue(r['verified']);self.assertTrue(r['pinned']);self.assertTrue(c.source['pinned'])
  self.assertTrue(w.route(P,{'dry_run':False})['pinned']);self.assertEqual([x[1] for x in c.calls],['POST','PUT'])
 def test_changed_source_refuses_to_publish(self):
  c=Client();c.source['pinned']=False;w=DiscordWrite(c,B,[],[],[],send=c.send)
  with self.assertRaises(BridgeError):w.route(P,{'dry_run':False})
  self.assertEqual(c.calls,[])
