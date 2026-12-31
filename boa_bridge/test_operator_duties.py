import unittest
from bridge import DiscordWrite, BridgeError
G='1542916735613673482'; B='1543059170717343764'; U='866715727608414269'; C='123456789012345678'; CH='1543070840789401621'; ROLE='1568701235656130803'; MOD='1543065513498779648'; ROUTE='/v1/write/staff-operator-checkin'; MID='1588200000000000000'
class Client:
 def __init__(self):self.private=True;self.role=True;self.posted=[];self.message=None
 def guild(self):return {'id':G}
 def check_channel(self,g,cid):assert cid==CH
 def fetch(self,path,params=None):
  if path=='/users/@me':return {'id':B,'bot':True}
  if path=='/channels/'+CH:return {'guild_id':G,'parent_id':'1543070838859898880','type':0,'permission_overwrites':[{'id':G,'type':0,'deny':str(1024 if self.private else 0),'allow':'0'},{'id':MOD,'type':0,'allow':'1024','deny':'0'}]}
  if path.endswith('/roles'):return [{'id':MOD,'permissions':'0'}]
  if path.endswith('/members/'+U):return {'user':{'id':U},'roles':[MOD]}
  if path.endswith('/members/'+C):return {'user':{'id':C},'roles':[ROLE] if self.role else []}
  if path.endswith('/messages'):return [self.message] if self.message else []
  if path.endswith('/messages/'+MID):return self.message
  raise AssertionError(path)
 def send(self,path,method,payload):
  assert path=='/channels/'+CH+'/messages' and method=='POST';self.posted.append(payload);self.message={'id':MID,'author':{'id':B},'content':payload['content']};return self.message
class Test(unittest.TestCase):
 def test_scoped_verified_idempotent(self):
  c=Client(); w=DiscordWrite(c,B,[],[],[],send=c.send); self.assertTrue(w.route(ROUTE,{'dry_run':True,'candidate':C,'content':'Confirm Operator responsibilities.','nonce':'test-staff-checkin'})['private_staff_verified']);self.assertFalse(c.posted)
  for _ in range(2):self.assertTrue(w.route(ROUTE,{'dry_run':False,'candidate':C,'content':'Confirm Operator responsibilities.','nonce':'test-staff-checkin'})['verified'])
  self.assertEqual(len(c.posted),1);self.assertEqual(c.posted[0]['allowed_mentions'],{'parse':[],'users':[U]})
 def test_fails_closed(self):
  c=Client();w=DiscordWrite(c,B,[],[],[],send=c.send);c.private=False
  with self.assertRaises(BridgeError):w.route(ROUTE,{'dry_run':False,'candidate':C,'content':'Confirm Operator responsibilities.','nonce':'test-staff-checkin'})
  c.private=True;c.role=False
  with self.assertRaises(BridgeError):w.route(ROUTE,{'dry_run':False,'candidate':C,'content':'Confirm Operator responsibilities.','nonce':'test-staff-checkin'})
  self.assertFalse(c.posted)
