import json, threading, unittest, urllib.error, urllib.request
from bridge import DiscordRead, BridgeError, handler_factory, ThreadingHTTPServer

G='123456789012345678'; C='223456789012345678'; R='323456789012345678'; X='423456789012345678'; M='523456789012345678'
class TestBridge(unittest.TestCase):
    def setUp(self):
        self.calls=[]
        def fake(path,query=None,auth=True):
            self.calls.append((path,query,auth))
            table={'/invites/abc':{'guild':{'id':G,'name':'BONES OF ADAM'}},'/guilds/'+G:{'id':G,'name':'BONES OF ADAM','approximate_member_count':2},'/guilds/'+G+'/roles':[{'id':R,'name':'Fan'}],'/guilds/'+G+'/channels':[{'id':C,'name':'announcements','type':0}],'/guilds/'+G+'/members':[{'user':{'id':M,'username':'fan'},'roles':[R]},{'user':{'id':X,'username':'bot','bot':True},'roles':[R]}],'/channels/'+C+'/messages':[{'id':M,'content':'giveaway','author':{'id':M,'username':'fan'}}]}
            if path not in table: raise AssertionError(path)
            return table[path]
        self.d=DiscordRead('fake',invite='abc',fetch=fake)
    def test_scoped_guild(self):
        self.assertEqual(self.d.route('/v1/guild',{})['id'],G)
        self.assertFalse(self.calls[0][2])
    def test_reads_roles_and_counts_without_bots(self):
        self.assertEqual(self.d.route('/v1/role-members',{'role':[R]})[R][0]['id'],M)
        self.assertEqual(len(self.d.route('/v1/role-members',{'role':[R]})[R]),1)
    def test_cross_guild_channel_denied(self):
        with self.assertRaises(BridgeError) as ctx: self.d.route('/v1/messages',{'channel':[X]})
        self.assertEqual(ctx.exception.status,403)
        self.assertFalse(any(c[0].startswith('/channels/') for c in self.calls))
    def test_bad_role_denied(self):
        with self.assertRaises(BridgeError) as ctx: self.d.route('/v1/role-members',{'role':[X]})
        self.assertEqual(ctx.exception.status,400)
    def test_wrong_guild_invite_denied_before_private_read(self):
        d=DiscordRead('fake',invite='abc',fetch=lambda *a:{'guild':{'id':G,'name':'Other'}})
        with self.assertRaises(BridgeError) as ctx: d.guild()
        self.assertEqual(ctx.exception.status,403)
    def test_http_guard(self):
        h=ThreadingHTTPServer(('127.0.0.1',0),handler_factory(self.d,'z'*32));t=threading.Thread(target=h.serve_forever,daemon=True);t.start()
        base='http://127.0.0.1:'+str(h.server_port)
        try:
            with urllib.request.urlopen(base+'/health') as x: self.assertEqual(json.load(x),{'ok':True})
            with self.assertRaises(urllib.error.HTTPError) as ctx: urllib.request.urlopen(base+'/v1/guild')
            self.assertEqual(ctx.exception.code,401);self.assertEqual(self.calls,[])
            req=urllib.request.Request(base+'/v1/guild',headers={'Authorization':'Bearer '+'z'*32});self.assertEqual(json.load(urllib.request.urlopen(req))['data']['id'],G)
            req=urllib.request.Request(base+'/v1/guild',method='POST',headers={'Authorization':'Bearer '+'z'*32})
            with self.assertRaises(urllib.error.HTTPError) as e: urllib.request.urlopen(req)
            self.assertEqual(e.exception.code,405)
        finally: h.shutdown();h.server_close();t.join()
if __name__=='__main__': unittest.main()
