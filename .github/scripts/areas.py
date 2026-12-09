#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Παράγει το areas.json — τη γεωγραφία που χρησιμοποιούν ΚΑΙ ο browser
(αυτόματη συμπλήρωση δήμου, φίλτρο περιοχής) ΚΑΙ ο συλλέκτης feed.py
(ποιες περιοχές αφορά κάθε πρόσκληση).

Οι περιφέρειες, οι περιφερειακές ενότητες και τα λεκτικά τους δεν
ξαναγράφονται εδώ: διαβάζονται από τους πίνακες του index.html, που
παραμένει η μόνη πηγή αλήθειας. Οι δήμοι διαβάζονται από το
.github/data/munis.json (Καλλικράτης, με την ΠΕ καθενός).

Τρέξιμο:  python3 .github/scripts/areas.py
"""
import json, os, re, sys

HERE  = os.path.dirname(os.path.abspath(__file__))
ROOT  = os.path.normpath(os.path.join(HERE, '..', '..'))
HTML  = os.path.join(ROOT, 'index.html')
DATA  = os.path.join(HERE, '..', 'data')
OUT   = os.path.join(ROOT, 'areas.json')


def js_block(src, start):
    """Το σώμα μιας δήλωσης `const X = {…};` ή `[…];` από το index.html."""
    i = src.index(start)
    j = src.index('\n};', i) if '{' in start else src.index('\n];', i)
    return src[i + len(start): j]


def parse_pairs(body):
    """'κλειδί':['α','β'] → dict. Αρκεί για τους πίνακές μας, που είναι
       απλά λεκτικά χωρίς εισαγωγικά μέσα τους."""
    out = {}
    for m in re.finditer(r"'([^']+)'\s*:\s*\[([^\]]*)\]", body):
        out[m.group(1)] = re.findall(r"'([^']*)'", m.group(2))
    return out


def main():
    src = open(HTML, encoding='utf-8').read()

    regions = [m.group(1) for m in
               re.finditer(r"\['([^']+)',\s*-?\d+\]", js_block(src, 'const REGIONS = ['))]
    units = parse_pairs(js_block(src, 'const REGION_UNITS = {'))
    stems = parse_pairs(js_block(src, 'const REGION_STEMS = {'))

    assert len(regions) == 13, f'{len(regions)} περιφέρειες'
    assert set(units) == set(regions), 'REGION_UNITS ≠ REGIONS'
    missing = [r for r in regions if r not in stems]
    assert not missing, f'χωρίς λεκτικά: {missing}'

    munis = json.load(open(os.path.join(DATA, 'munis.json'), encoding='utf-8'))
    alias = json.load(open(os.path.join(DATA, 'alias.json'), encoding='utf-8'))

    allpe = {u for v in units.values() for u in v}
    bad = sorted({p for _, p in munis} - allpe)
    assert not bad, f'ΠΕ που δεν υπάρχουν στο index.html: {bad}'
    names = {n for n, _ in munis}
    bada = {k: v for k, v in alias.items() if v not in names}
    assert not bada, f'ψευδώνυμα προς ανύπαρκτο δήμο: {bada}'

    by_pe = {}
    for n, p in sorted(munis):
        by_pe.setdefault(p, []).append(n)

    out = {
        'generated': True,
        'regions': regions,
        'stems':   {r: stems[r] for r in regions},
        'units':   {r: units[r] for r in regions},
        'munis':   by_pe,
        'alias':   dict(sorted(alias.items())),
    }
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
    print(f'areas.json: {len(regions)} περιφέρειες · {len(allpe)} ΠΕ · '
          f'{len(munis)} δήμοι · {len(alias)} ψευδώνυμα · {os.path.getsize(OUT)} bytes')


if __name__ == '__main__':
    sys.exit(main())
