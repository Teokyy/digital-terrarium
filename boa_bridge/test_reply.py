import unittest
from bridge import DiscordRead,DiscordWrite,BridgeError
G='123456789012345678'; C='223456789012345678'; B='523456789012345679'; U='623456789012345678'; M='723456789012345678'
class ReplyTests(unittest.TestCase):
 def setUp(self):
  self.sent=[];self.incoming={'id':M,'channel_id':C,'author':{'id':U,'bot':False}}
  def fetch(path,query=None,auth=True):
   return {'/guilds/'+G:{'id':G,'name':'BOA'},'/users/@me':{'id':B,'bot':True},'/guilds/'+G+'/channels':[{'id':C,'name':'general','type':0}],'/channels/'+C+'/messages/'+M:self.incoming}[path]
  self.w=DiscordWrite(DiscordRead('fake',guild_id=G,guild_name='BOA',fetch=fetch),B,[C],[],[],send=lambda path,method,payload:self.sent.append(payload) or {'id':M})
  self.body={'channel':C,'content':'hello @everyone <@123456789012345678>','nonce':'reply','reply_to':M,'dry_run':True}
 def test_reply(self):
  r=self.w.route('/v1/write/message',self.body);self.assertEqual(r['target_user'],U);self.assertFalse(self.sent)
  self.w.route('/v1/write/message',dict(self.body,dry_run=False));p=self.sent[0]
  self.assertEqual(p['allowed_mentions'],{'parse':[],'users':[U],'replied_user':False})
  self.assertTrue(p['content'].startswith('<@'+U+'> '));self.assertEqual(p['message_reference']['message_id'],M)
 def test_bot_cannot_be_tagged(self):
  self.incoming['author']['bot']=True
  with self.assertRaises(BridgeError):self.w.route('/v1/write/message',self.body)
  self.assertFalse(self.sent)
 def test_wrong_channel(self):
  self.incoming['channel_id']=G
  with self.assertRaises(BridgeError):self.w.route('/v1/write/message',self.body)
  self.assertFalse(self.sent)
