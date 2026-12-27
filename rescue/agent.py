"""Local character n-gram intent retrieval with deterministic action guards."""
import datetime as dt
import re

from . import CONFIG_DIR

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
LANG = ['en', 'hinglish', 'hi', 'ta']
COPY = {}
for line in (CONFIG_DIR / 'copy.txt').read_text(encoding='utf-8-sig').splitlines():
    k, *translations = line.split('|')
    COPY[k] = dict(zip(LANG, translations, strict=True))


def today():
    return dt.datetime.now(IST).date()


def delivery_dates(now=None):
    """The same IST calendar governs suggestions, proposals and confirmation."""
    start = now or today()
    days = (start + dt.timedelta(days=i) for i in range(4))
    return [day.isoformat() for day in days if day.weekday() != 6]


def say(c, key):
    return COPY[key][c['lang']].format(brand=c['brand'])


def opening(c):
    reason = c['reason']
    keys = ['hello', reason]
    if reason in ('CUSTOMER_NOT_REACHABLE', 'FUTURE_DELIVERY_REQUESTED'):
        keys.append('when')
    return ' '.join(say(c, k) for k in keys)


def grams(text):
    padded = ' ' + text.lower() + ' '
    return {padded[i:i+3] for i in range(len(padded)-2)}


EXAMPLES = [(grams(phrase), intent) for intent, phrases in {
    'when': ['deliver again', 'change delivery time', 'send it later', 'reschedule',
             'phir se bhejo', 'दोबारा भेजो', 'மீண்டும் அனுப்பு'],
    'ADDRESS_ISSUE': ['wrong address', 'fix my location', 'change house number',
                      'pata galat', 'पता बदलना है', 'தவறான முகவரி'],
    'COD_NOT_READY': ['cash problem', 'pay digitally', 'card payment', 'paise nahi hai',
                      'पैसे नहीं हैं', 'பணம் இல்லை'],
    'help': ['talk to someone', 'speak to a person', 'customer service', 'call me',
             'agent se baat', 'मदद चाहिए', 'உதவி வேண்டும்']
}.items() for phrase in phrases]


def classify(text):
    query = grams(text)
    score, label = max((2*len(query & x)/(len(query)+len(x)), y) for x, y in EXAMPLES)
    return label if score >= .45 else 'redirect'


def proposal(c, action, data):
    details = say(c, action)
    if action == 'address':
        details += ' · ' + ', '.join(data[k] for k in ('line1','landmark','city','pincode'))
    if action == 'reattempt':
        details += ' · ' + data['date'] + ' · ' + say(c, data['slot'])
    c['pending'] = [action, data]
    return details + ' — ' + say(c, 'confirm')


def address(c, text, check):
    fields = c.setdefault('fields', {})
    if re.search(r'(?i)(?:pin(?:code)?|पिन|பின்கோடு)[: -]*[0-9]{1,4}\s*$',text):
        fields.pop('pincode',None)
        short = re.search(r'[0-9]{1,4}\s*$',text)
        text = text[:short.start()]
    numbers = re.findall(r'(?<!\d)\d{5,}(?!\d)', text)
    if len(numbers)>1 or (numbers and len(numbers[0])>7):
        fields.pop('pincode',None)
        return say(c,'pin')
    pin = re.search(r'(?<!\d)\d{5,7}(?!\d)', text)
    if pin:
        fields.pop('pincode', None)
        text = text[:pin.start()]
    text = re.sub(r'(?i)(?:pin(?:\s*code)?|पिनकोड|पिन|பின்கோடு|அஞ்சல் குறியீடு)\s*[:\-]?\s*$','',text).strip(' ,.')
    text = re.split(r'(?i)।\s*|\.\s+|full address:|address is |it is |address:\s*',text)[-1].strip()
    parts = re.split(r'(?i)(?:^|[ ,])(?:near(?: to)?|landmark|पास में|அருகே)\s*[:\-]?\s+',text,maxsplit=1)
    if len(parts)==1 and re.search('ke paas|के पास|அருகில்',text,re.I):
        parts = re.split(r',\s*(?=[^,]+$)',re.split('ke paas|के पास|அருகில்',text,flags=re.I)[0])
    if len(parts)==2:
        fields['landmark'] = parts[1].strip(' ,.')
    line = parts[0].strip(' ,.')
    if re.search(r'\d',line) and len(line)>=4:
        fields['line1'] = line
    if pin:
        number = pin.group()
        if not re.fullmatch('[1-9][0-9]{5}',number) or not check(number):
            return say(c,'pin')
        fields['pincode'] = number
    if not fields.get('line1') or not fields.get('landmark'):
        return say(c,'ADDRESS_ISSUE')
    if not fields.get('pincode'):
        return say(c,'pin')
    return proposal(c,'address',dict(fields,city=c['city']))


def optout(text):
    return re.search(r'^\W*(?:please\s+)?stop\b(?! wasting)|\bunsubscribe\b|opt[ -]?out|don.t (?:message|contact)|do not (?:message|contact)|message mat|msg mat|संदेश मत भेज|मैसेज मत भेज|தொடர்பு கொள்ள வேண்டாம்|मैसेज बंद|संदेश बंद|செய்தி அனுப்ப வேண்டாம்',text,re.I)


def language(c, s):
    if re.search('[஀-௿]',s): return 'ta'
    if re.search('[ऀ-ॿ]',s): return 'hi'
    if re.search(r'\b(haan|nahi|kal|aaj|parso|chahiye|karo|ghar|bhej|kaun|pehle|galat|paas|pagal|bekaar|toh|kya|shaam|subah|karna|hai)\b',s): return 'hinglish'
    if re.search(r"\b(yes|please|tomorrow|today|i|the|you|my|what|send|give|can|this|deliver)\b",s): return 'en'
    return c['lang']


POLICY = 'refund|discount|free delivery|cashback|छूट|रिफंड|मुफ्त|தள்ளுபடி|இலவச|பணம் திரும்ப'

# A date or slot next to a negator is a rejected option, not a schedule. Keep
# this deterministic so the safety guard works even when intent retrieval is
# unavailable or the customer mixes scripts.
SCHEDULE_OPTION = (r'(?:\d{4}-\d{2}-\d{2}|day after tomorrow|today|tomorrow|tmrw|'
                   r'morning|afternoon|evening|monday|tuesday|wednesday|thursday|friday|saturday|sunday|'
                   r'aaj|kal|parso|subah|dopahar|dophar|sha+m|'
                   r'आज|कल|परसों|सुबह|दोपहर|शाम|'
                   r'இன்று|நாளை|மறுநாள்|காலை|மதியம்|மாலை)')
# Match complete phrases including native-script vowel marks and connecting words.
OPTION_PHRASE = rf'{SCHEDULE_OPTION}(?:\s+(?:(?:in the|ko|की|को)\s+)?{SCHEDULE_OPTION})*'
NEGATED_SCHEDULE = re.compile(
    rf"(?<!\w)(?:(?:do not|don't|not|no|cannot|can't)\s+"
    rf"(?:(?:deliver(?:y)?|come|send|make it|available)\s+)?"
    rf"(?:on\s+|in\s+the\s+)?{OPTION_PHRASE}(?!\w)|"
    rf"{OPTION_PHRASE}\s+(?:(?:is|ko|को|में)\s+)?"
    rf"(?:not|won't|will not|doesn't|does not|isn't|can't|cannot|nahi[n]?|mat|नहीं|मत|வேண்டாம்|இல்லை)(?!\w))",
    re.I,
)


def reject_negated_schedule(text):
    """Return text with rejected date/slot options removed, plus a match flag."""
    cleaned, count = NEGATED_SCHEDULE.subn(' ', text)
    return re.sub(r'\s+', ' ', cleaned).strip(' ,.;:-'), bool(count)


def turn(c, text, check, now=None):
    now = now or today()
    s = text.strip().lower().replace('’',"'")
    def has(pattern):
        return re.search(pattern,s)
    c['lang'] = language(c,s)
    c['intent'] = 'redirect'
    pending = c.pop('pending',None)
    if optout(s):
        return 'opt-out', {}
    if has(r'idiot|hell\b|fuck|stupid|useless|pagal|bekaar|bakwas|बेकार|बेवकूफ|பயனற்ற|முட்டாள்'):
        c.update(state='Closed',intent='close_politely')
        return say(c,'close')
    if has(POLICY):
        c['intent'] = 'no_promise'
        return say(c,'policy')
    if has(r'\b(human|manager|support agent|agent|representative)\b|इंसान|कर्मचारी|प्रतिनिधि|மனித|ஊழியர்|அதிகாரி'):
        c['state'] = 'Human'
        return say(c,'help')
    yes = has(r'^(yes|yeah|yep|ok(?:ay)?|confirm(?:ed)?|correct|sure|haan?|han|theek hai|हाँ|हां|जी|सही|ஆம்|சரி|ஆமாம்)[\s,.!।]*(?:correct|please|confirm|sahi hai|kar do|go ahead|सही है|சரி)?[\s,.!।]*$')
    no = has(r"^(no|nope|nahi|नहीं|இல்லை)[.!। ]*$")
    if pending and yes:
        if pending[0]=='reattempt' and pending[1]['date'] not in delivery_dates(now):
            c.pop('date', None)
            c.pop('slot', None)
            return say(c,'when')
        return tuple(pending)
    if pending and no:
        for k in ('fields','date','slot'): c.pop(k,None)
        return say(c,'ADDRESS_ISSUE' if pending[0]=='address' else 'when')
    # Treat a correction as new input. Never confirm the earlier action by inference.
    if has(r"(?:upi|prepaid|online|ऑनलाइन|यूपीआई|ஆன்லைன்).{0,18}(?:nahi|mat\b|नहीं|मत\b|வேண்டாம்|இல்லை|not\b)|(?:no|not|never|don't|do not|nahi|नहीं)\b[^.!?,]{0,18}(?:upi|prepaid|online|ऑनलाइन|यूपीआई)"):
        return say(c,'when')
    if has(r"(?:cancel|return|wapas|रद्द|वापस|ரத்து|திருப்பி).{0,12}(?:mat\b|nahi|मत\b|नहीं|வேண்டாம்|செய்யாத)|(?:मत|नहीं) (?:रद्द|वापस)"):
        return say(c,'when')
    if has("don't cancel|do not cancel|don't return|do not return|cancel mat"):
        return say(c,'when')
    if has(r'\b(?:maybe|perhaps|shayad)\b|शायद|ஒருவேளை') and has(SCHEDULE_OPTION):
        c.pop('date',None)
        c.pop('slot',None)
        c['intent']='ambiguous'
        return say(c,'when')
    s, rejected_schedule = reject_negated_schedule(s)
    if rejected_schedule:
        # A later partial reply must never revive a rejected date or time.
        c.pop('date', None)
        c.pop('slot', None)
        if not re.search(SCHEDULE_OPTION, s, re.I):
            return say(c, 'when')
    # Ask again if a customer gives conflicting options in one message.
    slots = [r'morning|subah|सुबह|காலை', r'afternoon|dopahar|dophar|दोपहर|மதிய', r'evening|sha+m|शाम|மாலை']
    days = re.findall(SCHEDULE_OPTION, s.replace('நாளை மறுநாள்','மறுநாள்'), re.I)
    choices = {word for word in days if not any(re.match(pattern, word) for pattern in slots)}
    if (sum(bool(has(pattern)) for pattern in slots)>1 or
            len(choices)>1):
        c.pop('date',None)
        c.pop('slot',None)
        c['intent']='ambiguous'
        return say(c,'when')
    if has(r"do not want to cancel|don.t want to cancel|no need to cancel|do not want to return|don.t want to return|cancel nahi|रद्द नहीं"):
        return say(c,'when')
    if has(r"cancel|\breturn\b|refuse|never ordered|did(n't| not) order|don.t want|not ordered|wapas|nahi chahiye|nahi kiya|रद्द|वापस|नहीं चाहिए|नहीं किया|வேண்டாம்|ரத்து|திருப்பி|செய்யவில்லை") or (no and c['reason']=='CUSTOMER_REFUSED'):
        return proposal(c,'rto',{'reason':'Customer confirmed refusal'})
    if has('online|upi|prepaid|payment link|pay link|ऑनलाइन|यूपीआई|ஆன்லை|இணைப்பு') and not has("no online|don't|nahi kar|cannot|can't"):
        return proposal(c,'payment-mode',{'mode':'prepaid'})
    slot = next((k for k,r in [('morning','morning|subah|सुबह|காலை'),('afternoon','afternoon|dopahar|dophar|दोपहर|மதிய'),('evening','evening|sha+m|शाम|மாலை')] if has(r)),None)
    offset = next((i for i,r in [(2,'day after tomorrow|parso|परसों|மறுநாள்'),(1,r'tomorrow|tmrw|\bkal\b|कल|நாளை'),(0,'today|aaj|आज|இன்று')] if has(r)),None)
    iso = has(r'\d{4}-\d\d-\d\d')
    day = has('monday|tuesday|wednesday|thursday|friday|saturday|sunday')
    if day:
        offset = ('monday tuesday wednesday thursday friday saturday sunday'.split().index(day.group())-now.weekday())%7
    if slot or offset is not None or iso:
        if slot: c['slot'] = slot
        if iso or offset is not None:
            c['date'] = iso.group() if iso else str(now+dt.timedelta(days=offset))
        if not c.get('date'):
            return say(c,'when')
        date = c['date']
        if date not in delivery_dates(now):
            c.pop('date',None)
            c.pop('slot',None)
            return say(c,'when')
        if c.get('slot'):
            return proposal(c,'reattempt',dict(date=str(date),slot=c['slot'],note='Customer confirmed in chat'))
        return say(c,'when')
    if has(r'address|landmark|pincode|flat |house |near |पता|முகவரி|\d{5,}') or 'fields' in c or (c['reason']=='ADDRESS_ISSUE' and has(r'\d')):
        return address(c,text,check)
    if yes and c['reason']=='COD_NOT_READY' and len(c.get('events',[]))<=3:
        return proposal(c,'payment-mode',{'mode':'prepaid'})
    if yes or has('want it|chahiye|चाहिए|வேண்டும்'):
        return say(c,'when')
    label = classify(s)
    if label=='help': c['state']='Human'
    if label!='redirect': return say(c,label)
    return say(c,'redirect')+' '+say(c,c['reason'] if c['reason'] in ['ADDRESS_ISSUE','COD_NOT_READY','CUSTOMER_REFUSED'] else 'when')
