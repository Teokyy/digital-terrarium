import unittest, datetime as dt
from unittest.mock import patch, Mock
from bridge import DiscordWrite, BridgeError
G='1542916735613673482';B='1543059170717343764';C='1585393294207221842';M='1588486056842362890';R='1583239462501097492';U='123456789012345678';N='223456789012345678'
class Today(dt.datetime):
 @classmethod
 def now(cls,tz=None):return cls(2027,1,1,9,30,tzinfo=tz)
class WinnerPing(unittest.TestCase):
 def setUp(self):
  self.client=Mock()
  self.client.guild.return_value={'id':G}
  self.client.member_roles.return_value={R:[{'id':U}]}
  self.payload=None
  def fetch(path,query=None):
   if path=='/users/@me':return {'id':B,'bot':True}
   if path.endswith('/'+M):return {'id':M,'channel_id':C,'author':{'id':B},'content':'**1 место — Инкари: 7 фанатов**'}
   if path.endswith('/messages'):return []
   if path.endswith('/'+N):return {'content':self.payload['content'],'author':{'id':B},'mentions':[{'id':U}]}
   raise AssertionError(path)
  self.client.fetch.side_effect=fetch
  def send(path,method,payload):self.payload=payload;return {'id':N}
  self.send=Mock(side_effect=send)
  self.writer=DiscordWrite(self.client,B,[C],[],[],send=self.send)
  self.path='/v1/write/nitro-race-winner-ping'
 def test_exact_target(self):
  with patch('bridge.dt.datetime',Today):
   self.assertTrue(self.writer.route(self.path,{'dry_run':True,'target':U})['dry_run'])
   self.send.assert_not_called()
   self.assertTrue(self.writer.route(self.path,{'dry_run':False,'target':U})['verified'])
   self.assertEqual(self.payload['allowed_mentions'],{'parse':[],'users':[U],'replied_user':False})
   self.assertEqual(self.payload['message_reference']['message_id'],M)
 def test_wrong_target(self):
  with patch('bridge.dt.datetime',Today):
   with self.assertRaises(BridgeError):self.writer.route(self.path,{'dry_run':False,'target':N})
   self.send.assert_not_called()
