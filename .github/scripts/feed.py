#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ημερήσιος συλλέκτης νέων προσκλήσεων για το «Επιλέξιμο».

Τρέχει στο GitHub Actions (όχι στον browser του χρήστη) και γράφει το
espa/feed.json, το οποίο η εφαρμογή διαβάζει από το ίδιο origin — έτσι
αποφεύγεται το CORS, χωρίς να χρειάζεται διακομιστής.

Κύρια πηγή: το opendata API της Διαύγειας. Κάθε πρόσκληση δημόσιου φορέα
αναρτάται εκεί με ΑΔΑ, οπότε είναι η μόνη πηγή που καλύπτει ταυτόχρονα
υπουργεία, περιφέρειες και τις ~50 ΟΤΔ των τοπικών προγραμμάτων LEADER.

Δευτερεύουσες πηγές: RSS των επίσημων ιστοσελίδων, όπου υπάρχει. Μια πηγή
που αποτυγχάνει ΔΕΝ ρίχνει το τρέξιμο — καταγράφεται στο feed.json ως
εκτός λειτουργίας, ώστε να φαίνεται στη διεπαφή.
"""
import json, os, re, sys, time, hashlib, datetime, urllib.parse, urllib.request
from xml.etree import ElementTree

HERE = os.path.dirname(os.path.abspath(__file__))
OUT  = os.path.normpath(os.path.join(HERE, '..', '..', 'feed.json'))
PROGRAMS = os.path.normpath(os.path.join(HERE, '..', '..', 'programs.json'))
DOCS = os.path.normpath(os.path.join(HERE, '..', '..', 'calls'))
DOC_MAX   = int(os.environ.get('FEED_DOCS', '30'))    # πόσα έγγραφα κρατάμε φρέσκα
DOC_KEEP  = 120                                       # ημέρες πριν σβηστούν
TEXT_CAP  = 900_000                                   # χαρακτήρες ανά έγγραφο
UA   = 'epileximo-feed/1.0 (+https://epileximo.gr)'
DAYS = int(os.environ.get('FEED_DAYS', '21'))     # πόσο πίσω κοιτάμε κάθε μέρα
KEEP = 500                                        # πόσα κρατάμε συνολικά

DV = 'https://diavgeia.gov.gr/opendata'

# ── Αναζητήσεις στη Διαύγεια ────────────────────────────────────────────
# Η αναζήτηση κάνει AND όλους τους όρους, οπότε οι φράσεις είναι σύντομες.
QUERIES = [
    # Στοχευμένες φράσεις: μικρός θόρυβος, υψηλή ακρίβεια
    ('πρόσκληση υποβολής αιτήσεων στήριξης', ['ΕΣΠΑ']),
    ('υποβολής αιτήσεων στήριξης',           []),
    ('αιτήσεων στήριξης',                    []),
    ('πρόσκληση υποβολής αιτήσεων',          []),
    ('πρόσκληση υποβολής προτάσεων',         []),
    ('τοπικού προγράμματος LEADER',          ['LEADER']),
    ('πρόσκληση LEADER',                     ['LEADER']),
    ('Στρατηγικού Σχεδίου ΚΑΠ',              ['Αγροτικά']),
    ('πρόσκληση ενίσχυσης',                  ['Επιχειρηματικότητα']),
    ('πρόσκληση χρηματοδότησης',             []),
    ('προκήρυξη προγράμματος',               []),
    ('πρόσκληση επιχορήγησης',               ['Επιχειρηματικότητα']),
    # Ευρείες φράσεις: πολύς θόρυβος, τον κόβουν τα φίλτρα παρακάτω
    ('πρόσκληση για την υποβολή',            []),
    ('ΠΡΟΣΚΛΗΣΗ ΥΠΟΒΟΛΗΣ',                   []),
]

# Μια ανάρτηση κρατιέται μόνο αν μοιάζει με ΠΡΟΣΚΛΗΣΗ προγράμματος…
POS = re.compile(
    r'(προσκλησ|προκηρυξ)', re.I)
POS2 = re.compile(
    r'(αιτησεων στηριξης|στηριξης|ενισχυσ|επιχορηγ|χρηματοδοτησ|leader|clld|'
    r'εσπα|υπομετρο|παρεμβασ|τοπικο προγραμμα|επενδυτικ|δικαιουχ|'
    r'ταμειο αναкαμψης|στρατηγικου σχεδιου|κα[ΠΠπ] 2023|αναπτυξιακου νομου)', re.I)
# …και δεν είναι απόφαση που απλώς ΑΝΑΦΕΡΕΙ μια πρόσκληση.
NEG = re.compile(
    r'(αναληψη υποχρεωσ|μισθοδοσ|αποδοχ|χρηματικο ενταλμα|δεσμευση πιστωσ|'
    r'εγκριση δαπαν|απευθειας αναθεσ|προμηθει|συναψη συμβασ|πληρωση θεσ|'
    r'ορισμος επιτροπ|συγκροτηση|πρακτικ|εγκριση η μη|εγκριση υποβολησ|'
    r'υποβολη προτασης στο πλαισιο|αποφασης ενταξης|ενταξη πραξ|'
    r'ανακληση|ακυρωτικ|απολογισμ|ισολογισμ|καταβολη|πληρωμη|'
    r'ερευνα αγορας|προσφορ|παραιτησ|εισηγηση για|'
    r'συμβασ[ηη]? εργασιας|ωφελουμεν|εκμισθωσ|μισθωσ|παραχωρησ|'
    r'υποτροφ|εθελοντ|καθαριοτητ|φυλαξ|ασφαλισ|καυσιμ|τροφιμ|πετρελαι|'
    r'μελων|εγγραφη|κληρωσ|μετακινησ|φιλοξεν|σιτισ|ιατρ|φαρμακ|'
    r'διακηρυξ|διαγωνισμ|αναδοχ|μελετητ[ωη]ν μητρω)', re.I)

TAGRULES = [
    ('Προδημοσίευση',      r'προδημοσ|επικε[ίι]μεν|προγραμματισμ[όο]ς προσκλ|σχ[έε]διο πρ[όο]σκλησ'),
    ('Τροποποίηση',        r'τροποπο[ίι]ηση|ορθ[ήη] επαν[άα]ληψη|παρ[άα]ταση'),
    ('Δημόσιοι φορείς',    r'\bΤΠΑ\b|\bΠΠΑ\b|τεχνικ[όο] πρ[όο]γραμμα|δ[ήη]μο[υς]|περιφ[έε]ρεια[ς]? '),
    ('Επιχειρήσεις',       r'επιχειρ[ήη]σ|\bΜΜΕ\b|ιδιωτ|επενδυτικ[όο] σχ[έε]διο'),
    ('LEADER',             r'leader|clld|τοπικ[όο] πρ[όο]γραμμα|οτδ'),
    ('Αγροτικά',           r'αγροτικ|κα[πΠ] 2023|υπομ[έε]τρο|μεταπο[ίι]ηση γεωργικ|αλιε[ίι]α'),
    ('Τουρισμός',          r'τουρισ|καταλ[ύυ]μα|ξενοδοχ'),
    ('Ψηφιακά',            r'ψηφιακ|digital|πληροφορικ'),
    ('Ενέργεια',           r'ενεργειακ|εξοικον[όο]μηση|ΑΠΕ|φωτοβολτα'),
    ('Μεταποίηση',         r'μεταπο[ίι]ηση|βιομηχαν|παραγωγικ'),
    ('Απασχόληση',         r'απασχ[όο]ληση|κατ[άα]ρτιση|ανεργ'),
    ('Νεοφυής',            r'νεοφυ|startup|καινοτομ'),
]

def log(*a): print(*a, file=sys.stderr, flush=True)

def get(url, timeout=45):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def get_json(url, timeout=45):
    return json.loads(get(url, timeout).decode('utf-8', 'replace'))

def strip_acc(s):
    tbl = str.maketrans('άέήίόύώϊϋΐΰΆΈΉΊΌΎΏΪΫς', 'αεηιουωιυιυΑΕΗΙΟΥΩΙΥσ')
    return (s or '').translate(tbl)

def tags_for(text):
    t = strip_acc(text).lower()
    out = []
    for name, rx in TAGRULES:
        if re.search(strip_acc(rx).lower(), t):
            out.append(name)
    return out

def organizations():
    """uid → όνομα φορέα. Αν αποτύχει, δουλεύουμε χωρίς ονόματα."""
    try:
        d = get_json(DV + '/organizations.json', timeout=90)
        orgs = d.get('organizations', d if isinstance(d, list) else [])
        return {str(o.get('uid')): (o.get('label') or '').strip() for o in orgs}
    except Exception as e:
        log('! μητρώο φορέων: ', e)
        return {}

PAGES = int(os.environ.get('FEED_PAGES', '3'))

def diavgeia(subject, extra_tags, since, orgmap):
    rows = []
    for page in range(PAGES):
        url = (DV + '/search.json?subject=' + urllib.parse.quote(subject) +
               '&from_date=' + since + '&size=100&page=' + str(page) + '&sort=recent')
        d = get_json(url)
        got = d.get('decisions', [])
        rows += got
        if len(got) < 100:
            break
        time.sleep(0.4)
    items = []
    for x in rows:
        subj = re.sub(r'\s+', ' ', (x.get('subject') or '')).strip()
        if not subj:
            continue
        flat = strip_acc(subj)
        if not (POS.search(flat) and POS2.search(flat)):
            continue
        if NEG.search(flat):
            continue
        ada = x.get('ada') or ''
        ts  = x.get('issueDate') or x.get('publishTimestamp')
        day = (datetime.datetime.utcfromtimestamp(ts / 1000).strftime('%Y-%m-%d')
               if ts else '')
        org = orgmap.get(str(x.get('organizationId')), '')
        items.append({
            'id':      'dv:' + ada,
            'title':   subj[:300],
            'org':     org[:140],
            'date':    day,
            'source':  'Διαύγεια',
            'url':     'https://diavgeia.gov.gr/decision/view/' + urllib.parse.quote(ada),
            'doc':     x.get('documentUrl') or '',
            'tags':    sorted(set(tags_for(subj) + extra_tags)),
        })
    return items

def rss(name, url):
    raw = get(url, timeout=30)
    root = ElementTree.fromstring(raw)
    items = []
    for it in root.iter():
        if it.tag.lower().endswith('item') or it.tag.lower().endswith('entry'):
            def pick(*names):
                for n in names:
                    for ch in it:
                        if ch.tag.lower().endswith(n):
                            return (ch.text or '').strip() or (ch.attrib.get('href') or '')
                return ''
            title = re.sub(r'\s+', ' ', pick('title'))
            link  = pick('link', 'id')
            if not title or not link:
                continue
            flat = strip_acc(title)
            if not POS.search(flat):
                continue
            day = ''
            m = re.search(r'(\d{4})-(\d{2})-(\d{2})', pick('pubdate', 'published', 'updated', 'date'))
            if m:
                day = m.group(0)
            items.append({
                'id':     'rss:' + hashlib.sha1(link.encode()).hexdigest()[:16],
                'title':  title[:300], 'org': name, 'date': day,
                'source': name, 'url': link, 'doc': '',
                'tags':   tags_for(title),
            })
    return items

# RSS επίσημων ιστοσελίδων. Όποια δεν απαντά, σημειώνεται ως εκτός λειτουργίας
# στο feed.json — δεν ρίχνει το τρέξιμο και φαίνεται στη διεπαφή.
RSS_SOURCES = [
    ('ΕΣΠΑ',                 'https://www.espa.gr/el/_layouts/15/feed.aspx?xsl=1&web=%2Fel&page=0ac1f1b1-1f5e-4b53-9c53-1a4f4c2b1f3e&wp=00000000-0000-0000-0000-000000000000'),
    ('Ανταγωνιστικότητα',    'https://www.antagonistikotita.gr/feed/'),
    ('Αγροτική Ανάπτυξη',    'https://www.agrotikianaptixi.gr/el/rss.xml'),
]

def check_links():
    """Οι επίσημες σελίδες αλλάζουν διευθύνσεις και πέφτουν. Τις ελέγχουμε κάθε
       μέρα από τους runners του GitHub, που έχουν καθαρό δίκτυο, και γράφουμε
       την κατάσταση στο feed.json ώστε να φαίνεται στη διεπαφή."""
    try:
        cat = json.load(open(PROGRAMS, encoding='utf-8'))
    except Exception as e:
        log('! κατάλογος προγραμμάτων:', e)
        return {}
    urls = []
    for pr in cat.get('programs', []):
        urls.append(pr.get('url'))
        for l in pr.get('links', []):
            urls.append(l[1] if isinstance(l, list) else l.get('u'))
    out = {}
    for u in [x for x in dict.fromkeys(urls) if x]:
        try:
            req = urllib.request.Request(u, headers={'User-Agent': UA, 'Accept': 'text/html,*/*'})
            with urllib.request.urlopen(req, timeout=25) as r:
                out[u] = r.status
        except urllib.error.HTTPError as e:
            out[u] = e.code
        except Exception as e:
            out[u] = str(e)[:60]
        time.sleep(0.3)
    ok = sum(1 for v in out.values() if v == 200)
    log(f'✓ σύνδεσμοι καταλόγου: {ok}/{len(out)} απαντούν')
    return out

def fetch_docs(items):
    """Κατεβάζει το PDF κάθε πρόσκλησης από τη Διαύγεια και αποθηκεύει το
       κείμενό του. Έτσι ο χρήστης πατάει «Ανάλυση» και η πρόσκληση είναι ήδη
       εκεί — δεν χρειάζεται να ψάξει, να κατεβάσει και να ανεβάσει αρχεία.
       Μόνο ο διακομιστής μπορεί να το κάνει: ο browser το εμποδίζει το CORS."""
    try:
        from pypdf import PdfReader
    except ImportError:
        log('! pypdf δεν είναι εγκατεστημένο — παράλειψη εγγράφων')
        return 0
    os.makedirs(DOCS, exist_ok=True)
    got = 0
    for it in items[:DOC_MAX]:
        ada = it['id'][3:] if it['id'].startswith('dv:') else None
        if not ada or not it.get('doc'):
            continue
        out = os.path.join(DOCS, ada + '.json')
        if os.path.exists(out):
            it['hasText'] = True
            continue
        try:
            # Το documentUrl της Διαύγειας έχει ελληνικό ΑΔΑ — χρειάζεται
            # ποσοστιαία κωδικοποίηση, αλλιώς η urllib σκάει σε ascii
            u = urllib.parse.urlsplit(it['doc'])
            url = urllib.parse.urlunsplit((u.scheme, u.netloc,
                      urllib.parse.quote(u.path), u.query, ''))
            raw = get(url, timeout=60)
            if not raw.startswith(b'%PDF'):
                continue
            import io as _io
            rd = PdfReader(_io.BytesIO(raw))
            txt = '\n'.join((pg.extract_text() or '') for pg in rd.pages)
            if len(txt.strip()) < 400:          # σαρωμένο PDF: εικόνα, όχι κείμενο
                continue
            json.dump({'ada': ada, 'title': it['title'], 'org': it.get('org', ''),
                       'date': it.get('date', ''), 'url': it['url'],
                       'pages': len(rd.pages), 'text': txt[:TEXT_CAP]},
                      open(out, 'w', encoding='utf-8'), ensure_ascii=False)
            it['hasText'] = True
            got += 1
        except Exception as e:
            log(f'  ! {ada}: {str(e)[:70]}')
        time.sleep(0.5)

    # Καθάρισμα: ό,τι είναι παλαιότερο από DOC_KEEP ημέρες φεύγει
    cut = (datetime.date.today() - datetime.timedelta(days=DOC_KEEP)).isoformat()
    for f in os.listdir(DOCS):
        if not f.endswith('.json'):
            continue
        try:
            d = json.load(open(os.path.join(DOCS, f), encoding='utf-8'))
            if (d.get('date') or '9999') < cut:
                os.remove(os.path.join(DOCS, f))
        except Exception:
            pass
    have = {f[:-5] for f in os.listdir(DOCS) if f.endswith('.json')}
    for it in items:
        if it['id'].startswith('dv:') and it['id'][3:] in have:
            it['hasText'] = True
    log(f'✓ έγγραφα: {got} νέα, {len(have)} συνολικά')
    return got


def main():
    since = (datetime.date.today() - datetime.timedelta(days=DAYS)).isoformat()
    sources, items = [], {}

    orgmap = organizations()
    sources.append({'name': 'Μητρώο φορέων Διαύγειας', 'ok': bool(orgmap),
                    'note': f'{len(orgmap)} φορείς'})

    for subject, extra in QUERIES:
        try:
            got = diavgeia(subject, extra, since, orgmap)
            for it in got:
                items.setdefault(it['id'], it)
            sources.append({'name': f'Διαύγεια: «{subject}»', 'ok': True,
                            'note': f'{len(got)} σχετικές'})
            log(f'✓ Διαύγεια «{subject}»: {len(got)}')
        except Exception as e:
            sources.append({'name': f'Διαύγεια: «{subject}»', 'ok': False, 'note': str(e)[:120]})
            log(f'! Διαύγεια «{subject}»: {e}')
        time.sleep(0.7)

    for name, url in RSS_SOURCES:
        try:
            got = rss(name, url)
            for it in got:
                items.setdefault(it['id'], it)
            sources.append({'name': f'RSS: {name}', 'ok': True, 'note': f'{len(got)} σχετικές'})
            log(f'✓ RSS {name}: {len(got)}')
        except Exception as e:
            sources.append({'name': f'RSS: {name}', 'ok': False, 'note': str(e)[:120]})
            log(f'! RSS {name}: {e}')

    # Συγχώνευση με ό,τι υπάρχει ήδη, κρατώντας το πότε πρωτοεμφανίστηκε
    old = {}
    if os.path.exists(OUT):
        try:
            prev = json.load(open(OUT, encoding='utf-8'))
            old = {i['id']: i for i in prev.get('items', [])}
        except Exception:
            pass
    today = datetime.date.today().isoformat()
    for k, v in items.items():
        v['firstSeen'] = old.get(k, {}).get('firstSeen', today)
    merged = dict(old)
    merged.update(items)

    out = sorted(merged.values(),
                 key=lambda i: (i.get('date') or '', i.get('firstSeen') or ''),
                 reverse=True)[:KEEP]

    # Τα κείμενα των προσκλήσεων, ώστε η ανάλυση να γίνεται με ένα κλικ
    if not os.environ.get('FEED_SKIP_DOCS'):
        fetch_docs(out)
    else:
        log('— έγγραφα: παραλείφθηκαν')
    # Σε περιορισμένο δίκτυο ο έλεγχος δίνει ψευδή αρνητικά· παραλείπεται ρητά.
    if os.environ.get('FEED_SKIP_LINKS'):
        links = {}
        log('— έλεγχος συνδέσμων: παραλείφθηκε')
    else:
        links = check_links()
        ok   = sum(1 for v in links.values() if v == 200)
        # Ένα timeout ή κλειστή σύνδεση σημαίνει συνήθως ότι ο ελληνικός φορέας
        # μπλοκάρει τους runners του GitHub, όχι ότι ο σύνδεσμος είναι σπασμένος.
        # Σπασμένος είναι μόνο ο αριθμητικός κωδικός σφάλματος.
        broken = sum(1 for v in links.values() if isinstance(v, int) and v >= 400)
        quiet  = len(links) - ok - broken
        sources.append({'name': 'Σύνδεσμοι καταλόγου προγραμμάτων',
                        'ok': broken == 0,
                        'note': f'{ok} απαντούν, {broken} σπασμένοι'
                                + (f', {quiet} δεν απάντησαν στον έλεγχο' if quiet else '')})

    payload = {'updated': datetime.datetime.now(datetime.timezone.utc)
                            .replace(microsecond=0).isoformat(),
               'days': DAYS, 'count': len(out), 'sources': sources,
               'links': links, 'items': out}

    body = json.dumps(payload, ensure_ascii=False, indent=1)
    prev_body = open(OUT, encoding='utf-8').read() if os.path.exists(OUT) else ''
    def strip_ts(s):
        return re.sub(r'"updated":\s*"[^"]*",', '', s)
    if strip_ts(body) == strip_ts(prev_body):
        log('— καμία αλλαγή')
        return 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, 'w', encoding='utf-8').write(body)
    log(f'✓ γράφτηκε {OUT} — {len(out)} εγγραφές')
    return 0

if __name__ == '__main__':
    sys.exit(main())
