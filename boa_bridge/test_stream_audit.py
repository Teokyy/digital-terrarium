import unittest
from bridge import DiscordRead
G='1542916735613673482';C='1568701102398906510'
class TestStreamAudit(unittest.TestCase):
 def test_metadata_only_no_tokens(self):
  def fetch(path,query=None,auth=True):
   if path=='/guilds/'+G:return {'id':G,'name':'BONES OF ADAM'}
   if path=='/guilds/'+G+'/channels':return [{'id':C,'type':0,'name':'announcements'}]
   if path=='/channels/'+C+'/webhooks':return [{'id':'123456789012345678','guild_id':G,'channel_id':C,'name':'Suniko__','type':1,'token':'SECRET-DO-NOT-RETURN','application_id':None,'user':{'username':'integration','bot':True}}]
   if path=='/channels/'+C+'/messages':return [{'id':'123456789012345679','author':{'username':'Suniko__'},'webhook_id':'123456789012345678','embeds':[{'title':'Live','url':'https://twitch.tv/suniko__'}]}]
   if path=='/guilds/'+G+'/integrations':return [{'name':'test','type':'discord','token':'HIDDEN','application':{'name':'app'}}]
   raise AssertionError(path)
  c=DiscordRead('test',guild_id=G,fetch=fetch)
  r=c.route('/v1/stream-announcement-audit',{})
  self.assertEqual(r['webhooks'][0]['name'],'Suniko__')
  self.assertNotIn('SECRET-DO-NOT-RETURN',str(r));self.assertNotIn('HIDDEN',str(r))
