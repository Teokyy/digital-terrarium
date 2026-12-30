import unittest, base64
from bridge import DiscordRead,DiscordWrite,BridgeError
G='123456789012345678'; B='523456789012345679'
class AvatarTests(unittest.TestCase):
 def test_wrong_image(self):
  def fetch(path,query=None,auth=True):
   return {'/guilds/'+G:{'id':G,'name':'BOA'},'/users/@me':{'id':B,'bot':True}}[path]
  self.w=DiscordWrite(DiscordRead('fake',guild_id=G,guild_name='BOA',fetch=fetch),B,[],[],[],send=lambda *a: self.fail('Unauthorized write'))
  with self.assertRaises(BridgeError) as r:self.w.route('/v1/write/pulpit-avatar',{'dry_run':False,'png_base64':base64.b64encode(b'wrong').decode()})
  self.assertEqual(r.exception.status,403)
