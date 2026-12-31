import base64, unittest
from unittest.mock import patch
from types import SimpleNamespace
from bridge import DiscordWrite, BridgeError
G='1542916735613673482'; B='1543059170717343764'; C='1543070807637360671'; M='1588200000000000000'; R='/v1/write/new-year-2027'
class Client:
 def __init__(self): self.sent=None; self.calls=0
 def guild(self): return {'id':G}
 def check_channel(self,g,cid): assert cid==C
 def fetch(self,path,params=None):
  if path=='/users/@me':return {'id':B,'bot':True}
  if path=='/channels/'+C:return {'guild_id':G,'type':0}
  if path=='/channels/'+C+'/messages':return [self.sent] if self.sent else []
  if path=='/channels/'+C+'/messages/'+M:return self.sent
  raise AssertionError(path)
 def post_new_year_png(self,cid,payload,png):
  self.calls+=1;assert cid==C and payload['allowed_mentions']=={'parse':[]};self.sent={'id':M,'author':{'id':B},'content':payload['content'],'attachments':[{'filename':'BOA-2027.png','size':len(png)}]};return self.sent
class TestHoliday(unittest.TestCase):
 def test_valid_dry_run_and_idempotent_send(self):
  c=Client(); w=DiscordWrite(c,B,[C],[],[]); b={'dry_run':True,'content':'approved fixture','png_base64':base64.b64encode(b'x'*2557820).decode()}
  def fake_digest(data):return SimpleNamespace(hexdigest=lambda: '97c6b7415abdd8c172dd125186e592a08126c891ab0d15ba1f706c3a7dc5b9e0' if len(data)==2557820 else '058f29817ea36886eec7e51e7c171d2096debb7f4d686267924b828596936e43')
  with patch('bridge.hashlib.sha256',side_effect=fake_digest):
   self.assertTrue(w.route(R,b)['dry_run']);self.assertEqual(c.calls,0);b['dry_run']=False
   self.assertTrue(w.route(R,b)['attachment_verified']);self.assertTrue(w.route(R,b)['already_sent']);self.assertEqual(c.calls,1)
 def test_unapproved_message_rejected(self):
  c=Client(); w=DiscordWrite(c,B,[C],[],[])
  with self.assertRaises(BridgeError):w.route(R,{'dry_run':False,'content':'not approved','png_base64':'eA=='})
  self.assertEqual(c.calls,0)
