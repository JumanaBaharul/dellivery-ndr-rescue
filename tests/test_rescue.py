import datetime
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch, MagicMock

from rescue import agent, desk, tms


class Rescue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        desk.DB = str(Path(self.tmp.name)/'test.db')
        desk.init()
        self.x = dict(brand='Example',awb='AWB1',ndr_id='ndr1',
                      customer=dict(phone='sample'),address=dict(city='Mumbai'),
                      reason_code='CUSTOMER_NOT_REACHABLE')
        self.c = desk.create(self.x,'mock')
        frozen = patch('rescue.agent.today',return_value=datetime.date(2026,12,21))
        frozen.start()
        self.addCleanup(frozen.stop)

    def say(self,text):
        desk.process(self.c,text)

    def test_lost_response(self):
        accepted = set()
        def remote(key,path,payload,token):
            if token not in accepted:
                accepted.add(token)
                raise TimeoutError
        with patch('rescue.tms.call',side_effect=remote) as mock:
            self.say('kal shaam')
            mock.assert_not_called()
            self.say('haan')
            self.assertEqual(self.c['state'],'Writing')
            self.c = desk.get(self.c['id'])
            desk.maintain(self.c,self.c['retry']+1)
            self.say('yes')
            self.assertEqual(len(accepted),1)
            self.assertEqual(mock.call_count,2)
            self.assertEqual(self.c['state'],'Rescued')

    def test_stop_during_outage(self):
        with patch('rescue.tms.call',side_effect=[TimeoutError,{}]):
            self.say('STOP')
            n = len(self.c['events'])
            self.say('tomorrow morning')
            self.assertEqual(n,len(self.c['events']))
            desk.maintain(self.c,self.c['retry']+1)
            self.assertEqual(self.c['state'],'Stopped')
            other = desk.create(dict(self.x,ndr_id='ndr2'),'mock')
            self.assertFalse(any(e['role']=='agent' for e in other['events']))

    def test_reminder(self):
        for n in [1,1,2,4]:
            desk.maintain(self.c,self.c['start']+n*desk.DELAY+1)
        self.assertEqual(self.c['state'],'Human')
        self.assertEqual(sum(e['role']=='agent' for e in self.c['events']),2)

    def test_human(self):
        self.say('human please')
        self.say('tomorrow afternoon')
        self.assertEqual(self.c['events'][-1]['role'],'customer')
        self.assertFalse(self.c.get('pending'))

    def test_unserviceable(self):
        with patch('rescue.tms.call',return_value={'serviceable':False}) as mock:
            self.say('Flat 14, Hill Road, near library, 999999')
            mock.assert_called_once_with('mock','pincodes/999999')
            self.assertFalse(self.c.get('pending'))
            self.assertEqual(self.c['events'][-1]['text'],agent.say(self.c,'pin'))

    def test_dates(self):
        for day in ('2026-12-20','2026-12-25','2026-12-27','2026-12-33'):
            self.say(day+' morning')
            self.assertFalse(self.c.get('pending'))
        agent.turn(self.c,'tomorrow morning',None,datetime.date(2026,12,26))
        self.assertFalse(self.c.get('pending'))

    def test_change(self):
        self.say('tomorrow afternoon')
        self.say('actually evening')
        self.assertEqual(self.c['pending'][1]['slot'],'evening')
        self.say('no')
        self.assertFalse(self.c.get('pending'))

    def test_rejected_day_cannot_be_reused_by_partial_reply(self):
        self.say("tomorrow morning")
        self.say("not tomorrow")
        self.say("evening")
        self.assertFalse(self.c.get("pending"))
        self.say("day after tomorrow")
        self.assertEqual(self.c["pending"][1]["date"], "2026-12-23")
        self.assertEqual(self.c["pending"][1]["slot"], "evening")

    def test_rejected_slot_cannot_be_reused_by_partial_reply(self):
        self.say("tomorrow morning")
        self.say("morning won't work")
        self.say("day after tomorrow")
        self.assertFalse(self.c.get("pending"))

    def test_invalid_day_does_not_leave_a_slot(self):
        self.say("sunday morning")
        self.say("tomorrow")
        self.assertFalse(self.c.get("pending"))

    def test_negated_schedule_options_across_languages(self):
        cases = [
            "don't deliver tomorrow morning",
            'kal shaam nahi',
            'kal shaam ko nahi',
            'not 2026-12-22 morning',
            "don't come tomorrow in the evening",
            'not tmrw morning',
            'कल शाम को नहीं',
            'நாளை காலை இல்லை',
            'कल सुबह नहीं',
            'நாளை மாலை வேண்டாம்',
        ]
        for text in cases:
            with self.subTest(text=text):
                self.c.pop('pending',None)
                before = len(self.c['events'])
                self.say(text)
                self.assertFalse(self.c.get('pending'))
                self.assertEqual(self.c['state'],'Active')
                self.assertEqual(len(self.c['events']),before+2)
                self.assertEqual(self.c['events'][-1]['text'],agent.say(self.c,'when'))

    def test_negated_option_does_not_hide_positive_alternative(self):
        self.say('not tomorrow morning, day after tomorrow evening')
        self.assertEqual(self.c['pending'][0],'reattempt')
        self.assertEqual(self.c['pending'][1]['date'],'2026-12-23')
        self.assertEqual(self.c['pending'][1]['slot'],'evening')

    def test_no_concession(self):
        self.say('20% discount please')
        self.assertEqual(self.c['intent'],'no_promise')
        self.assertFalse(self.c.get('pending'))

    def test_dedupe(self):
        self.say('tomorrow evening')
        self.assertEqual(desk.create(self.x,'mock')['pending'],self.c['pending'])

    def test_pages(self):
        with patch('rescue.tms.call',side_effect=[dict(data=[1],next_page=2),dict(data=[2],next_page=None)]) as mock:
            self.assertEqual(list(tms.pages('demo')),[[1],[2]])
            self.assertIn('page=2&',mock.call_args.args[1])

    def test_retry(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{}'
        errors = [urllib.error.HTTPError('url',code,'error',{'Retry-After':'2'},None) for code in (429,500)]
        with patch('urllib.request.urlopen',side_effect=errors+[response]) as send, patch('time.sleep') as sleep:
            tms.call('test','test',{},'abc')
            self.assertEqual(send.call_count,3)
            self.assertGreaterEqual(sleep.call_args_list[0].args[0],2)
            for args in send.call_args_list:
                self.assertEqual(args.args[0].get_header('Idempotency-key'),'abc')


if __name__=='__main__':
    unittest.main()
