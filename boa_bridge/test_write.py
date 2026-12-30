import datetime as dt, json, threading, unittest, urllib.error, urllib.request
from bridge import DiscordRead, DiscordWrite, BridgeError, handler_factory, ThreadingHTTPServer
G='123456789012345678'; C='223456789012345678'; V='223456789012345679'; R='323456789012345678'; A='323456789012345679'; M='523456789012345678'; B='523456789012345679'; X='623456789012345678'
class WriteTests(unittest.TestCase):
 def setUp(self):
  self.sent=[];self.user={'id':B,'bot':True};self.roles=[{'id':R,'name':'Game','position':1,'permissions':'0','managed':False},{'id':A,'name':'Bot','position':2,'permissions':'8','managed':True}];self.events=[]
  def fake(path,query=None,auth=True):
   table={'/guilds/'+G:{'id':G,'name':'BOA','owner_id':X},'/users/@me':self.user,'/guilds/'+G+'/channels':[{'id':C,'type':0,'name':'news'},{'id':V,'type':2,'name':'voice'}],'/guilds/'+G+'/roles':self.roles,'/guilds/'+G+'/members/'+B:{'roles':[A],'user':self.user},'/guilds/'+G+'/members/'+M:{'user':{'id':M},'roles':[]},'/guilds/'+G+'/scheduled-events':self.events}
   return table[path]
  def send(path,method,payload): self.sent.append((path,method,payload)); return {'id':X}
  self.d=DiscordRead('fake',guild_id=G,guild_name='BOA',fetch=fake)
  self.w=DiscordWrite(self.d,B,[C],[V],[R],send=send)
  self.msg={'channel':C,'content':'hello @everyone','nonce':'abc','dry_run':True}
  self.event={'channel':V,'name':'event','start':(dt.datetime.now(dt.timezone.utc)+dt.timedelta(days=2)).isoformat(),'dry_run':True}
  self.role={'member':M,'role':R,'dry_run':True}
 def fail(self,path,body,n):
  with self.assertRaises(BridgeError) as e: self.w.route(path,body)
  self.assertEqual(e.exception.status,n);self.assertEqual(self.sent,[])
 def test_dry_runs(self):
  for p,b in [('message',self.msg),('event',self.event),('role',self.role)]: self.assertTrue(self.w.route('/v1/write/'+p,b)['dry_run'])
  self.assertEqual(self.sent,[])
 def test_message_mentions_disabled(self):
  self.w.route('/v1/write/message',dict(self.msg,dry_run=False));self.assertEqual(self.sent[0][2]['allowed_mentions'],{'parse':[]});self.assertTrue(self.sent[0][2]['enforce_nonce'])
 def test_unknown_channel_and_fields(self):
  self.fail('/v1/write/message',dict(self.msg,channel=X),403);self.fail('/v1/write/message',dict(self.msg,allowed_mentions={'parse':['everyone']}),400)
 def test_wrong_identity(self):
  self.user={'id':M,'bot':True};self.fail('/v1/write/message',self.msg,403)
 def test_dangerous_role(self):
  self.roles[0]['permissions']='8';self.fail('/v1/write/role',self.role,403)
 def test_role_not_allowlisted(self): self.fail('/v1/write/role',dict(self.role,role=A),403)
 def test_event_duplicate(self):
  self.events=[{'name':'event','channel_id':V,'scheduled_start_time':self.event['start'],'status':1}];self.fail('/v1/write/event',self.event,409)
 def test_event_and_role_send_scope(self):
  self.w.route('/v1/write/event',dict(self.event,dry_run=False));self.w.route('/v1/write/role',dict(self.role,dry_run=False));self.assertEqual(self.sent[0][0],'/guilds/'+G+'/scheduled-events');self.assertEqual(self.sent[1],('/guilds/'+G+'/members/'+M+'/roles/'+R,'PUT',None))
 def test_auth_separate_and_methods_denied(self):
  h=ThreadingHTTPServer(('127.0.0.1',0),handler_factory(self.d,'r'*32,self.w,'w'*32));t=threading.Thread(target=h.serve_forever,daemon=True);t.start();base='http://127.0.0.1:'+str(h.server_port)
  def request(key,method='POST',path='/v1/write/message'):
   return urllib.request.urlopen(urllib.request.Request(base+path,data=json.dumps(self.msg).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},method=method))
  try:
   with self.assertRaises(urllib.error.HTTPError) as edge: request('r'*32)
   self.assertEqual(edge.exception.code,401)
   with request('w'*32) as resp: self.assertTrue(json.load(resp)['data']['dry_run'])
   with self.assertRaises(urllib.error.HTTPError) as edge: request('w'*32,'DELETE')
   self.assertEqual(edge.exception.code,405);self.assertEqual(self.sent,[])
  finally: h.shutdown();h.server_close();t.join()
if __name__=='__main__': unittest.main()
