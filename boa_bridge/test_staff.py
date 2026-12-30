import unittest,copy
from bridge import DiscordWrite,BridgeError
G='1542916735613673482';B='1543059170717343764';BR='1543061049228533867';U='866715727608414269';D='533307079545585674';R1='1543065513498779648';R2='1568702986119807026';DM='1568781680414564502'
class Client:
 def __init__(self):self.roles=[{'id':BR,'position':81,'permissions':'8','managed':True,'name':'Bot'},{'id':R1,'position':84,'permissions':'0','name':'MODER'},{'id':R2,'position':88,'permissions':str(1<<40),'name':'WARDEN'},{'id':DM,'position':38,'permissions':'0','name':'Dungeon Master'}];self.members={U:{'user':{'id':U,'username':'_exclusive44'},'roles':[]},D:{'user':{'id':D,'username':'superdrocher228'},'roles':[]},B:{'roles':[BR]}};self.calls=[]
 def guild(self):return {'id':G}
 def fetch(self,path):
  if path=='/users/@me':return {'id':B,'bot':True}
  if path.endswith('/roles'):return copy.deepcopy(self.roles)
  return copy.deepcopy(self.members[path.rsplit('/',1)[1]])
 def send(self,path,method,payload):
  self.calls.append(path);assert method=='PUT' and payload is None;_,_,_,uid,_,rid=path.strip('/').split('/');self.members[uid]['roles'].append(rid)
class StaffTests(unittest.TestCase):
 def test_moderator_hierarchy_and_dm_grant(self):
  c=Client();w=DiscordWrite(c,B,[],[],[],send=c.send);p='/v1/write/approved-staff';r=w.route(p,{'target':'moderator','dry_run':False});self.assertTrue(all(x['state']=='blocked_hierarchy' for x in r['roles']));self.assertEqual(c.calls,[])
  plan=w.route(p,{'target':'dungeon_master','dry_run':True});self.assertEqual(plan['roles'][0]['state'],'allowed');self.assertEqual(c.calls,[]);r=w.route(p,{'target':'dungeon_master','dry_run':False});self.assertEqual(r['roles'][0]['state'],'granted');self.assertEqual(c.members[D]['roles'],[DM]);self.assertEqual(len(c.calls),1)
 def test_admin_role_denied(self):
  c=Client();c.roles[-1]['permissions']='8';w=DiscordWrite(c,B,[],[],[],send=c.send);r=w.route('/v1/write/approved-staff',{'target':'dungeon_master','dry_run':False});self.assertEqual(r['roles'][0]['state'],'blocked_permissions');self.assertEqual(c.calls,[])
