import unittest
from bridge import polls_overwrites,POLL_POST,POLL_STAFF_POST,normalized_overwrites
class PollTests(unittest.TestCase):
 def test_only_post_bits(self):
  gid='1542916735613673482';mid='1543065447707189271';staff='1568701381802459287';other='1118999900466712607'
  roles=[{'id':gid,'name':'everyone','permissions':'0'},{'id':mid,'name':'MEMBER','permissions':'0'},{'id':staff,'name':'HOST','permissions':'0'}]
  read=(1<<10)|(1<<16)|(1<<6)
  rows=[{'id':gid,'type':0,'allow':str(read|POLL_POST),'deny':'0'},{'id':mid,'type':0,'allow':str(read|POLL_POST),'deny':'0'},{'id':other,'type':1,'allow':str(POLL_POST),'deny':str(1<<15)}]
  after,allowed=polls_overwrites(gid,rows,roles);m={r['id']:r for r in after}
  self.assertEqual(int(m[gid]['allow']),read);self.assertEqual(int(m[gid]['deny']),POLL_POST)
  self.assertEqual(int(m[mid]['allow']),read);self.assertEqual(int(m[other]['allow']),0)
  self.assertEqual(int(m[other]['deny']),1<<15);self.assertEqual(int(m[staff]['allow']),POLL_STAFF_POST)
  again,_=polls_overwrites(gid,after,roles);self.assertEqual(normalized_overwrites(again),normalized_overwrites(after))
