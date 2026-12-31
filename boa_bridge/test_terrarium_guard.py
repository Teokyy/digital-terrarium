import unittest,copy,re
from bridge import DiscordWrite,BridgeError
G='1542916735613673482';B='1543059170717343764';P='/v1/write/terrarium-command-guard'
class Client:
 def __init__(self):self.rules=[];self.calls=0
 def guild(self):return {'id':G}
 def fetch(self,path,query=None):
  if path=='/users/@me':return {'id':B,'bot':True}
  if path=='/guilds/'+G+'/auto-moderation/rules':return copy.deepcopy(self.rules)
  raise AssertionError(path)
 def send(self,path,method,payload):
  assert path.endswith('/auto-moderation/rules') and method=='POST';self.calls+=1
  d=dict(payload,id='123456789012345678');self.rules.append(d);return d
class Tests(unittest.TestCase):
 def test_dry_match_scope_and_idempotent(self):
  c=Client();w=DiscordWrite(c,B,[],[],[],send=c.send)
  p=w.route(P,{'dry_run':True});self.assertEqual(c.calls,0)
  patterns=p['patterns']
  for x in ('!reset','!god Willow hp 100','!tick','!remove pawn_1','!add','!directive clear','!RESUME'):
   self.assertTrue(any(re.search(r,x) for r in patterns),x)
  for x in ('!list','!adopt pawn_1','!my','!unadopt','!bio Willow','!tree','!chronicle','!directive','example: !reset','!resetting'):
   self.assertFalse(any(re.search(r,x) for r in patterns),x)
  self.assertTrue(w.route(P,{'dry_run':False})['verified']);self.assertTrue(w.route(P,{'dry_run':False})['already_present']);self.assertEqual(c.calls,1)
  self.assertEqual([x['type'] for x in c.rules[0]['actions']],[1])
 def test_existing_unexpected_rule_fails_closed(self):
  c=Client();c.rules=[{'name':'BOA · Terrarium: защита управления','enabled':False}];w=DiscordWrite(c,B,[],[],[],send=c.send)
  with self.assertRaises(BridgeError):w.route(P,{'dry_run':False})
  self.assertEqual(c.calls,0)
