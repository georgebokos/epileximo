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

# Το pypdf βάζει κενά μέσα στις ημερομηνίες («24 . 11 . 2026»,
# «16 -09-2026»): 87 από τα 122 κείμενα έχουν τέτοιες. Κενά ΜΟΝΟ της
# ίδιας γραμμής — όχι αλλαγή γραμμής, που θα ένωνε άσχετους αριθμούς.
RE_DATE   = re.compile(r'(\d{1,2})[ \t ]*[/.\-][ \t ]*(\d{1,2})[ \t ]*[/.\-][ \t ]*(\d{4})')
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
# Τα τέσσερα τελευταία είναι γενικά: πιάνουν και ορόσημα («έως και την
# Τρίτη 19 Μαρτίου 2024» για την πραγματοποίηση αγορών). Αρκούν όταν
# δίνουν ημερομηνία μέσα στο παράθυρο, αλλά ΔΕΝ χρησιμεύουν ως εφεδρική
# τιμή για να κριθεί μια πρόσκληση ληγμένη.
KEYS_TO_STRONG = set(KEYS_TO[:-4])

# Έναρξη υποβολών. Ίδια σειρά με τον browser (index.html, const df): από το
# ειδικότερο προς το γενικότερο, ώστε η «ΗΜΕΡΟΜΗΝΙΑ ΕΝΑΡΞΗΣ ΗΛΕΚΤΡΟΝΙΚΗΣ
# ΥΠΟΒΟΛΗΣ» να κερδίζει τη σκέτη «ΗΜΕΡΟΜΗΝΙΑ ΕΝΑΡΞΗΣ» (που πιάνει και την
# έναρξη επιλεξιμότητας δαπανών).
KEYS_FROM = ['ΗΜΕΡΟΜΗΝΙΑ ΕΝΑΡΞΗΣ ΗΛΕΚΤΡΟΝΙΚΗΣ ΥΠΟΒΟΛΗΣ',
             'ΕΝΑΡΞΗ ΗΛΕΚΤΡΟΝΙΚΗΣ ΥΠΟΒΟΛΗΣ',
             'ΗΜΕΡΟΜΗΝΙΑ ΕΝΑΡΞΗΣ ΥΠΟΒΟΛΗΣ', 'ΕΝΑΡΞΗ ΥΠΟΒΟΛΗΣ',
             'ΗΜΕΡΟΜΗΝΙΑ ΕΝΑΡΞΗΣ', 'ΑΡΧΙΖΕΙ ΤΗΝ',
             'ΥΠΟΒΟΛΗ ΤΩΝ ΑΙΤΗΣΕΩΝ ΑΡΧΙΖΕΙ']

_WS   = re.compile(r'[ \t ]+')
_NUM  = re.compile(r'^\d{1,2}$')
_CAP  = re.compile(r'^[Α-ΩΆ-Ώ]')
_PCT  = re.compile(r'^(?:έως|ΕΩΣ|μέχρι|ΜΕΧΡΙ)?\s*\d{1,3}(?:,\d{1,2})?\s*%$')
_LOW  = re.compile(r'^[α-ωά-ώ]')
_END  = re.compile(r'[.:;%!·]$')
_ACRO = re.compile(r'^[Α-ΩΆ-Ώ]{2,10}$')
_PAREN = re.compile(r'\(\s*$')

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

def _near(N, keys, rx, win, today, pick=None):
    """pick=None σημαίνει «η μεταγενέστερη του παραθύρου» (όπως η λήξη).
       pick='first' σημαίνει «η πρώτη» — έτσι διαβάζεται η έναρξη, αλλιώς
       το παράθυρο «Έναρξη … Λήξη …» δίνει τη λήξη και στα δύο πεδία."""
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
                ch = allm[0] if pick == 'first' else _pick_latest(allm, today)
                if ch:
                    return ch
    return None

def _label(N, keys, today):
    """Ημερομηνία ΠΡΙΝ από παρενθετική ετικέτα.

    Πιστή μεταφορά του `dateLabel` του index.html. Οι προσκλήσεις των
    ΤΠΑ/ΠΠΑ γράφουν «… από 14/12/2026 (ΗΜΕΡΟΜΗΝΙΑ ΕΝΑΡΞΗΣ ΥΠΟΒΟΛΗΣ
    ΠΡΟΤΑΣΗΣ) έως την 30/06/2027 (ΗΜΕΡΟΜΗΝΙΑ ΛΗΞΗΣ ΥΠΟΒΟΛΗΣ ΠΡΟΤΑΣΗΣ)»:
    κοιτώντας μόνο μπροστά, η λήξη δεν βρισκόταν ποτέ."""
    for k in keys:
        start = 0
        while True:
            i = N.find(k, start)
            if i < 0:
                break
            start = i + 1
            pre = N[max(0, i - 100):i]
            if not _PAREN.search(pre):
                continue
            seg = pre + k
            if VETO_TO.search(seg):
                continue
            if not NEED_SUB.search(seg):
                continue
            for rx in (RE_DATE, RE_DATEGR):
                allm = list(rx.finditer(pre))
                if allm:
                    v = _iso(allm[-1])   # η πιο κοντινή στην ετικέτα
                    if v:
                        return v
    return ''


def deadline(raw, posted=None, today=None):
    """Επιστρέφει 'YYYY-MM-DD' ή ''. `posted` = ημερομηνία ανάρτησης."""
    import datetime
    today = today or datetime.date.today()
    N = norm_keep(reflow(raw.replace('\r\n', '\n')))
    # Πρόσκληση του 2026 δεν έχει κανονικά προθεσμία υποβολής το 2021:
    # συνήθως είναι αναφορά σε παλιότερη περίοδο, γι' αυτό προτιμάται
    # πάντα ημερομηνία εντός του παραθύρου.
    lim = ''
    if posted:
        try:
            lim = (datetime.date.fromisoformat(posted)
                   - datetime.timedelta(days=365)).isoformat()
        except ValueError:
            lim = ''
    v = _label(N, KEYS_TO, today)
    if v and not (lim and v < lim):
        return v
    old_v = ''
    for k in KEYS_TO:
        for rx in (RE_DATE, RE_DATEGR):
            m = _near(N, [k], rx, 260, today)
            if not m:
                continue
            v = _iso(m)
            if not v:
                continue
            if lim and v < lim and k in KEYS_TO_STRONG:
                # ΔΕΝ το πετάμε πια: κενή τιμή σημαίνει «ανοιχτή για πάντα»,
                # και έτσι τροποποιήσεις παλιών προσκλήσεων (π.χ. πίνακας
                # υποβολών που έκλεισε το 2024) εμφανίζονταν ως ενεργές.
                # Κρατιέται ως εφεδρική: ισχύει μόνο αν δεν βρεθεί νεότερη.
                if not old_v:
                    old_v = v
                continue
            if lim and v < lim:
                continue
            return v
    return old_v


def start(raw, date_to='', posted=None, today=None):
    """Ημερομηνία ΕΝΑΡΞΗΣ υποβολών, 'YYYY-MM-DD' ή ''.

    Χρειάζεται για να ξεχωρίσει η πρόσκληση που «τρέχει τώρα» από εκείνη
    που «αναμένεται»: αναρτήθηκε, αλλά οι υποβολές ανοίγουν αργότερα.

    Πιστή μεταφορά του `const df` του index.html — ίδια κλειδιά, ίδιο
    παράθυρο, ίδιο βέτο, και η ΠΡΩΤΗ ημερομηνία του παραθύρου (όχι η
    μεταγενέστερη, που είναι η λήξη).
    """
    import datetime
    today = today or datetime.date.today()
    N = norm_keep(reflow(raw.replace('\r\n', '\n')))
    # Οι υποβολές δεν ανοίγουν χρόνια μετά την ανάρτηση: ημερομηνία τόσο
    # μακρινή είναι άλλο ορόσημο (έναρξη επιλεξιμότητας δαπανών,
    # ολοκλήρωση έργου). Ίδιο όριο με τον browser (dfLim στο index.html).
    lim = ''
    if posted:
        try:
            lim = (datetime.date.fromisoformat(posted)
                   + datetime.timedelta(days=365)).isoformat()
        except ValueError:
            lim = ''
    v = _label(N, KEYS_FROM, today)
    if v and not (lim and v > lim):
        return '' if (date_to and v > date_to) else v
    for k in KEYS_FROM:
        for rx in (RE_DATE, RE_DATEGR):
            m = _near(N, [k], rx, 260, today, pick='first')
            if not m:
                continue
            v = _iso(m)
            if not v:
                continue
            if lim and v > lim:
                continue
            # Έναρξη υποβολών μετά τη λήξη τους δεν υπάρχει: σημαίνει ότι
            # το παράθυρο της «έναρξης» έπιασε την καταληκτική ημερομηνία.
            if date_to and v > date_to:
                return ''
            return v
    return ''
