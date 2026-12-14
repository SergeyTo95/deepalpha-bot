import unittest
from unittest.mock import patch
from services import agentix_api_platform as platform

class PlatformTests(unittest.TestCase):
    def test_default_disabled(self):
        with patch.dict('os.environ',{},clear=True):
            self.assertFalse(platform.enabled())

    def test_key_reveal_only_on_explicit_test_issue(self):
        fixture={'id':1,'environment':'test','key_prefix':'da_test_abc','raw_key':'da_test_'+'A'*43,'key_hash':'private'}
        self.assertNotIn('raw_key',platform.public_key(fixture))
        self.assertNotIn('key_hash',platform.public_key(fixture,True))
        self.assertEqual(platform.public_key(fixture,True)['raw_key'],fixture['raw_key'])
        with self.assertRaises(ValueError):
            platform.public_key({**fixture,'environment':'live'},True)

    def test_owner_and_scope_come_from_server(self):
        fixture={'id':1,'environment':'test','raw_key':'da_test_'+'A'*43}
        with patch.object(platform,'issue_user_api_key',return_value=fixture) as issue:
            platform.perform('key',123,{'project_id':1,'name':'test'})
            issue.assert_called_once_with(user_id=123,client_id=1,name='test',scopes=['account:read','usage:read'])
            with self.assertRaises(ValueError):
                platform.perform('key',123,{'project_id':1,'name':'test','scopes':['admin']})

    def test_no_model_or_live_activation(self):
        with patch.object(platform,'get_user_developer_overview',return_value={'projects':[]}):
            result=platform.perform('overview',123,{})
            self.assertFalse(result['models_enabled'])
            self.assertFalse(result['live_keys_enabled'])
        with self.assertRaises(ValueError):
            platform.perform('chat',123,{'model':'velia-pro'})

if __name__=='__main__': unittest.main()
