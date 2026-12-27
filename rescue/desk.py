"""SQLite conversation store and durable single-worker outbox."""
from contextlib import closing
from functools import lru_cache
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import statistics
import threading
import time

from . import CONFIG_DIR, agent, tms

KEY = os.getenv('TMS_API_KEY','')
DB = os.getenv('DB','rescue.db')
DELAY = int(os.getenv('REMINDER_SECONDS','1800'))
CONFIG = json.loads((CONFIG_DIR / 'brands.json').read_text(encoding='utf-8-sig'))
SPACE = hashlib.sha256(KEY.encode()).hexdigest() if KEY else 'demo'


def db():
    return sqlite3.connect(DB,timeout=15)


def init():
    global salt
    with closing(db()) as d:
        d.executescript("""
            CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, scope, state, body);
            CREATE INDEX IF NOT EXISTS queue ON chats(scope,state);
            CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY,salt);
            CREATE TABLE IF NOT EXISTS blocked(contact TEXT PRIMARY KEY);
        """)
        d.execute('INSERT OR IGNORE INTO settings VALUES(1,?)',(secrets.token_hex(32),))
        salt = d.execute('SELECT salt FROM settings').fetchone()[0].encode()
        d.commit()


@lru_cache(None)
def lock(i):
    return threading.RLock()


def digest(*parts):
    return hmac.new(salt,json.dumps(parts).encode(),'sha256').hexdigest()


def save(c):
    with closing(db()) as d:
        if c.get('stopped'):
            d.execute('INSERT OR IGNORE INTO blocked VALUES(?)',(c['contact'],))
        d.execute('INSERT OR REPLACE INTO chats VALUES(?,?,?,?)',
                  (c['id'],c['scope'],c['state'],json.dumps(c)))
        d.commit()


def blocked(c):
    with closing(db()) as d:
        return bool(d.execute('SELECT 1 FROM blocked WHERE contact=?',(c['contact'],)).fetchone())


def get(i):
    with closing(db()) as d:
        row = d.execute('SELECT body FROM chats WHERE id=?',(i,)).fetchone()
        return row and json.loads(row[0])


def event(c,role,text):
    c['events'].append(dict(role=role,text=text,at=time.time()))


def create(x,key='',scope=None):
    scope = scope or SPACE
    i = digest(scope,key,x['ndr_id'])[:32]
    with lock(i):
        c = get(i)
        if c: return c
        contact = digest(scope if scope.startswith('sample-') else key,x['customer'].get('phone') or x['awb'])
        lang = x['customer'].get('preferred_language') or 'en'
        cfg = CONFIG.get(x['brand'],{})
        if lang not in cfg.get('languages',agent.LANG): lang='en'
        c = dict(id=i,scope=scope,key=key,contact=contact,awb=x['awb'],brand=x['brand'],
                 reason=x['reason_code'],lang=lang,city=x['address']['city'],events=[],
                 state='Waiting',start=time.time())
        event(c,'system',x['ndr_id']+' · '+x['reason_code'].replace('_',' ').title())
        if blocked(c):
            c.update(state='Stopped',stopped=True)
        else:
            event(c,'agent',cfg.get('prefix','')+agent.opening(c))
        save(c)
        return c


def finish(c):
    action,payload,token = c['job']
    try:
        if c['key']:
            tms.call(c['key'],'shipments/'+c['awb']+'/'+action,payload,token)
    except tms.Rejected as e:
        event(c,'system',f'TMS rejected {action} ({e.args[0]}) · review required')
        c.update(state='Human' if not c.get('stopped') else 'Stopped')
        if not c.get('stopped'): event(c,'agent',agent.say(c,'help'))
    except Exception:
        event(c,'system','Write unconfirmed · retry queued')
        c['retry'] = time.time()+60
        save(c)
        return
    else:
        c.update(state={'opt-out':'Stopped','rto':'Returned'}.get(action,'Rescued'),
                 end=time.time(),outcome=action)
        if action == 'reattempt':
            c['booking'] = {k: payload[k] for k in ('date', 'slot')}
        event(c,'system',('TMS' if c['key'] else 'Simulation')+' accepted · '+action)
        if not blocked(c): event(c,'agent',agent.say(c,'done'))
    c.pop('job')
    if c.get('stopped') and action!='opt-out':
        submit(c,'opt-out',{})
    else:
        save(c)


def submit(c,action,payload):
    c.update(job=[action,payload,secrets.token_hex(16)],pending=None,state='Writing')
    event(c,'system','Submitting · '+action)
    save(c)
    finish(c)


def process(c,text):
    if blocked(c): return
    if agent.optout(text):
        event(c,'customer',text)
        c.update(stopped=True,lang=agent.language(c,text.lower()))
        event(c,'agent',agent.say(c,'stop'))
        if c.get('job'): save(c)
        else: submit(c,'opt-out',{})
        return
    if c['state'] not in ['Waiting','Active','Human']: return
    event(c,'customer',text)
    if c['state']=='Human':
        c['lang'] = agent.language(c, text.lower())
        save(c)
        return
    def check(n):
        if not c['key']: return n!='999999'
        return tms.call(c['key'],'pincodes/'+n)['serviceable']
    c['state']='Active'
    try:
        result = agent.turn(c,text,check)
    except (tms.Rejected,TimeoutError,KeyError):
        event(c,'system','Lookup failed · review required')
        c.update(state='Human',pending=None)
        result = agent.say(c,'help')
    cfg = CONFIG.get(c['brand'],{})
    action = result[0] if isinstance(result,tuple) else (c.get('pending') or [None])[0]
    if (action and action not in cfg.get('actions',[action])) or c['lang'] not in cfg.get('languages',[c['lang']]):
        c.update(state='Human',pending=None)
        result = agent.say(c,'help')
    if isinstance(result,str):
        event(c,'agent',result)
        save(c)
    else:
        submit(c,*result)


def maintain(c,now):
    if c['state']=='Writing' and now>=c.get('retry',0):
        finish(c)
    elif c['state']=='Waiting' and now-c['start']>=DELAY:
        if blocked(c):
            c['state']='Stopped'
        elif not c.get('reminded'):
            event(c,'agent',agent.say(c,'remind'))
            c['reminded']=now
        elif now-c['reminded']>=DELAY:
            c['state']='Human'
            event(c,'system','No response · assigned to desk')
        else:
            return
        save(c)


def maintenance():
    with closing(db()) as d:
        ids = d.execute("SELECT id FROM chats WHERE state IN ('Waiting','Writing')").fetchall()
    for i, in ids:
        with lock(i):
            maintain(get(i),time.time())


def poll():
    for page in tms.pages(KEY):
        for x in page:
            create(x,KEY)


def loop(fn,delay):
    while True:
        try: fn()
        except Exception: print(fn.__name__,'failed, will retry',flush=True)
        time.sleep(delay)


def proposal_options(c):
    """Operators can request a decision, never record consent on behalf of a customer."""
    if c['state'] != 'Human' or c.get('stopped'):
        return []
    policy = CONFIG.get(c['brand'], {})
    if c['lang'] not in policy.get('languages', agent.LANG):
        return []
    choices = ['reattempt', 'payment-mode', 'rto']
    return [choice for choice in choices if choice in policy.get('actions', choices)]


def offer(c, data):
    action = data.get('action')
    if action not in proposal_options(c) or blocked(c):
        return False
    if action == 'reattempt':
        day, slot = data.get('date'), data.get('slot')
        if day not in agent.delivery_dates() or slot not in ('morning', 'afternoon', 'evening'):
            return False
        payload = dict(date=day, slot=slot, note='Desk proposal confirmed by customer')
    elif action == 'payment-mode':
        payload = {'mode': 'prepaid'}
    else:
        payload = {'reason': 'Customer confirmed return in chat'}
    for key in ('date', 'slot', 'fields'):
        c.pop(key, None)
    if action == 'reattempt':
        c.update(date=day, slot=slot)
    c['state'] = 'Active'
    event(c, 'system', 'Desk requested confirmation · ' + action)
    event(c, 'human', agent.proposal(c, action, payload))
    save(c)
    return True


def conversation_view(c, operator=False):
    """Expose only public action metadata. Never serialize credentials or the job."""
    state = 'Stopped' if blocked(c) else c['state']
    pending = c.get('pending') if state == 'Active' else None
    result = dict(state=state, brand=c['brand'], awb=c['awb'], language=c['lang'],
                  revision=len(c['events']), confirmation=pending[0] if pending else None,
                  events=[e for e in c['events'] if operator or e['role'] != 'system'])
    if operator:
        result['notes'] = c.get('notes', [])
        if state == 'Human':
            result['offers'] = proposal_options(c)
            result['offerDates'] = agent.delivery_dates()
    if state == 'Rescued' and c.get('booking'):
        result['booking'] = c['booking']
    if pending or state not in ('Active', 'Waiting'):
        return result
    actions = CONFIG.get(c['brand'], {}).get('actions', ['reattempt', 'payment-mode'])
    if 'payment-mode' in actions and c['reason'] == 'COD_NOT_READY':
        result['canPay'] = True
    if 'reattempt' in actions and not c.get('fields') and (
        c['reason'] in ('CUSTOMER_NOT_REACHABLE', 'FUTURE_DELIVERY_REQUESTED', 'COD_NOT_READY')
        or c.get('date') or c.get('slot') or c['events'][-1]['text'].endswith(agent.say(c, 'when'))
    ):
        result['dates'] = agent.delivery_dates()
        result['preferred'] = c.get('date')
        result['slots'] = {slot: agent.say(c, slot) for slot in ('morning', 'afternoon', 'evening')}
    return result


def brand_report(rows, unit_cost):
    """Aggregate operational outcomes without exporting shipment identifiers."""
    groups = {}
    for c in rows:
        g = groups.setdefault(c['brand'], dict(brand=c['brand'], contacted=0, rescued=0,
                              returned=0, open=0, overdue=0, messages=0))
        sent = sum(e['role'] in ('agent', 'human') for e in c['events'])
        g['messages'] += sent
        g['contacted'] += int(sent > 0)
        g['rescued'] += int(c['state'] == 'Rescued')
        g['returned'] += int(c['state'] == 'Returned')
        if c['state'] in ('Waiting', 'Active', 'Human', 'Writing'):
            g['open'] += 1
            g['overdue'] += int(time.time() - c['start'] >= 7200)
    for g in groups.values():
        g['cost'] = round(g['messages'] * unit_cost, 2)
        g['perRescue'] = round(g['messages'] * unit_cost / g['rescued'], 2) if g['rescued'] else None
        g['rate'] = round(100 * g['rescued'] / g['contacted'], 1) if g['contacted'] else None
    return sorted(groups.values(), key=lambda g: (-g['overdue'], -g['open'], g['brand']))


def dashboard(scope=None):
    with closing(db()) as d:
        rows = [json.loads(x[0]) for x in d.execute('SELECT body FROM chats WHERE scope=?',(scope or SPACE,))]
    resolved = [c for c in rows if c['state'] in ['Rescued','Returned']]
    saved = sum(c['state']=='Rescued' for c in rows)
    unit_cost = float(os.getenv('MESSAGE_INR','.35'))
    report = brand_report(rows, unit_cost)
    sent = sum(g['messages'] for g in report)
    contacted = sum(g['contacted'] for g in report)
    stats = [contacted,len(resolved),str(round(saved*100/max(contacted,1),1))+'%',
             str(round(statistics.median(c['end']-c['start'] for c in resolved)/60,1))+'m' if resolved else '—',
             '₹%.2f'%(sent*unit_cost/saved) if saved else '—']
    return dict(stats=stats,brands=report,live=bool(KEY),rows=[
        {k:c[k] for k in ('awb','id','state','brand','reason','city','lang','start')}
        for c in sorted(rows,key=lambda c:-c['events'][-1]['at'])])


def demo(scope=None):
    scope = scope or SPACE
    reasons=['CUSTOMER_NOT_REACHABLE','ADDRESS_ISSUE','COD_NOT_READY','CUSTOMER_REFUSED','FUTURE_DELIVERY_REQUESTED']
    for j in reversed(range(15)):
        if get(digest(scope,'','demo'+str(j))[:32]):
            continue
        c = create(dict(ndr_id='demo'+str(j),awb='DLV'+str(7823401+j),reason_code=reasons[j%5],
                    brand=['Wakefit','boAt','Plum','Bewakoof','Mamaearth'][j%5],
                    customer=dict(preferred_language=['en','hi','ta','hinglish'][j%4]),
                    address=dict(city=['Mumbai','Delhi','Chennai','Pune'][j%4])), scope=scope)
        # Demonstrate real transitions against the simulated adapter.
        scenarios = {
            1:['Flat 12, Park Road, near City Library, PIN 110016'],
            2:['human please'],
            3:['Nahi chahiye, wapas le jao','haan'],
            5:['कल शाम','हाँ'],
            6:['Flat 2, Temple Road, near school, PIN 600020','yes'],
            7:['UPI link bhej do','haan'],
            9:['human please'],
            12:['Online payment please','yes']
        }
        for text in scenarios.get(j,[]):
            process(c,text)
        if j in scenarios:
            c['start'] -= 60*(3+j)
            for n,e in enumerate(c['events']):
                e['at'] = c['start']+(time.time()-c['start'])*n/(len(c['events'])-1)
            save(c)
