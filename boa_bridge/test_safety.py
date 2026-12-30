import copy, unittest
from bridge import safety_plan,BOA_DESCRIPTION,BOA_MOD_LOG
class Safety(unittest.TestCase):
 def setUp(self):
  self.snap={'guild':{'description':None,'verification_level':0,'default_message_notifications':0},'private_mod_log':BOA_MOD_LOG,'rules':[]}
 def test_new(self):
  p=safety_plan(self.snap);self.assertEqual(p['guild'],{'description':BOA_DESCRIPTION,'verification_level':1,'default_message_notifications':1})
  self.assertEqual(len(p['rules']),2)
  self.assertTrue(all(x['method']=='POST' and [a['type'] for a in x['payload']['actions']]==[1,2] for x in p['rules']))
  self.assertEqual(p['rules'][1]['payload']['trigger_metadata']['mention_total_limit'],8)
 def test_preserve(self):
  self.snap['guild'].update(description=BOA_DESCRIPTION,verification_level=3,default_message_notifications=1)
  self.snap['rules']=[dict(id=str(i),name='existing',trigger_type=i,event_type=1,enabled=True,actions=[{'type':1},{'type':2,'metadata':{'channel_id':'other'}}],exempt_roles=['x']) for i in [3,5]]
  original=copy.deepcopy(self.snap);self.assertEqual(safety_plan(self.snap),{'guild':{},'rules':[],'notes':[]});self.assertEqual(self.snap,original)
 def test_no_public_alert_no_punishment(self):
  self.snap['private_mod_log']=None
  self.snap['rules']=[dict(id='123456789012345678',name='disabled',trigger_type=5,event_type=1,enabled=False,actions=[{'type':3}])]
  p=safety_plan(self.snap);self.assertEqual(len(p['rules']),1);self.assertEqual(p['rules'][0]['payload']['actions'],[{'type':1}]);self.assertEqual(len(p['notes']),1)
