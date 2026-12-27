"""Conversation store and durable single-worker outbox."""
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

from . import CONFIG_DIR, agent, tms, guard

KEY = os.getenv('TMS_API_KEY','')
DB = os.getenv('DB','rescue.db')
DELAY = int(os.getenv('REMINDER_SECONDS','1800'))
CONFIG = json.loads((CONFIG_DIR / 'brands.json').read_text(encoding='utf-8-sig'))
SPACE = hashlib.sha256(KEY.encode()).hexdigest() if KEY else 'demo'


pool = None


def db():
    if pool:
        from .postgres import Session
        return Session(pool)
    return sqlite3.connect(DB,timeout=15)


def summary(c):
    fields = ('awb','id','state','brand','reason','city','lang','start','end','outcome')
    row = {k:c[k] for k in fields if k in c}
    row['sent'] = sum(e['role'] in ('agent','human') for e in c['events'])
    return row


def persist(d,c):
    stored = dict(c)
    if KEY and c['scope']==SPACE:
        stored.pop('key',None)
    d.execute('INSERT INTO chats VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state, body=excluded.body',
              (c['id'],c['scope'],c['state'],guard.encode(stored)))
    d.execute('INSERT INTO overview VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET last_event=excluded.last_event, updated=excluded.updated, body=excluded.body',
              (c['id'],c['scope'],c['events'][-1]['at'],time.time(),guard.encode(summary(c))))


def init():
    global salt
    if pool:
        from .postgres import migrate
        salt = migrate(pool)
        return
    with closing(db()) as d:
        d.executescript("""
            CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, scope, state, body);
            CREATE INDEX IF NOT EXISTS queue ON chats(scope,state);
            CREATE TABLE IF NOT EXISTS overview(id TEXT PRIMARY KEY, scope, last_event, updated, body);
            CREATE INDEX IF NOT EXISTS recent ON overview(scope,last_event DESC);
            CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY,salt);
            CREATE TABLE IF NOT EXISTS blocked(contact TEXT PRIMARY KEY);
        """)
        d.execute('INSERT OR IGNORE INTO settings VALUES(1,?)',(secrets.token_hex(32),))
        salt = d.execute('SELECT salt FROM settings').fetchone()[0].encode()
        # Backfill summaries and upgrade old plaintext rows before serving requests.
        if guard.cipher:
            d.execute('PRAGMA secure_delete=ON')
            probe = d.execute("SELECT body FROM chats WHERE typeof(body)='blob' LIMIT 1").fetchone()
            if probe:
                guard.decode(probe[0])
        pending = d.execute("SELECT body FROM chats WHERE id NOT IN (SELECT id FROM overview)"
                            + (" OR typeof(body)='text'" if guard.cipher else "")).fetchall()
        for body, in pending:
            persist(d,guard.decode(body))
        d.commit()


_LOCKS = [threading.RLock() for _ in range(128)]

def lock(i):
    return _LOCKS[hash(i)%len(_LOCKS)]


def digest(*parts):
    return hmac.new(salt,json.dumps(parts).encode(),'sha256').hexdigest()


_seed = threading.local()


def save(c):
    if hasattr(_seed,'rows'):
        if c['key'] or c['scope'] != _seed.scope or c.get('stopped'):
            raise RuntimeError('Only fictional sample rows may be staged')
        _seed.rows[c['id']] = c
        return
    with closing(db()) as d:
        if c.get('stopped'):
            d.execute('INSERT INTO blocked VALUES(?) ON CONFLICT(contact) DO NOTHING',(c['contact'],))
        persist(d,c)
        d.commit()


def blocked(c):
    if hasattr(_seed,'rows') and c['scope']==_seed.scope:
        return False
    with closing(db()) as d:
        return bool(d.execute('SELECT 1 FROM blocked WHERE contact=?',(c['contact'],)).fetchone())


def get(i):
    if hasattr(_seed,'rows'):
        return _seed.rows.get(i)
    with closing(db()) as d:
        row = d.execute('SELECT body FROM chats WHERE id=?',(i,)).fetchone()
        if not row:
            return None
        c = guard.decode(row[0])
        if c['scope']==SPACE and KEY:
            c['key']=KEY
        return c


def event(c,role,text):
    c['events'].append(dict(role=role,text=text,at=time.time()))


def create(x,key='',scope=None):
    scope = scope or SPACE
    if key and scope.startswith('sample-'):
        raise ValueError('Sample conversations require simulated transport')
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
        if c['key'] and c['scope'].startswith('sample-'):
            raise RuntimeError('Sample transport disabled')
        if c['key']:
            tms.call(c['key'],'shipments/'+c['awb']+'/'+action,payload,token)
    except tms.Rejected as e:
        event(c,'system',f'TMS rejected {action} ({e.args[0]}) · review required')
        c.update(state='Human' if not c.get('stopped') else 'Stopped')
        if not c.get('stopped'): event(c,'agent',agent.say(c,'help'))
    except Exception as exc:
        guard.fault('write',exc)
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
        if result == agent.say(c,'pin') or c.get('intent')=='ambiguous':
            c['clarifications']=c.get('clarifications',0)+1
            if c['clarifications']>=2:
                c.update(state='Human',pending=None)
                event(c,'system','Repeated unclear details · assigned to desk')
                result=agent.say(c,'help')
        else:
            c['clarifications']=0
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


def purge(scope=None):
    with closing(db()) as d:
        if scope:
            if not scope.startswith('sample-'):
                raise ValueError('Only sample sessions can be reset')
            condition, params = 'scope=?',(scope,)
        else:
            now=time.time()
            condition = """(scope LIKE 'sample-%' AND updated<?)
                         OR (scope='eval' AND updated<?)
                         OR (scope NOT LIKE 'sample-%' AND scope!='eval' AND updated<?
                             AND id IN (SELECT id FROM chats WHERE state IN ('Rescued','Returned','Stopped','Closed')))"""
            params = now-86400,now-7*86400,now-30*86400
        if not pool: d.execute('BEGIN IMMEDIATE')
        ids = d.execute('SELECT id FROM overview WHERE ('+condition+
                        ") AND id NOT IN (SELECT id FROM chats WHERE state='Writing')",params).fetchall()
        for i, in ids:
            d.execute('DELETE FROM chats WHERE id=?',(i,))
            d.execute('DELETE FROM overview WHERE id=?',(i,))
        d.commit()


def maintenance():
    with closing(db()) as d:
        ids = d.execute("SELECT c.id FROM chats c JOIN overview o ON c.id=o.id WHERE (c.scope=? OR c.scope='eval' OR c.scope LIKE 'sample-%') AND (c.state='Writing' OR (c.state='Waiting' AND o.last_event<=?))",(SPACE,time.time()-DELAY)).fetchall()
    for i, in ids:
        with lock(i):
            c=get(i)
            if c: maintain(c,time.time())


def poll():
    for page in tms.pages(KEY):
        for x in page:
            create(x,KEY)


def loop(fn,delay):
    while True:
        try:
            guard.workers[fn.__name__] = 'running'
            fn()
            guard.workers[fn.__name__] = 'ready'
        except Exception as exc:
            guard.workers[fn.__name__] = 'retrying'
            guard.fault(fn.__name__,exc)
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
        result['decision'] = dict(clarifications=c.get('clarifications',0),action=result['confirmation'] or c.get('outcome') or
            (c['job'][0] if c.get('job') else None), state=state, reason=c['reason'],
            reminder=bool(c.get('reminded')),retry=bool(c.get('job') and c.get('retry')),
            origin='desk' if pending and c['events'][-1]['role']=='human' else 'assistant')
        if pending and pending[0]=='reattempt':
            result['decision'].update(date=pending[1]['date'],slot=pending[1]['slot'])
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
        sent = c['sent'] if 'sent' in c else sum(e['role'] in ('agent', 'human') for e in c['events'])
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


def pending_count(scope):
    with closing(db()) as d:
        return d.execute("SELECT COUNT(*) FROM chats WHERE scope=? AND state='Writing'",(scope,)).fetchone()[0]


def dashboard(scope=None, page=1):
    scope = scope or SPACE
    size = 100
    with closing(db()) as d:
        count, updated = d.execute('SELECT count(*),max(updated) FROM overview WHERE scope=?',(scope,)).fetchone()
        items = d.execute('SELECT body FROM overview WHERE scope=? ORDER BY last_event DESC,id LIMIT ? OFFSET ?',
                          (scope,size,(page-1)*size)).fetchall()
        result = dict(rows=[guard.decode(x[0]) for x in items], total=count, version=updated,
                      next_page=page+1 if page*size<count else None,live=bool(KEY))
        if page!=1:
            return result
    stats, report = metrics(scope,updated,count,int(time.time()/60))
    result.update(stats=stats,brands=report)
    return result


@lru_cache(maxsize=32)
def metrics(scope,updated,count,minute):
    with closing(db()) as d:
        rows = [guard.decode(x[0]) for x in d.execute('SELECT body FROM overview WHERE scope=?',(scope,))]
    resolved = [c for c in rows if c['state'] in ['Rescued','Returned']]
    saved = sum(c['state']=='Rescued' for c in rows)
    unit_cost = float(os.getenv('MESSAGE_INR','.35'))
    report = brand_report(rows, unit_cost)
    sent = sum(g['messages'] for g in report)
    contacted = sum(g['contacted'] for g in report)
    stats = [contacted,len(resolved),str(round(saved*100/max(contacted,1),1))+'%',
             str(round(statistics.median(c['end']-c['start'] for c in resolved)/60,1))+'m' if resolved else '—',
             '₹%.2f'%(sent*unit_cost/saved) if saved else '—']
    return stats,report


def demo(scope=None):
    scope=scope or SPACE
    if not pool or not scope.startswith('sample-'):
        return _populate(scope)
    # Build the fictional walkthrough locally, then publish all rows atomically.
    # No network calls or live writes are allowed during staging.
    _seed.scope, _seed.rows = scope, {}
    try:
        _populate(scope)
        with closing(db()) as d:
            d.execute("SELECT pg_advisory_xact_lock(hashtext(?))",(scope,))
            if d.execute("SELECT 1 FROM chats WHERE scope=? LIMIT 1",(scope,)).fetchone():
                return
            with d.conn.pipeline():
                for row in _seed.rows.values():
                    persist(d,row)
            d.commit()
    finally:
        del _seed.rows, _seed.scope


def _populate(scope):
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
