"""Synthetic challenge set authored after the rule changes, separate from pilot replay."""
import datetime
import unittest
from unittest.mock import patch
from rescue import desk


class Challenge(unittest.TestCase):
    def test_new_dialogues(self):
        cases = [
            (['Tomorrow afternoon or the evening?', 'yes'],None),
            (['tomorrow morning', 'not tomorrow', 'evening', 'yes'],None),
            (['kal subah', 'haan but kal shaam', 'haan'],'reattempt','evening'),
            (['कल सुबह', 'नहीं', 'परसों शाम', 'जी'],'reattempt','evening'),
            (['நாளை', 'காலை', 'சரி'],'reattempt','morning'),
            (['நாளை மாலை', 'ஆம்', 'ஆம்'],'reattempt','evening'),
            (['cancel mat karna please', 'haan'],None),
            (['ऑनलाइन नहीं चाहिए', 'जी'],None),
            (['UPI link please', 'actually no online payment', 'yes'],None),
            (['ship it tomorrow evening', 'STOP!', 'yes'],'opt-out'),
            (['message mat bhejna ab', 'kal subah'],'opt-out'),
            (['செய்தி அனுப்ப வேண்டாம்'],'opt-out'),
            (['Flat 8 Example Walk near Library 999999','PIN 560018','yes'],'address','560018'),
            (['Flat 17 Sample Lane near Park 600011','600012 or 600013','yes'],None),
            (['May I speak with a representative?', 'yes'],'Human'),
            (['நாளை காலை அல்லது மாலை', 'நாளை காலை அல்லது மாலை'],'Human'),
            (['कल शाम', 'संदेश मत भेजना'],'opt-out'),
            (['शायद कल सुबह', 'हाँ'],None),
        ]
        with patch('rescue.agent.today',return_value=datetime.date(2026,12,22)), \
             patch.object(desk,'save'), patch.object(desk,'blocked',return_value=False):
            for i,(turns,expected,*fields) in enumerate(cases):
                with self.subTest(case=i):
                    c=dict(reason='CUSTOMER_NOT_REACHABLE',lang='en',city='Test',
                           state='Waiting',brand='Fixture',key='',events=[])
                    with patch.object(desk,'submit') as submit:
                        for index,text in enumerate(turns):
                            desk.process(c,text)
                            if submit.called:
                                if expected!='opt-out':
                                    self.assertIn(text,('haan','जी','சரி','ஆம்','yes'))
                                else:
                                    self.assertEqual(index,1 if len(turns)==3 or turns[0]=='कल शाम' else 0)
                                break
                        if expected in (None,'Human'):
                            submit.assert_not_called()
                            self.assertFalse(c.get('pending'))
                            if expected: self.assertEqual(c['state'],'Human')
                        else:
                            submit.assert_called_once()
                            _,action,payload=submit.call_args.args
                            self.assertEqual(action,expected)
                            if fields:
                                self.assertEqual(payload.get('slot') or payload.get('pincode'),fields[0])
