#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ανεβάζει τα πλήρη κείμενα των προσκλήσεων στην ιδιωτική αποθήκη.

Τα `calls/*.json` είναι το ακριβό κομμάτι — 54 MB και μετράνε — και χωρίς
αυτά δεν γίνεται καμία ανάλυση. Σε δημόσιο repository τα κατεβάζει όποιος
ξέρει τη διεύθυνση, οπότε πάνε σε ιδιωτικό bucket του Supabase που ελέγχει
ποιος ζητά. Η λίστα (`feed.json`) μένει δημόσια.

Θέλει δύο μεταβλητές, και οι δύο **secrets** του repository:

    SUPABASE_URL          π.χ. https://xxxx.supabase.co
    SUPABASE_SERVICE_KEY  το service_role key — ΠΟΤΕ σε αρχείο, ποτέ στον browser

⚠️ Το service_role key παρακάμπτει κάθε κανόνα πρόσβασης. Ζει μόνο ως
secret του GitHub και μόνο εδώ. Αν διαρρεύσει, ανακαλείται από το Supabase
(Settings → API → Rotate) και ενημερώνεται το secret.

Χωρίς τις μεταβλητές το script δεν είναι σφάλμα: λέει ότι δεν έχει
ρυθμιστεί και βγαίνει καθαρά, ώστε το workflow να δουλεύει όπως σήμερα.

Χρήση:
    python3 .github/scripts/upload_calls.py            # ό,τι άλλαξε κατά το git
    python3 .github/scripts/upload_calls.py --all      # τα πάντα (πρώτη φορά)
    python3 .github/scripts/upload_calls.py calls/Χ.json ...
"""
import glob
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BUCKET = os.environ.get('SUPABASE_BUCKET', 'calls')
URL = (os.environ.get('SUPABASE_URL') or '').rstrip('/')
KEY = os.environ.get('SUPABASE_SERVICE_KEY') or ''
TIMEOUT = 120


def changed():
    """Τα αρχεία του calls/ που πρόσθεσε ή άλλαξε αυτό το τρέξιμο."""
    try:
        out = subprocess.run(['git', 'status', '--porcelain', '--', 'calls'],
                             cwd=ROOT, capture_output=True, text=True,
                             check=True).stdout
    except Exception as e:
        print(f'Δεν διαβάστηκε η κατάσταση του git ({e}) — ανεβαίνουν όλα.')
        return sorted(glob.glob(os.path.join(ROOT, 'calls', '*.json')))
    files = []
    for line in out.splitlines():
        st, _, name = line.partition(' ')
        name = line[3:].strip().strip('"')
        if st.strip() in ('D', 'RD') or not name.endswith('.json'):
            continue
        files.append(os.path.join(ROOT, name))
    return [f for f in files if os.path.isfile(f)]


def put(path):
    """Ανεβάζει ένα αρχείο. Επιστρέφει None ή το μήνυμα του σφάλματος."""
    key = os.path.basename(path)
    with open(path, 'rb') as f:
        body = f.read()
    url = f'{URL}/storage/v1/object/{BUCKET}/{urllib.parse.quote(key)}'
    req = urllib.request.Request(url, data=body, method='PUT')
    req.add_header('Authorization', 'Bearer ' + KEY)
    req.add_header('apikey', KEY)
    req.add_header('Content-Type', 'application/json')
    req.add_header('x-upsert', 'true')      # αντικαθιστά, δεν διπλώνει
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            if r.status not in (200, 201):
                return f'HTTP {r.status}'
    except urllib.error.HTTPError as e:
        # Το σώμα μπορεί να περιέχει τη διαδρομή, ποτέ το κλειδί.
        return f'HTTP {e.code}: {e.read()[:200].decode("utf-8", "replace")}'
    except Exception as e:
        return str(e)[:200]
    return None


def main():
    if not URL or not KEY:
        print('Η ιδιωτική αποθήκη δεν έχει ρυθμιστεί '
              '(λείπει SUPABASE_URL ή SUPABASE_SERVICE_KEY) — '
              'τα κείμενα μένουν στο repository.')
        return 0

    args = [a for a in sys.argv[1:] if a != '--all']
    if '--all' in sys.argv[1:]:
        files = sorted(glob.glob(os.path.join(ROOT, 'calls', '*.json')))
    elif args:
        files = [a if os.path.isabs(a) else os.path.join(ROOT, a) for a in args]
    else:
        files = changed()

    if not files:
        print('Κανένα νέο κείμενο για ανέβασμα.')
        return 0

    done, bad = 0, []
    mb = 0.0
    for f in files:
        err = put(f)
        if err:
            bad.append(f'{os.path.basename(f)}: {err}')
        else:
            done += 1
            mb += os.path.getsize(f) / 1048576.0

    print(f'Ανέβηκαν {done}/{len(files)} κείμενα ({mb:.1f} MB) '
          f'στο bucket «{BUCKET}».')
    for b in bad[:5]:
        print('  ⛔ ' + b)
    if bad:
        print(f'  ({len(bad)} απέτυχαν)')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
