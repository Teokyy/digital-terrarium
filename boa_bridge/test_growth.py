import datetime as dt,unittest
from bridge import DiscordRead,BridgeError
G='1542916735613673482';M='123456789012345678'
class GrowthTests(unittest.TestCase):
 def test_counts_only_current_humans_and_no_inviter(self):
  now=dt.datetime.now(dt.timezone.utc).isoformat();m={'user':{'id':M,'username':'private'},'joined_at':now};b={'user':{'id':'123456789012345679','bot':True},'joined_at':now};i={'code':'abc','uses':4,'inviter':{'id':M},'channel':{'id':'123456789012345680'}}
  def fake(path,query=None,auth=True):return {'/guilds/'+G:{'id':G,'name':'BOA'},'/guilds/'+G+'/members':[m,b],'/guilds/'+G+'/invites':[i]}[path]
  d=DiscordRead('fake',guild_id=G,guild_name='BOA',fetch=fake).route('/v1/growth',{});self.assertEqual(d['human_members'],1);self.assertEqual(d['current_member_joins_last_14_dates'],1);self.assertEqual(d['active_invites'][0]['uses'],4);self.assertNotIn('private',str(d));self.assertNotIn('inviter',str(d))
