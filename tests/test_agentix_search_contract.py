import unittest
from services.agentix_search_contract import normalize,safe_url,validate_result,SearchError


def result():
    return {'results':[{'title':'Example','url':'https://example.org/a','snippet':'Untrusted excerpt','internal':'hidden'}],
            'retrieved_at':'2026-12-14T10:00:00+00:00','secret':'hidden'}


class SearchTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize({'query':'  Велия\n поиск ','limit':2}),{'query':'Велия поиск','limit':2})

    def test_reject_unknown_or_invalid_input(self):
        for data in ({'query':''},{'query':'x'*401},{'query':'word '*51},{'query':'x','limit':True},
                     {'query':'x','limit':4},{'query':'x','url':'http://localhost'},{'query':'x\x00'}, {'query':'\ud800'}):
            with self.subTest(data=data),self.assertRaises(SearchError):normalize(data)

    def test_safe_links(self):
        self.assertTrue(safe_url('https://example.org/page'))
        for url in ('file:///etc/passwd','javascript:alert(1)','https://user:pass@example.org','http://127.0.0.1',
                    'http://169.254.169.254','http://[::1]','http://service.internal','http://localhost',
                    'http://2130706433','http://example.org:8080','https://example.org/a b','http://example.org\\@localhost'):
            with self.subTest(url=url):self.assertFalse(safe_url(url))

    def test_only_public_fields(self):
        clean=validate_result(result(),3)
        self.assertEqual(set(clean),{'results','retrieved_at','content_untrusted'})
        self.assertEqual(set(clean['results'][0]),{'title','url','snippet'})
        self.assertTrue(clean['content_untrusted'])

    def test_dedup_and_limit(self):
        data=result();row=data['results'][0]
        data['results']+=[{**row,'url':row['url']+'#other'},{**row,'url':'https://example.org/b'}]
        self.assertEqual(len(validate_result(data,3)['results']),2)
        self.assertEqual(len(validate_result(data,1)['results']),1)

    def test_invalid_provider_response(self):
        for data in ({**result(),'retrieved_at':'yesterday'},{**result(),'retrieved_at':'2026-12-14T10:00:00'},
                     {**result(),'results':[]},{**result(),'results':[{'title':'x','url':'http://localhost','snippet':'x'}]},
                     {**result(),'results':[{'title':'x','url':'https://example.org','snippet':'x'*501}]}):
            with self.assertRaises(SearchError):validate_result(data,3)

if __name__=='__main__':unittest.main()
