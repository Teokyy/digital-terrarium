import unittest, copy
from bridge import anti_bursts, anti_removal_plan, anti_handle_burst, DiscordWrite, BridgeError, ANTI_GUILD, ANTI_BOT, ANTI_BAN, ANTI_ADMIN, ANTI_MANAGE_ROLES, DISCORD_EPOCH, BOA_MOD_LOG
OWNER='123456789012345678';MOD='123456789012345679';BROLE='123456789012345680';OTHER='123456789012345681';W='1568702986119807026';DIRECTOR='1543065515356983326'
def rid(pos,x=0):
 return str(((int(pos*1000)-DISCORD_EPOCH)<<22)+x)
def sample(now,actor=MOD,count=4,same=False):
 return [{'id':rid(now-i,i),'action_type':22,'user_id':actor,'target_id':str(223456789012345678+(0 if same else i))} for i in range(count)]
def role(id,pos,perm):return {'id':id,'position':pos,'permissions':str(perm),'managed':False}
def member(uid,roles,bot=False):return {'user':{'id':uid,'bot':bot},'roles':roles}
def roles():return [role(ANTI_GUILD,0,0),role(BROLE,100,ANTI_MANAGE_ROLES),role(W,80,ANTI_BAN),role(OTHER,5,0),role(DIRECTOR,90,ANTI_ADMIN)]
class Client:
 def __init__(self):self.roles=roles();self.target=member(MOD,[W,OTHER]);self.calls=[]
 def fetch(self,path,query=None):
  if path.endswith('/roles'):return copy.deepcopy(self.roles)
  if path.endswith('/channels'):return [{'id':BOA_MOD_LOG,'type':0,'permission_overwrites':[{'id':ANTI_GUILD,'type':0,'deny':str(1<<10),'allow':'0'}]}]
  if path.endswith('/members/'+ANTI_BOT):return member(ANTI_BOT,[BROLE],True)
  if path.endswith('/members/'+MOD):return copy.deepcopy(self.target)
  raise AssertionError(path)
 def send(self,path,method,payload):
  self.calls.append((path,method,payload))
  if method=='POST':return {'id':'123456789012345682'}
  if method=='DELETE':self.target['roles'].remove(path.rsplit('/',1)[1])
  return None
class TestAnti(unittest.TestCase):
 def test_distinct_recent_attributed_bans_only(self):
  now=1798696000
  self.assertFalse(anti_bursts(sample(now,count=3),now,now-90))
  self.assertFalse(anti_bursts(sample(now,same=True),now,now-90))
  self.assertFalse(anti_bursts(sample(now-31),now,now-90))
  self.assertFalse(anti_bursts(sample(now-5),now,now-4))
  self.assertFalse(anti_bursts(sample(now,actor=ANTI_BOT),now,now-90))
  self.assertEqual(len(anti_bursts(sample(now),now,now-90)[MOD]),4)
 def test_eligible_only_exact_mod_role(self):
  rs=roles();bot=member(ANTI_BOT,[BROLE],True)
  self.assertEqual(anti_removal_plan(rs,bot,member(MOD,[W,OTHER]),MOD,OWNER),([W],'eligible'))
  self.assertFalse(anti_removal_plan(rs,bot,member(MOD,[W,DIRECTOR]),MOD,OWNER)[0])
  self.assertFalse(anti_removal_plan(rs,bot,member(MOD,[W],True),MOD,OWNER)[0])
  self.assertFalse(anti_removal_plan(rs,bot,member(OWNER,[W]),OWNER,OWNER)[0])
  rs[1]['position']=70
  self.assertEqual(anti_removal_plan(rs,bot,member(MOD,[W]),MOD,OWNER),([],'hierarchy_or_permission'))
 def test_alert_then_remove_then_readback_without_bans(self):
  c=Client();w=DiscordWrite(c,ANTI_BOT,[],[],[],send=c.send);now=1798696000
  r=anti_handle_burst(w,{'id':ANTI_GUILD,'owner_id':OWNER},MOD,anti_bursts(sample(now),now,now-90)[MOD])
  self.assertEqual(r['removed'],[W]);self.assertEqual(c.target['roles'],[OTHER]);self.assertFalse(r['residual_ban'])
  self.assertEqual([x[1] for x in c.calls],['POST','DELETE','PATCH'])
  self.assertTrue(c.calls[1][0].endswith('/roles/'+W));self.assertEqual(c.calls[0][2]['allowed_mentions']['users'],[OWNER])
 def test_high_role_alert_only(self):
  c=Client();c.roles[1]['position']=70;w=DiscordWrite(c,ANTI_BOT,[],[],[],send=c.send);now=1798696000
  r=anti_handle_burst(w,{'id':ANTI_GUILD,'owner_id':OWNER},MOD,anti_bursts(sample(now),now,now-90)[MOD])
  self.assertEqual(r['reason'],'hierarchy_or_permission');self.assertEqual(r['removed'],[]);self.assertEqual([x[1] for x in c.calls],['POST','PATCH'])
