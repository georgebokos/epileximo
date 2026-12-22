#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Καθημερινός έλεγχος υγείας του «Επιλέξιμο».

Τρέχει στους runners του GitHub, ΠΡΙΝ δει ο χρήστης οτιδήποτε, και ελέγχει
όσα μπορούν να σπάσουν χωρίς να το καταλάβει κανείς:

  • σύνταξη: ο κώδικας της σελίδας και τα scripts του συλλέκτη
  • δεδομένα: κάθε JSON που διαβάζει η σελίδα, με τη δομή που περιμένει
  • συνέπεια: οι αναρτήσεις του feed.json να συμφωνούν με τα calls/*.json
  • ταυτότητα λογικής: ο αναγνώστης προθεσμιών να βγάζει ό,τι γράφτηκε
  • θέματα: κάθε μοτίβο του themes.json να μεταγλωττίζεται και να πιάνει

Γράφει το health.json, που το διαβάζει η σελίδα και δείχνει πότε έγινε ο
τελευταίος έλεγχος. Αν κάτι αποτύχει, βγαίνει με κωδικό 1 ώστε να φανεί
κόκκινο στο GitHub — δεν σβήνει και δεν «διορθώνει» τίποτα μόνο του.
"""
import ast, base64, glob, json, os, re, subprocess, sys, tempfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCR  = os.path.join(ROOT, '.github', 'scripts')
sys.path.insert(0, SCR)

RES = []          # [(όνομα, ok, σημείωση)]

def chk(name, fn):
    """Τρέχει έναν έλεγχο. Η εξαίρεση είναι αποτυχία, όχι κατάρρευση."""
    try:
        note = fn() or ''
        RES.append((name, True, str(note)[:300]))
    except Exception as e:
        RES.append((name, False, f'{type(e).__name__}: {e}'[:300]))

def jload(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return json.load(f)

# ── 1. Σύνταξη ────────────────────────────────────────────────────────
SCRIPT_RE = re.compile(r'<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)</script>')

def inline_script():
    """Ο κώδικας της σελίδας ζει μέσα στο index.html — ένα λάθος εκεί
       αφήνει λευκή σελίδα, χωρίς κανένα άλλο σύμπτωμα."""
    html = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    blocks = SCRIPT_RE.findall(html)
    if not blocks:
        raise AssertionError('δεν βρέθηκε ενσωματωμένο <script> στο index.html')
    biggest = max(blocks, key=len)
    with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False,
                                     encoding='utf-8') as t:
        t.write(biggest); path = t.name
    try:
        r = subprocess.run(['node', '--check', path],
                           capture_output=True, text=True)
        if r.returncode:
            raise AssertionError((r.stderr or r.stdout).strip()[:260])
    finally:
        os.unlink(path)
    return f'{len(blocks)} μπλοκ, το μεγαλύτερο {len(biggest)} χαρακτήρες'

def py_syntax():
    files = sorted(glob.glob(os.path.join(SCR, '*.py')))
    if len(files) < 3:
        raise AssertionError(f'βρέθηκαν μόνο {len(files)} αρχεία .py')
    for f in files:
        ast.parse(open(f, encoding='utf-8').read(), filename=f)
    return ', '.join(os.path.basename(f) for f in files)

def workflows():
    import yaml
    fs = sorted(glob.glob(os.path.join(ROOT, '.github', 'workflows', '*.yml'))) + \
         sorted(glob.glob(os.path.join(ROOT, '.github', 'workflows', '*.yaml')))
    if not fs:
        raise AssertionError('κανένα workflow')
    for f in fs:
        d = yaml.safe_load(open(f, encoding='utf-8'))
        # Το «on:» το διαβάζει η PyYAML ως True — είναι το κλειδί YAML 1.1.
        if not (isinstance(d, dict) and ('on' in d or True in d)):
            raise AssertionError(os.path.basename(f) + ': λείπει το «on:»')
        if 'jobs' not in d:
            raise AssertionError(os.path.basename(f) + ': λείπουν τα «jobs:»')
    return ', '.join(os.path.basename(f) for f in fs)

# ── 2. Δεδομένα που διαβάζει η σελίδα ─────────────────────────────────
def data_files():
    """Ό,τι κατεβάζει ο browser με fetch. Ένα χαλασμένο JSON εδώ σημαίνει
       σελίδα που φορτώνει αλλά δεν κάνει τίποτα."""
    need = ['feed.json', 'areas.json', 'programs.json', 'themes.json']
    out = []
    for rel in need:
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            raise AssertionError(f'λείπει το {rel}')
        d = jload(rel)
        out.append(f'{rel} {os.path.getsize(p)//1024} KB')
    a = jload('areas.json')
    for k in ('regions', 'stems', 'units', 'munis', 'alias'):
        if k not in a:
            raise AssertionError(f'areas.json: λείπει το «{k}»')
    if len(a['regions']) != 13:
        raise AssertionError(f"areas.json: {len(a['regions'])} περιφέρειες, "
                             'αναμένονταν 13')
    return ' · '.join(out)

def themes_ok():
    """Κάθε μοτίβο πρέπει να μεταγλωττίζεται ΚΑΙ να είναι γραμμένο ώστε να
       δουλεύει και στη JavaScript: το \\b δεν πιάνει ελληνικά εκεί."""
    d = jload('themes.json')
    ths = d.get('themes') or []
    if len(ths) < 10:
        raise AssertionError(f'μόνο {len(ths)} θέματα')
    ids = [t['id'] for t in ths]
    if len(set(ids)) != len(ids):
        raise AssertionError('διπλό id θέματος')
    for t in ths:
        for f in ('id', 'label', 'rx'):
            if not t.get(f):
                raise AssertionError(f"θέμα {t.get('id')}: λείπει το «{f}»")
        try:
            re.compile(t['rx'])
        except re.error as e:
            raise AssertionError(f"θέμα {t['id']}: {e}")
        if r'\b' in t['rx']:
            raise AssertionError(f"θέμα {t['id']}: το \\b δεν πιάνει ελληνικά "
                                 'στη JavaScript')
        if not isinstance(t.get('q') or [], list):
            raise AssertionError(f"θέμα {t['id']}: το «q» δεν είναι λίστα")
        for r in (t.get('related') or []):
            if r not in ids:
                raise AssertionError(f"θέμα {t['id']}: «related» σε ανύπαρκτο "
                                     f'θέμα «{r}»')
    for b in (d.get('boiler') or []):
        re.compile(b)
    return f"{len(ths)} θέματα · {len(d.get('boiler') or [])} φράσεις boiler"

def call_files():
    fs = sorted(glob.glob(os.path.join(ROOT, 'calls', '*.json')))
    if not fs:
        raise AssertionError('κανένα αρχείο πρόσκλησης')
    bad = []
    for f in fs:
        try:
            d = json.load(open(f, encoding='utf-8'))
        except Exception as e:
            bad.append(f'{os.path.basename(f)}: {e}'); continue
        for k in ('ada', 'title', 'text', 'url'):
            if not d.get(k):
                bad.append(f"{os.path.basename(f)}: λείπει το «{k}»")
    if bad:
        raise AssertionError(f'{len(bad)} χαλασμένα: ' + ' | '.join(bad[:3]))
    return f'{len(fs)} αρχεία, όλα αναγνώσιμα'

def one_door():
    """Κάθε ανάγνωση δεδομένων περνά από το dataGet().

       Αν γραφτεί κάπου `fetch('κάτι.json')` απευθείας, η σελίδα δουλεύει
       μια χαρά σήμερα — και σπάει τη μέρα που τα δεδομένα θα μπουν πίσω
       από συνδρομή, γιατί εκείνο το ένα αίτημα θα φεύγει χωρίς
       διαπιστευτήριο. Το πιάνουμε τώρα, όχι τότε."""
    src = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    allowed = {
        "fetch('auth.json', {cache:'no-store'})",   # ρυθμίσεις, πριν την ταυτότητα
        "fetch(AUTH.url + '/auth/v1' + path, {",    # η ίδια η ταυτοποίηση
        "fetch(url, {cache: o.cache || 'default', headers: head})",  # η πόρτα
    }
    bad = []
    for m in re.finditer(r'fetch\([^)]*', src):
        call = m.group(0)
        if any(call.startswith(a[:len(call)]) or a.startswith(call) for a in allowed):
            continue
        line = src[:m.start()].count('\n') + 1
        bad.append(f'γραμμή {line}: {call[:60]}')
    if bad:
        raise AssertionError('fetch έξω από το dataGet() — '
                             + ' | '.join(bad[:3]))
    if 'function dataGet(' not in src:
        raise AssertionError('λείπει η dataGet()')
    if "base:   ''" not in src or 'authed: false' not in src:
        raise AssertionError('το DATA δεν είναι σε ελεύθερη κατάσταση')
    return 'όλες οι αναγνώσεις περνούν από την πόρτα· 3 εξαιρέσεις ρητές'


def legal_pages():
    """Οι νομικές σελίδες υπάρχουν και δεν έμειναν με κενά."""
    out = []
    for f, name in [('oroi.html', 'Όροι χρήσης'),
                    ('aporrito.html', 'Πολιτική απορρήτου')]:
        path = os.path.join(ROOT, f)
        if not os.path.exists(path):
            raise AssertionError(f'λείπει το {f}')
        html = open(path, encoding='utf-8').read()
        holes = re.findall(r'\[[^\]<>]{3,40}\]', html)
        k = len(set(holes))
        out.append(f'{name}: ' + (f'{k} πεδί{"ο" if k == 1 else "α"} προς συμπλήρωση'
                                  if k else 'συμπληρωμένη'))
    return ' · '.join(out)

def private_store():
    """Η πόρτα για τα πλήρη κείμενα είναι στη θέση της.

       Δεν ελέγχει αν έχει ενεργοποιηθεί — αυτό είναι απόφαση του χρήστη
       και γίνεται στο auth.json. Ελέγχει ότι ο μηχανισμός υπάρχει και
       ότι κανένα μυστικό δεν ξέφυγε σε αρχείο."""
    src = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    for need, what in [('function dataRoute(', 'η δρομολόγηση ανά διαδρομή'),
                       ('priv: {', 'η ρύθμιση της ιδιωτικής αποθήκης'),
                       ("c.callsBase", 'η ανάγνωση του callsBase')]:
        if need not in src:
            raise AssertionError('λείπει ' + what)

    up = os.path.join(ROOT, '.github', 'scripts', 'upload_calls.py')
    if not os.path.exists(up):
        raise AssertionError('λείπει ο upload_calls.py')
    ast.parse(open(up, encoding='utf-8').read())

    # Το service_role key ζει μόνο ως secret του GitHub. Δεν ψάχνουμε τη
    # λέξη — ψάχνουμε το ίδιο το κλειδί: ο anon key είναι κι αυτός JWT και
    # είναι θεμιτό να βρίσκεται εδώ· ξεχωρίζουν από τον ρόλο μέσα τους.
    def role_of(tok):
        """Ο ρόλος μέσα σε ένα JWT του Supabase, ή '' αν δεν είναι JWT."""
        parts = tok.split('.')
        if len(parts) != 3:
            return ''
        try:
            pad = parts[1] + '=' * (-len(parts[1]) % 4)
            body = json.loads(base64.urlsafe_b64decode(pad).decode('utf-8'))
        except Exception:
            return ''
        return str(body.get('role') or '')

    leaked = []
    for f in ['auth.json', 'index.html', 'oroi.html', 'aporrito.html']:
        path = os.path.join(ROOT, f)
        if not os.path.exists(path):
            continue
        txt = open(path, encoding='utf-8').read()
        if 'sb_secret_' in txt:
            leaked.append(f'{f}: κλειδί μορφής sb_secret_')
        for tok in re.findall(r'eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.'
                              r'[A-Za-z0-9_-]{10,}', txt):
            if role_of(tok) == 'service_role':
                leaked.append(f'{f}: service_role JWT')
    if leaked:
        raise AssertionError('ΜΥΣΤΙΚΟ ΣΕ ΑΡΧΕΙΟ! ' + ' | '.join(sorted(set(leaked))))

    cfg = json.load(open(os.path.join(ROOT, 'auth.json'), encoding='utf-8'))
    on = bool(str(cfg.get('callsBase') or '').strip())
    return ('τα κείμενα είναι στην ιδιωτική αποθήκη' if on else
            'έτοιμη αλλά ανενεργή — τα κείμενα διαβάζονται ακόμη από το repository')

# ── 3. Συνέπεια feed.json ↔ calls/ ───────────────────────────────────
def invariants():
    """Οι αμετάβλητες σχέσεις της ροής. Όποια σπάσει, η σελίδα δείχνει
       κάτι λάθος στον μελετητή — χωρίς σφάλμα στην κονσόλα."""
    fd = jload('feed.json')
    items = fd.get('items') or []
    if not items:
        raise AssertionError('άδειο feed')
    ada = lambda x: str(x.get('id', '')).split(':', 1)[-1]
    have = {os.path.basename(f)[:-5]
            for f in glob.glob(os.path.join(ROOT, 'calls', '*.json'))}
    ids = [i['id'] for i in items]
    today = datetime.now(timezone.utc).date().isoformat()
    probs = []
    if len(set(ids)) != len(ids):
        probs.append('διπλά id')
    miss = [i['id'] for i in items if i.get('hasText') and ada(i) not in have]
    if miss:
        probs.append(f'{len(miss)} δηλώνουν κείμενο χωρίς αρχείο')
    orph = have - {ada(i) for i in items}
    if orph:
        probs.append(f'{len(orph)} ορφανά αρχεία στο calls/')
    nofile = [i['id'] for i in items
              if not i.get('hasText') and ada(i) in have]
    if nofile:
        probs.append(f'{len(nofile)} έχουν αρχείο χωρίς hasText')
    # Η σημαία expired παγώνει στη συλλογή, οπότε όταν μια προθεσμία
    # περνά ανάμεσα σε δύο τρεξίματα του συλλέκτη, μένει στο «ενεργή».
    # Δεν είναι σφάλμα: η σελίδα κρίνει από το dateTo (callGone) και τις
    # κρύβει. Το σημειώνουμε, γιατί δείχνει πόσο πίσω είναι ο συλλέκτης.
    flagged = [i for i in items
               if not i.get('expired') and not i.get('superseded')]
    stale = [i['id'] for i in flagged
             if i.get('dateTo') and i['dateTo'] < today]
    live = [i for i in flagged
            if not (i.get('dateTo') and i['dateTo'] < today)]
    sup = [i['id'] for i in items
           if i.get('supersededBy') and i['supersededBy'] not in set(ids)]
    if sup:
        probs.append(f'{len(sup)} δείχνουν σε ανύπαρκτη νεότερη έκδοση')
    rev = [i['id'] for i in items
           if i.get('dateFrom') and i.get('dateTo')
           and i['dateFrom'] > i['dateTo']]
    if rev:
        probs.append(f'{len(rev)} με έναρξη μετά τη λήξη')
    if probs:
        raise AssertionError(' · '.join(probs))
    soon = [i for i in live if (i.get('dateFrom') or '') > today]
    note = (f'{len(items)} αναρτήσεις · {len(live)} ενεργές '
            f'({len(live)-len(soon)} τρέχουν, {len(soon)} αναμένονται) · '
            f'{len(have)} αρχεία προσκλήσεων')
    if stale:
        note += (f' · {len(stale)} έληξαν μετά την τελευταία συλλογή '
                 '(η σελίδα τις κρύβει)')
    return note

def parity():
    """Ο αναγνώστης προθεσμιών ξανατρέχει πάνω στα ίδια κείμενα. Αν βγάλει
       άλλη ημερομηνία από αυτή που είναι αποθηκευμένη, κάποια αλλαγή στη
       λογική πέρασε χωρίς να ξαναγραφτούν τα δεδομένα."""
    from deadline import deadline, start
    fs = sorted(glob.glob(os.path.join(ROOT, 'calls', '*.json')))
    diff = []
    for f in fs:
        d = json.load(open(f, encoding='utf-8'))
        to = deadline(d['text'], posted=d.get('date') or None)
        fr = start(d['text'], date_to=to or '', posted=d.get('date') or None)
        if (to or '') != (d.get('dateTo') or ''):
            diff.append(f"{d['ada']} λήξη {d.get('dateTo')!r}≠{to!r}")
        if (fr or '') != (d.get('dateFrom') or ''):
            diff.append(f"{d['ada']} έναρξη {d.get('dateFrom')!r}≠{fr!r}")
    if diff:
        raise AssertionError(f'{len(diff)} διαφορές: ' + ' | '.join(diff[:4]))
    return f'{len(fs)} προσκλήσεις, ίδιο αποτέλεσμα σε λήξη και έναρξη'

def themes_hit():
    """Τα θέματα δεν αρκεί να μεταγλωττίζονται — πρέπει να πιάνουν κάτι.
       Ένα θέμα που δεν πιάνει ΠΟΤΕ τίποτα είναι σπασμένο μοτίβο."""
    fd = jload('feed.json')
    items = fd.get('items') or []
    seen = {}
    for i in items:
        for t in (i.get('topics') or []) + (i.get('topicsT') or []):
            seen[t] = seen.get(t, 0) + 1
    tt = jload('themes.json').get('themes') or []
    ths = [t['id'] for t in tt]
    # Ό,τι μπορεί να πληκτρολογήσει ο χρήστης πρέπει να είναι αναγνωρίσιμο
    # και μέσα στο κείμενο μιας πρόσκλησης — αλλιώς η αναζήτηση δεν
    # επιστρέφει ποτέ τίποτα, όσο σωστά κι αν γραφτεί ο όρος.
    dead = []
    for t in tt:
        rx = re.compile(t['rx'])
        cands = [t['label'].lower()] + list(t.get('q') or [])
        if not any(rx.search(c) for c in cands):
            dead.append(t['id'])
    if dead:
        raise AssertionError('θέματα που δεν αναγνωρίζουν κανέναν από τους '
                             'δικούς τους όρους: ' + ', '.join(dead[:6]))
    none = [t for t in ths if t not in seen]
    return (f'{len(ths)} θέματα, {len(ths)-len(none)} με αναρτήσεις' +
            (f' · χωρίς: {", ".join(none)}' if none else ''))

# ── 4. Εκτέλεση ──────────────────────────────────────────────────────
def main():
    chk('Σύνταξη κώδικα σελίδας', inline_script)
    chk('Σύνταξη scripts Python', py_syntax)
    chk('Workflows GitHub', workflows)
    chk('Αρχεία δεδομένων', data_files)
    chk('Θεματικά μοτίβα', themes_ok)
    chk('Αρχεία προσκλήσεων', call_files)
    chk('Συνέπεια ροής', invariants)
    chk('Μία πόρτα για τα δεδομένα', one_door)
    chk('Νομικές σελίδες', legal_pages)
    chk('Ιδιωτική αποθήκη κειμένων', private_store)
    chk('Ταυτότητα αναγνώστη προθεσμιών', parity)
    chk('Κάλυψη θεμάτων', themes_hit)

    ui = os.environ.get('UI_RESULT', '')
    if ui:
        try:
            u = json.loads(ui)
            RES.append(('Έλεγχος στον browser', bool(u.get('ok')),
                        str(u.get('note', ''))[:300]))
        except Exception as e:
            RES.append(('Έλεγχος στον browser', False, f'άκυρο αποτέλεσμα: {e}'))

    ok = all(r[1] for r in RES)
    out = {'generated': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
           'ok': ok,
           'passed': sum(1 for r in RES if r[1]),
           'total': len(RES),
           'checks': [{'name': n, 'ok': o, 'note': m} for n, o, m in RES]}
    with open(os.path.join(ROOT, 'health.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write('\n')

    w = max(len(n) for n, _, _ in RES)
    for n, o, m in RES:
        print(f"{'✅' if o else '⛔'} {n.ljust(w)}  {m}")
    print(f"\n{out['passed']}/{out['total']} έλεγχοι πέρασαν")

    sm = os.environ.get('GITHUB_STEP_SUMMARY')
    if sm:
        with open(sm, 'a', encoding='utf-8') as f:
            f.write(f"### {'✅ Όλα καθαρά' if ok else '⛔ Βρέθηκε πρόβλημα'}"
                    f" — {out['passed']}/{out['total']}\n\n")
            f.write('| Έλεγχος | | Σημείωση |\n|---|---|---|\n')
            for n, o, m in RES:
                f.write(f"| {n} | {'✅' if o else '⛔'} | {m.replace('|','/')} |\n")
    return 0 if ok else 1

if __name__ == '__main__':
    sys.exit(main())
