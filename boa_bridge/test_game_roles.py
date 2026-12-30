import copy,unittest
from bridge import DiscordWrite,BridgeError
G='1542916735613673482';B='1543059170717343764';C='1543070806139998229';M='1568969442145210470';W='123456789012345678'
IDS=['1543065460713594910','1543065462408085610','1543065464039809046','1543065467256574045','1543065468611330201','1543065469983002745','1543065472025497660','1543065474923897043','1543065476253360210','1543065477272834051','1543065478765748254','1543065479948533881','1543065481307627610']
class Client:
 def __init__(self):
  self.m={'id':M,'webhook_id':W,'author':{'id':W},'components':[{'type':17,'accent_color':0x800000,'components':[{'type':10,'content':'Original roles'}]}]};self.calls=[]
  options=[{'id':str(100+i),'title':'Game'+str(i),'description':None,'role_ids':[rid],'channel_ids':[],'emoji':{'name':'🎮','id':None,'animated':False}} for i,rid in enumerate(IDS)]
  self.ob={'enabled':True,'mode':0,'default_channel_ids':['one','two'],'prompts':[{'id':'other','title':'Other','type':0,'options':[],'required':True,'single_select':True,'in_onboarding':True},{'id':'games','title':'В какие игры вы играете?','type':0,'options':options,'required':False,'single_select':True,'in_onboarding':False}]}
 def guild(self):return {'id':G}
 def check_channel(self,g,cid):assert cid==C
 def fetch(self,path,query=None):
  if path=='/users/@me':return {'id':B,'bot':True}
  if path=='/guilds/'+G+'/onboarding':return copy.deepcopy(self.ob)
  if path=='/channels/'+C+'/messages/'+M:return copy.deepcopy(self.m)
  if path=='/channels/'+C+'/messages':return [copy.deepcopy(self.m)]
  if path=='/webhooks/'+W:return {'id':W,'channel_id':C,'guild_id':G,'token':'a'*25}
  raise AssertionError(path)
 def _fetch(self,path,query=None,auth=True,method='GET',payload=None):
  if path=='/guilds/'+G+'/onboarding':
   assert method=='PUT' and set(payload)=={'prompts'};self.calls.append('onboarding');self.ob['prompts']=copy.deepcopy(payload['prompts']);return self.ob
  assert path.endswith('/messages/'+M) and not auth and method=='PATCH';self.calls.append('card');self.m['components']=copy.deepcopy(payload['components'])
class Tests(unittest.TestCase):
 def test_game_prompt_only(self):
  c=Client();w=DiscordWrite(c,B,[],[],[]);p='/v1/write/game-onboarding';other=copy.deepcopy(c.ob['prompts'][0]);before=copy.deepcopy(c.ob['default_channel_ids'])
  x=w.route(p,{'dry_run':True});self.assertEqual(c.calls,[]);r=w.route(p,{'dry_run':False,'expected_digest':x['expected_digest']});self.assertTrue(r['verified']);self.assertEqual(c.ob['prompts'][0],other);self.assertEqual(c.ob['default_channel_ids'],before);self.assertFalse(c.ob['prompts'][1]['single_select']);self.assertTrue(c.ob['prompts'][1]['in_onboarding'])
 def test_guide_appends_and_idempotent(self):
  c=Client();w=DiscordWrite(c,B,[],[],[]);p='/v1/write/game-role-guide';x=w.route(p,{'dry_run':True});self.assertEqual(c.calls,[]);r=w.route(p,{'dry_run':False,'expected_digest':x['expected_digest']});self.assertTrue(r['verified']);self.assertEqual(c.m['components'][0]['components'][0]['content'],'Original roles')
  x=w.route(p,{'dry_run':True});r=w.route(p,{'dry_run':False,'expected_digest':x['expected_digest']});self.assertTrue(r['already_updated']);self.assertEqual(c.calls,['card'])
 def test_no_arbitrary_role(self):
  c=Client();c.ob['prompts'][1]['options'][0]['role_ids']=['other'];w=DiscordWrite(c,B,[],[],[])
  with self.assertRaises(BridgeError):w.route('/v1/write/game-onboarding',{'dry_run':True})
  self.assertEqual(c.calls,[])
