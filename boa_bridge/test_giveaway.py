import copy,unittest
from bridge import DiscordWrite, BridgeError
G='1542916735613673482';B='1543059170717343764';C='1585393294207221842';M='1585572846132920392';W='123456789012345678';N='123456789012345679'
OLD='||@everyone||\n**NEW YEAR NITRO GIVEAWAY**\n• Поставь реакцию 🎉.\n• Достигни хотя бы 5 уровня в боте Juniper до окончания розыгрыша — 31 декабря 2026 года.\n\nНеобязательно иметь 5 уровень прямо сейчас.\n**Как прокачать уровень?**\nОбщайся\n⏰ Итоги\n31 декабря завершается приём участников и проверка условий.'
class Client:
 def __init__(self,webhook=True):self.old={'id':M,'webhook_id':W,'content':OLD,'reactions':[{'emoji':{'name':'🎉'},'count':7}]};self.hook=webhook;self.calls=[];self.new=None
 def guild(self):return {'id':G}
 def check_channel(self,g,cid):assert cid==C
 def fetch(self,path,query=None):
  if path=='/users/@me':return {'id':B,'bot':True}
  if path=='/webhooks/'+W:return {'id':W,'channel_id':C,'guild_id':G,'token':'a'*25 if self.hook else ''}
  if path.endswith('/messages/'+M):return copy.deepcopy(self.old)
  if path.endswith('/messages/'+N):return copy.deepcopy(self.new)
  if path.endswith('/messages'):return [copy.deepcopy(self.new)] if self.new else []
  raise AssertionError(path)
 def _fetch(self,path,query,auth,method,payload):
  assert not auth
  if method=='PATCH':self.calls.append('edit');self.assert_no_ping=payload['allowed_mentions']=={'parse':[]};self.old.update(content=payload['content']);return self.old
  if method=='POST':self.calls.append('post');self.new={'id':N,'webhook_id':W,'content':payload['content'],'mention_everyone':payload['allowed_mentions']=={'parse':['everyone']}};return self.new
  raise AssertionError(method)
 def send(self,path,method,payload):
  assert method=='POST';self.calls.append('bot post');self.new={'id':N,'author':{'id':B},'content':payload['content'],'mention_everyone':True};return self.new
class GiveawayTests(unittest.TestCase):
 def test_edit_once_remind_once_preserve_reactions(self):
  c=Client();w=DiscordWrite(c,B,[C],[],[],send=c.send);p='/v1/write/refresh-giveaway';self.assertTrue(w.route(p,{'dry_run':True})['can_edit']);self.assertEqual(c.calls,[])
  r=w.route(p,{'dry_run':False});self.assertTrue(r['edited']);self.assertTrue(r['mention_everyone']);self.assertTrue(c.assert_no_ping);self.assertEqual(r['reactions_before'],r['reactions_after']);self.assertNotIn('Как прокачать',c.old['content']);self.assertEqual(c.calls,['edit','post'])
  self.assertTrue(w.route(p,{'dry_run':False})['already_sent']);self.assertEqual(c.calls,['edit','post'])
 def test_uneditable_original_not_deleted(self):
  c=Client(False);w=DiscordWrite(c,B,[C],[],[],send=c.send);r=w.route('/v1/write/refresh-giveaway',{'dry_run':False});self.assertFalse(r['edited']);self.assertEqual(c.old['content'],OLD);self.assertEqual(c.calls,['bot post'])
 def test_changed_original_fails_closed(self):
  c=Client();c.old['content']='Other';w=DiscordWrite(c,B,[C],[],[],send=c.send)
  with self.assertRaises(BridgeError):w.route('/v1/write/refresh-giveaway',{'dry_run':False})
  self.assertEqual(c.calls,[])
