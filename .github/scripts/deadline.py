# -*- coding: utf-8 -*-
"""Καταληκτική ημερομηνία υποβολής από το κείμενο της πρόσκλησης.

Πιστή μεταφορά της λογικής που τρέχει στον browser (reflow → normKeep →
near → dateNear στο index.html). Υπάρχει ξεχωριστά εδώ για έναν λόγο: η
λίστα προσκλήσεων πρέπει να ταξινομείται κατά προθεσμία ΠΡΙΝ ανοίξει ο
χρήστης οτιδήποτε, και δεν γίνεται να κατέβουν 30 PDF στον browser.

Η τιμή είναι ένδειξη για ταξινόμηση και προειδοποίηση. Μέσα στην ενότητα
ισχύει πάντα ό,τι βγάζει η ανάλυση του browser.
"""
import re

ACC = {'ά':'Α','έ':'Ε','ή':'Η','ί':'Ι','ό':'Ο','ύ':'Υ','ώ':'Ω','ϊ':'Ι','ϋ':'Υ','ΐ':'Ι','ΰ':'Υ',
       'Ά':'Α','Έ':'Ε','Ή':'Η','Ί':'Ι','Ό':'Ο','Ύ':'Υ','Ώ':'Ω','Ϊ':'Ι','Ϋ':'Υ','ς':'Σ'}
MONTHS = {'ΙΑΝΟΥΑΡΙΟΥ':1,'ΦΕΒΡΟΥΑΡΙΟΥ':2,'ΜΑΡΤΙΟΥ':3,'ΑΠΡΙΛΙΟΥ':4,'ΜΑΙΟΥ':5,'ΙΟΥΝΙΟΥ':6,
          'ΙΟΥΛΙΟΥ':7,'ΑΥΓΟΥΣΤΟΥ':8,'ΣΕΠΤΕΜΒΡΙΟΥ':9,'ΟΚΤΩΒΡΙΟΥ':10,'ΝΟΕΜΒΡΙΟΥ':11,'ΔΕΚΕΜΒΡΙΟΥ':12}

RE_DATE   = re.compile(r'(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})')
RE_DATEGR = re.compile(r'(\d{1,2})\s*(?:ης|ΗΣ)?\s+([Α-Ω]{4,12})\s+(\d{4})')

VETO_TO = re.compile(
    r'ΕΠΙΛΕΞΙΜΟΤΗΤΑΣ (?:ΤΩΝ )?ΔΑΠΑΝ|ΠΡΟΓΡΑΜΜΑΤΙΚΗΣ ΠΕΡΙΟΔΟΥ|'
    r'ΟΛΟΚΛΗΡΩΣΗΣ (?:ΤΟΥ )?(?:ΕΡΓΟΥ|ΦΥΣΙΚΟΥ|ΕΠΕΝΔΥΤΙΚ)|ΚΑΤΑΒΟΛΗΣ|'
    r'ΕΠΙΛΕΞΙΜΗΣ ΔΑΠΑΝΗΣ|ΔΙΑΘΕΣΙΜΟΤΗΤΑΣ|ΕΠΙΛΕΞΙΜΟΤΗΤΑΣ ΤΗΣ ΠΕΡΙΟΔΟΥ|'
    r'COOLING ?OFF|ΜΕΤΑΒΑΤΙΚΗΣ ΠΕΡΙΟΔΟΥ|ΕΞΑΡΓΥΡΩΣ|ΥΠΟΒΟΛΗΣ ΕΝΣΤΑΣ')
NEED_SUB = re.compile(r'ΥΠΟΒΟΛ|ΑΙΤΗΣ|ΠΡΟΤΑΣΕΩΝ|ΠΡΟΤΑΣΗΣ')

KEYS_TO = ['ΚΑΤΑΛΗΚΤΙΚΗ ΗΜΕΡΟΜΗΝΙΑ ΗΛΕΚΤΡΟΝΙΚΗΣ ΥΠΟΒΟΛΗΣ',
           'ΚΑΤΑΛΗΚΤΙΚΗ ΗΜΕΡΟΜΗΝΙΑ ΥΠΟΒΟΛΗΣ','ΚΑΤΑΛΗΚΤΙΚΗ ΗΜΕΡΟΜΗΝΙΑ ΚΑΙ ΩΡΑ',
           'ΛΗΞΗ ΥΠΟΒΟΛΗΣ','ΛΗΞΗΣ ΥΠΟΒΟΛΗΣ','ΗΜΕΡΟΜΗΝΙΑ ΛΗΞΗΣ ΥΠΟΒΟΛΗΣ',
           'ΜΕ ΚΑΤΑΛΗΚΤΙΚΗ ΗΜΕΡΟΜΗΝΙΑ','ΚΑΤΑΛΗΚΤΙΚΗ ΗΜΕΡΟΜΗΝΙΑ',
           'ΗΜΕΡΟΜΗΝΙΑ ΛΗΞΗΣ','ΛΗΓΕΙ ΤΗΝ','ΕΩΣ ΚΑΙ ΤΗΝ','ΜΕΧΡΙ ΚΑΙ ΤΗΝ']

_WS   = re.compile(r'[ \t ]+')
_NUM  = re.compile(r'^\d{1,2}$')
_CAP  = re.compile(r'^[Α-ΩΆ-Ώ]')
_PCT  = re.compile(r'^(?:έως|ΕΩΣ|μέχρι|ΜΕΧΡΙ)?\s*\d{1,3}(?:,\d{1,2})?\s*%$')
_LOW  = re.compile(r'^[α-ωά-ώ]')
_END  = re.compile(r'[.:;%!·]$')
_ACRO = re.compile(r'^[Α-ΩΆ-Ώ]{2,10}$')

def reflow(R):
    src = [_WS.sub(' ', l).strip() for l in R.split('\n')]
    out = []
    i = 0
    while i < len(src):
        l = src[i]
        if l == '':
            if out and out[-1] != '':
                out.append('')
            i += 1
            continue
        if (_NUM.match(l) and i + 1 < len(src)
                and _CAP.match(src[i+1]) and len(src[i+1]) >= 8):
            src[i+1] = l + '. ' + src[i+1]
            i += 1
            continue
        prev = out[-1] if out else ''
        if prev and _PCT.match(l):
            out[-1] = prev + ' ' + l
            i += 1
            continue
        if len(prev) > 25 and _LOW.match(l) and not _END.search(prev):
            out[-1] = prev + ' ' + l
            i += 1
            continue
        if len(prev) > 25 and _ACRO.match(l) and not _END.search(prev):
            out[-1] = prev + ' ' + l
            i += 1
            continue
        out.append(l)
        i += 1
    return '\n'.join(out)

def norm_keep(s):
    """Κεφαλαία χωρίς τόνους, ΙΔΙΟΥ μήκους — οι θέσεις πρέπει να ταιριάζουν."""
    o = []
    for ch in s:
        m = ACC.get(ch)
        if m is not None:
            o.append(m)
            continue
        u = ch.upper()
        o.append(u if len(u) == 1 else ch)
    return ''.join(o)

def _iso(m):
    g = m.groups()
    if MONTHS.get(g[1]) is not None:
        return '%s-%02d-%02d' % (g[2], MONTHS[g[1]], int(g[0]))
    d, mo, y = int(g[0]), int(g[1]) if g[1].isdigit() else 0, int(g[2])
    if d > 31 or mo > 12 or mo < 1 or y < 2014 or y > 2040:
        return ''
    return '%04d-%02d-%02d' % (y, mo, d)

def _pick_latest(all_m, today):
    """Σε τροποποίηση ο πίνακας γράφει «30/01/2026 → 28/05/2026»: ισχύει η
       μεταγενέστερη, αρκεί να μην απέχει πάνω από δύο χρόνια."""
    if len(all_m) < 2:
        return all_m[0]
    scored = [(m, _iso(m)) for m in all_m]
    scored = [x for x in scored if x[1]]
    if not scored:
        return all_m[0]
    scored.sort(key=lambda x: x[1], reverse=True)
    lim = (today + __import__('datetime').timedelta(days=730)).isoformat()
    for m, v in scored:
        if v <= lim:
            return m
    return scored[-1][0]

def _near(N, keys, rx, win, today):
    for k in keys:
        start = 0
        while True:
            i = N.find(k, start)
            if i < 0:
                break
            start = i + 1
            seg = N[i:min(len(N), i + len(k) + win)]
            if VETO_TO.search(seg):
                continue
            if not NEED_SUB.search(seg):
                continue
            allm = list(rx.finditer(seg))
            if allm:
                ch = _pick_latest(allm, today)
                if ch:
                    return ch
    return None

def deadline(raw, posted=None, today=None):
    """Επιστρέφει 'YYYY-MM-DD' ή ''. `posted` = ημερομηνία ανάρτησης."""
    import datetime
    today = today or datetime.date.today()
    N = norm_keep(reflow(raw.replace('\r\n', '\n')))
    for k in KEYS_TO:
        for rx in (RE_DATE, RE_DATEGR):
            m = _near(N, [k], rx, 260, today)
            if not m:
                continue
            v = _iso(m)
            if v:
                # Πρόσκληση του 2026 δεν έχει προθεσμία υποβολής το 2021:
                # είναι αναφορά σε παλιότερη περίοδο.
                if posted:
                    try:
                        lim = (datetime.date.fromisoformat(posted)
                               - datetime.timedelta(days=365)).isoformat()
                        if v < lim:
                            continue
                    except ValueError:
                        pass
                return v
    return ''
