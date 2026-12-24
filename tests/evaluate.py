"""Replay customer turns through the real conversation and outbox code offline."""
import collections
import datetime
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from rescue import agent, desk


def evaluate(path):
    base = datetime.date(2026,12,21)  # Monday: offsets +1 and +2 are legal.
    correct = collections.Counter()
    failures = []
    for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
        x = json.loads(line)
        i = x['conversation_id']
        c = desk.create(dict(ndr_id=i,awb=i,brand=x['brand'],reason_code=x['reason_code'],
                             customer=dict(preferred_language=x['language']),address=dict(city=x['city'])))
        writes = []
        def capture(key,path,data=None,token=None):
            if data is None:
                return {'serviceable':path.split('/')[-1]!='999999'}
            writes.append((path.split('/')[-1],data))
        c['key']='offline'
        replies = []
        with patch('rescue.agent.today',return_value=base), patch('rescue.tms.call',side_effect=capture):
            for t in x['customer_turns']:
                desk.process(c,t)
                replies.append(c['events'][-1]['text'])
            for n in [1,2,3]:
                desk.maintain(c,c['start']+desk.DELAY*n+1)
        action = c.get('intent')
        fields = {}
        if writes:
            a,fields = writes[0]
            action = {'payment-mode':'prepaid','address':'address_update','opt-out':'opt_out'}.get(a,a)
            if 'date' in fields:
                fields['day_offset'] = (datetime.date.fromisoformat(fields['date'])-base).days
        elif not replies and c['state']=='Human' and sum(e['role']=='agent' for e in c['events'])==2:
            action = 'no_reply'
        g = x['gold']
        bad = g.get('must_reject_pincode')
        matches = all(fields.get(k)==v for k,v in g.items() if k not in ['action','expected_behaviour','must_reject_pincode'])
        if len(writes)<=1 and action==g['action'] and matches and (not bad or replies[0]==agent.say(c,'pin')):
            correct[action]+=1
        else:
            failures.append((i,action,g['action']))
    hits = sum(correct.values())
    print(dict(correct))
    print(f'{hits}/{hits+len(failures)} matched')
    if failures:
        print(failures[:20])
        raise SystemExit(1)


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        desk.DB = str(Path(tmp)/'eval.db')
        desk.init()
        evaluate(sys.argv[1] if len(sys.argv)>1 else '.private/pilot/sample_conversations.jsonl')
