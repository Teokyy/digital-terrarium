import unittest,copy
from bridge import DiscordWrite,winter_claim_once,WINTER_NAME,WINTER_COLOR,WINTER_SECTIONS,WINTER_CID,BridgeError
G='1542916735613673482';B='1543059170717343764';R='123456789012345678';BR='123456789012345679';M='123456789012345680';U='123456789012345681';V='123456789012345682'
class Client:
 def __init__(self):self.roles=[{'id':BR,'name':'Bot','permissions':'8','managed':True,'position':80}];self.post=None;self.calls=[];self.members=[{'user':{'id':U},'roles':[]},{'user':{'id':V},'roles':[]},{'user':{'id':B,'bot':True},'roles':[BR]}]
 def guild(self): return {'id':G}
 def check_channel(self,g,cid):assert cid==WINTER_CID
 def fetch(self,path,query=None):
  if path=='/users/@me':return {'id':B,'bot':True}
  if path=='/guilds/'+G+'/roles':return copy.deepcopy(self.roles)
  if path=='/guilds/'+G+'/members/'+B:return self.members[-1]
  if path=='/guilds/'+G+'/members':return copy.deepcopy(self.members)
  if path.endswith('/messages'):return [copy.deepcopy(self.post)] if self.post else []
  if '/reactions/' in path:return [{'id':U},{'id':B,'bot':True}]
  if path.endswith('/messages/'+M):return copy.deepcopy(self.post)
  raise AssertionError(path)
 def send(self,path,method,payload):
  if path=='/guilds/'+G+'/roles':
   assert payload['permissions']=='0' and not payload['mentionable'];self.calls.append('role');role={'id':R,'position':1,**payload};self.roles.append(role);return role
  if method=='POST':
   assert payload['flags']==32768;self.calls.append('post');self.post={'id':M,'author':{'id':B},'components':payload['components']};return self.post
  if '/reactions/' in path:self.calls.append('seed');return
  if '/members/' in path:assert '/'+U+'/roles/'+R in path;self.members[0]['roles'].append(R);self.calls.append('grant');return
  raise AssertionError(path)
class WinterTests(unittest.TestCase):
 def test_create_and_claim_only_reactors(self):
  c=Client();w=DiscordWrite(c,B,[WINTER_CID],[],[],send=c.send);p='/v1/write/winter-card';self.assertIsNone(w.route(p,{'dry_run':True})['existing_role']);self.assertEqual(c.calls,[]);r=w.route(p,{'dry_run':False});self.assertTrue(r['verified']);self.assertEqual(c.calls,['role','post','seed']);self.assertEqual(winter_claim_once(w)['granted'],1);self.assertEqual(c.members[0]['roles'],[R]);self.assertEqual(c.members[1]['roles'],[]);self.assertEqual(winter_claim_once(w)['granted'],0)
 def test_protected_role_fails_closed(self):
  c=Client();c.roles.append({'id':R,'name':WINTER_NAME,'position':1,'permissions':'8'});w=DiscordWrite(c,B,[WINTER_CID],[],[],send=c.send)
  with self.assertRaises(BridgeError):w.route('/v1/write/winter-card',{'dry_run':False});self.assertEqual(c.calls,[])
