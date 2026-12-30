import unittest
from bridge import DiscordWrite, BridgeError
G='1542916735613673482';B='1543059170717343764';V='1543070827346395188';E='1568716560498163712';T='1568718073198809099';X='1543070801442639952';Y='1543070810045157466';Z='1568715295554543626'
class Client:
 def __init__(self):self.categories=[X,Y,V,Z,E,T];self.calls=[]
 def guild(self): return {'id':G}
 def fetch(self,path):
  if path=='/users/@me':return {'id':B,'bot':True}
  raise AssertionError(path)
 def channels(self,g): return [{'id':x,'type':4,'position':i} for i,x in enumerate(self.categories)]
 def send(self,path,method,payload):
  self.calls.append((path,method,payload)); assert path=='/guilds/'+G+'/channels' and method=='PATCH'
  assert all(set(r)=={'id','position'} for r in payload)
  positions={x:i for i,x in enumerate(self.categories)};positions.update({r['id']:r['position'] for r in payload});self.categories.sort(key=lambda x:positions[x])
class CategoryTests(unittest.TestCase):
 def test_reorder(self):
  c=Client(); w=DiscordWrite(c,B,[],[],[],send=c.send);p='/v1/write/reorder-boa-categories'
  plan=w.route(p,{'dry_run':True});self.assertEqual(plan['after'],[X,Y,E,T,V,Z]);self.assertEqual(c.calls,[])
  result=w.route(p,{'dry_run':False});self.assertTrue(result['verified']);self.assertEqual(c.categories,[X,Y,E,T,V,Z]);self.assertEqual(len(c.calls),1)
  w.route(p,{'dry_run':False});self.assertEqual(len(c.calls),1)
 def test_wrong_category_missing_denied(self):
  c=Client();c.categories.remove(T);w=DiscordWrite(c,B,[],[],[],send=c.send)
  with self.assertRaises(BridgeError):w.route('/v1/write/reorder-boa-categories',{'dry_run':False})
  self.assertEqual(c.calls,[])
