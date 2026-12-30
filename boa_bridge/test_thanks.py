import unittest
from bridge import DiscordRead,DiscordWrite,BridgeError
G='1542916735613673482';C='1568708823198203964';M='1586814651046559836';U='1118999900466712607';B='1543059170717343764'
class ThanksTests(unittest.TestCase):
 def setUp(self):
  self.source={'id':M,'channel_id':C,'author':{'id':U,'bot':False}};self.sent=[];self.rows=[];self.new='998877665544332211'
  def fetch(path,query=None,auth=True):
   return {'/guilds/'+G:{'id':G,'name':'BOA'},'/users/@me':{'id':B,'bot':True},'/guilds/'+G+'/channels':[{'id':C,'type':0,'name':'suggestions'}],'/channels/'+C+'/messages/'+M:self.source,'/channels/'+C+'/messages':self.rows,'/channels/'+C+'/messages/'+self.new:self.rows[0] if self.rows else None}[path]
  def send(path,method,payload):
   self.sent.append(payload);r={'id':self.new,'content':payload['content'],'author':{'id':B}};self.rows.append(r);return r
  self.w=DiscordWrite(DiscordRead('fake',guild_id=G,guild_name='BOA',fetch=fetch),B,[],[],[],send=send)
 def test_exact_reply(self):
  self.assertTrue(self.w.route('/v1/write/thanks-aether',{'dry_run':True})['dry_run']);self.assertEqual(self.sent,[])
  self.assertTrue(self.w.route('/v1/write/thanks-aether',{'dry_run':False})['verified']);self.assertEqual(self.sent[0]['allowed_mentions']['users'],[U])
  self.w.route('/v1/write/thanks-aether',{'dry_run':False});self.assertEqual(len(self.sent),1)
 def test_wrong_user(self):
  self.source['author']['id']=B
  with self.assertRaises(BridgeError):self.w.route('/v1/write/thanks-aether',{'dry_run':False})
  self.assertEqual(self.sent,[])
