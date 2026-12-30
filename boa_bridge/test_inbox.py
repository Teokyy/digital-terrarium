import datetime as dt,unittest
from bridge import direct_bot_replies
class InboxTests(unittest.TestCase):
 def test_only_direct(self):
  now=dt.datetime.now(dt.timezone.utc)
  def m(i,uid,content='hello',mentions=(),bot=False,ref=None):
   r={'id':str(i),'timestamp':(now+dt.timedelta(seconds=i)).isoformat(),'author':{'id':uid,'username':uid,'bot':bot},'content':content,'mentions':[{'id':x} for x in mentions]}
   if ref:r['message_reference']={'message_id':str(ref)}
   return r
  rows=[m(1,'x'),m(2,'bot',bot=True,mentions=['x']),m(3,'x','answer'),m(4,'z','unrelated'),m(5,'x','not direct'),m(6,'z','ping',mentions=['bot']),m(7,'x','reply',ref=2),m(8,'otherbot',bot=True,mentions=['bot'])]
  self.assertEqual([(x['id'],x['kind']) for x in direct_bot_replies(rows,'bot',now)],[('3','followup'),('6','mention'),('7','reply')])
