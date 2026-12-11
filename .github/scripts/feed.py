#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ημερήσιος συλλέκτης νέων προσκλήσεων για το «Επιλέξιμο».

Τρέχει στο GitHub Actions (όχι στον browser του χρήστη) και γράφει το
feed.json, το οποίο η εφαρμογή διαβάζει από το ίδιο origin — έτσι
αποφεύγεται το CORS, χωρίς να χρειάζεται διακομιστής.

Κύρια πηγή: το opendata API της Διαύγειας. Κάθε πρόσκληση δημόσιου φορέα
αναρτάται εκεί με ΑΔΑ, οπότε είναι η μόνη πηγή που καλύπτει ταυτόχρονα
υπουργεία, περιφέρειες και τις ~50 ΟΤΔ των τοπικών προγραμμάτων LEADER.

Δευτερεύουσες πηγές: RSS των επίσημων ιστοσελίδων, όπου υπάρχει. Μια πηγή
που αποτυγχάνει ΔΕΝ ρίχνει το τρέξιμο — καταγράφεται στο feed.json ως
εκτός λειτουργίας, ώστε να φαίνεται στη διεπαφή.
"""
import json, os, re, sys, time, hashlib, datetime
import urllib.parse, urllib.request, urllib.error
from xml.etree import ElementTree

HERE = os.path.dirname(os.path.abspath(__file__))
OUT  = os.path.normpath(os.path.join(HERE, '..', '..', 'feed.json'))
PROGRAMS = os.path.normpath(os.path.join(HERE, '..', '..', 'programs.json'))
DOCS = os.path.normpath(os.path.join(HERE, '..', '..', 'calls'))
AREAS_F = os.path.normpath(os.path.join(HERE, '..', '..', 'areas.json'))
THEMES_F = os.path.normpath(os.path.join(HERE, '..', '..', 'themes.json'))
DOC_MAX   = int(os.environ.get('FEED_DOCS', '30'))    # πόσα έγγραφα κρατάμε φρέσκα
DOC_KEEP  = 120                                       # ημέρες πριν σβηστούν
TEXT_CAP  = 900_000                                   # χαρακτήρες ανά έγγραφο
# Έκδοση σχήματος των αρχείων calls/*.json. Όταν αλλάζει η λογική που
# παράγει πεδία (προθεσμία, έναρξη, θέματα), αυξάνεται — και η επόμενη
# εκτέλεση τα ξαναϋπολογίζει για όλα τα κατεβασμένα κείμενα, χωρίς να
# χρειαστεί να κατεβούν ξανά τα PDF.
DOC_V     = 2
UA   = 'epileximo-feed/1.0 (+https://epileximo.gr)'
DAYS = int(os.environ.get('FEED_DAYS', '21'))     # πόσο πίσω κοιτάμε κάθε ώρα
KEEP = 800                                        # πόσα κρατάμε συνολικά
# Η ωριαία σάρωση πιάνει μόνο τις νέες αναρτήσεις. Όμως ενεργή είναι και
# μια πρόσκληση που αναρτήθηκε πριν μήνες και λήγει του χρόνου — και αυτές
# πρέπει να φαίνονται. Γι' αυτό μία φορά την ημέρα γίνεται βαθιά σάρωση
# πολύ πιο πίσω, με στοχευμένα ερωτήματα ανά κατηγορία.
DEEP_DAYS  = int(os.environ.get('FEED_DEEP_DAYS',  '430'))
DEEP_PAGES = int(os.environ.get('FEED_DEEP_PAGES', '10'))
DEEP_HOUR  = int(os.environ.get('FEED_DEEP_HOUR',  '4'))   # ώρα UTC
DEEP_NOW   = os.environ.get('FEED_DEEP') == '1'

try:
    from deadline import deadline as _deadline, start as _start
except ImportError:                       # τρέξιμο από άλλο φάκελο
    sys.path.insert(0, HERE)
    from deadline import deadline as _deadline, start as _start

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

# Η βαθιά σάρωση τρέχει μία φορά την ημέρα και πηγαίνει ~14 μήνες πίσω.
# Στόχος της δεν είναι το καινούργιο αλλά το ΕΝΕΡΓΟ: μια πρόσκληση ΟΤΔ του
# Ιουλίου που λήγει τον Φεβρουάριο πρέπει να φαίνεται σήμερα. Ένα ερώτημα
# ανά κατηγορία, ώστε καμία να μη μένει ακάλυπτη.
DEEP_QUERIES = [
    ('τοπικού προγράμματος LEADER',           ['LEADER']),
    ('Παρέμβαση Π3-77-4.1',                   ['LEADER']),
    ('πράξεις δημοσίου χαρακτήρα',            ['LEADER']),
    ('ιδιωτικού χαρακτήρα τοπικού προγράμματος', ['LEADER']),
    ('Στρατηγικού Σχεδίου ΚΑΠ',               ['Αγροτικά']),
    ('πρόσκληση υποβολής αιτήσεων στήριξης',  ['Αγροτικά']),
    ('πρόσκληση υποβολής αιτήσεων χρηματοδότησης', ['ΕΣΠΑ']),
    ('πρόσκληση υποβολής προτάσεων',          []),
    ('δράση ενίσχυσης επιχειρήσεων',          ['Επιχειρηματικότητα']),
    ('πρόγραμμα επιχορήγησης απασχόλησης',    ['Επιχειρηματικότητα']),
    ('προκήρυξη καθεστώτος αναπτυξιακού νόμου', ['Επιχειρηματικότητα']),
]

# Μια ανάρτηση κρατιέται μόνο αν μοιάζει με ΠΡΟΣΚΛΗΣΗ προγράμματος…
POS = re.compile(
    r'(προσκλησ|προκηρυξ)', re.I)
POS2 = re.compile(
    r'(αιτησεων στηριξης|στηριξης|ενισχυσ|επιχορηγ|χρηματοδοτησ|leader|clld|'
    r'εσπα|υπομετρο|παρεμβασ|τοπικο προγραμμα|επενδυτικ|δικαιουχ|'
    r'ταμειο ανακαμψης|στρατηγικου σχεδιου|κα[ΠΠπ] 2023|αναπτυξιακου νομου)', re.I)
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

# ── Είναι όντως ΠΡΟΣΚΛΗΣΗ, ή απόφαση που απλώς την αναφέρει; ───────────
# Ο τίτλος μιας πρόσκλησης δεν ξεκινά ποτέ με ρήμα διοικητικής πράξης
# («Λήψη απόφασης…», «Έγκριση όρων προγραμματικής σύμβασης…», «Υποβολή
# αίτησης στήριξης…»). Οι αποφάσεις των δημοτικών επιτροπών, που είναι
# και ο κύριος θόρυβος της Διαύγειας, ξεκινούν όλες έτσι.
PRE_RX = re.compile(r'^(?:'
    r'(?:η\s+)?(?:υπ.?\s*)?(?:αριθ|αρ)\S{0,3}\s*\S{0,16}\s*(?:αδε|αδσ|αοε)?\s*'
      r'(?:με\s*)?θεμα\s*[:.]?|'
    r'\d+\s*/\s*\d{2,4}\s*_?\s*[α-ω]{0,4}\s*[:.]|'
    r'\d+\s*[-–/]\s*\d{2,4}\s+(?:α\s*\.?\s*δ\s*\.?\s*[εσ]\s*\.?|αδε|αδσ|αοε)?\s*|'
    r'\d{3,}\s*[-–]\s*|'
    r'\(\s*αποφαση\s*\d+[ηη]?\s*\)\s*|'
    r'[α-ω]\s*(?=[«"])|'
    r'αποφαση\s+(?:\S{1,8}\s+){0,3}με\s+θεμα\s*[:.]?|'
    r'θεμα\s*[:.]?)\s*', re.I)
NOISE_START = re.compile(r'^(?:'
    r'ληψη αποφασ|συζητηση|βεβαιωση|προθεσμια|υπηρεσ[ιι]|υποστηριξη τη[ςσ]|'
    r'αποφαση[ςσ]?\s+(?:\S{1,9}\s+){0,3}(?:εγκρισ|για|υποβολ|περι|σχετικ|ενταξ|δεσμευσ)|'
    r'[υy]ποβολη[ςσ]?\s+(?:η\s+μη\s+)?(?:της\s+|του\s+)?(?:αιτησ|προτασ|φακελ|σχετικ)|'
    r'περι\s+(?:εγκρισ|υποβολ)|εγκριση[ςσ]?\b|'
    r'υπηρεσια\s+συμβουλου|αλλαγη\s+υπευθυνου|'
    r'συσταση|ορισμο[ςσ]|γνωμοδοτηση|αναθεση|δεσμευση|κατανομη|'
    r'ενταξη|παραταση|δημοσιοποιηση|ανακληση|αποδοχη|ματαιωση|'
    r'τροποποιηση[ςσ]?\s+(?:συμβασ|της\s+\d|'
      r'της\s+υπ.{0,3}\s*αριθ\S*\s*\d+\s*/\s*\d+\s*αποφασ)|'
    r'προσκληση\s+εκδηλωση[ςσ]?\s+ενδιαφεροντο'
    r')', re.I)
# Εξαίρεση: «Έγκριση 1ης πρόσκλησης…» μιας ΟΤΔ ΕΙΝΑΙ η έκδοση της πρόσκλησης.
EGKR_OK = re.compile(r'^εγκριση[ςσ]?\s+(?:της\s+)?(?:\S{1,10}\s+){0,2}προσκλησ', re.I)
# Σημάδια ότι ο φορέας ΥΠΟΒΑΛΛΕΙ σε πρόσκληση, δεν την εκδίδει. Εμφανίζονται
# οπουδήποτε στον τίτλο, γι' αυτό δεν αρκεί ο έλεγχος της αρχής.
APPLICANT = re.compile(
    r'(αποφαση\s+δ\s*\.?\s*ε\b|\bα\s*\.\s*δ\s*\.\s*[εσ]\s*\.?|\bαδε\b|'
    r'δημοτικη[ςσ]?\s+επιτροπη|οικονομικη[ςσ]?\s+επιτροπη|'
    r'δημοτικο[υυ]\s+συμβουλ|δημοτικου συμβουλιου|'
    r'εγκριση[ςσ]?\s+συμμετοχη|υπηρεσια\s+συμβουλου|αλλαγη\s+υπευθυνου)', re.I)
# Ο τίτλος ΞΕΚΙΝΑ με την ίδια την πρόσκληση — τότε είναι σίγουρα πρόσκληση.
CALL_START = re.compile(
    r'^(?:\d+\s*[ηη][ςσ]?\s+)?'
    r'(?:(?:τροπ(?:οποιηση[ςσ]?|\.)|παραταση[ςσ]?|ορθη\s+επαναληψη)'
      r'\s+(?:\S+\s+){0,4})?'
    r'(?:προσκλησ|προκηρυξ|επαναπροκηρυξ)', re.I)
# Δείκτες ότι πρόκειται για πρόγραμμα, όχι για διαγωνισμό ή θέση εργασίας.
PROG_RX = re.compile(
    r'(σσ\s*καπ|σσκαπ|π3-?77|leader|clld|υπομετρο|παρεμβασ|εσπα|'
    r'τοπικο[υυ]? προγραμμα|αιτησεων στηριξη|ιδιωτικου χαρακτηρα|'
    r'δημοσιου χαρακτηρα)', re.I)

def is_call(title):
    whole = re.sub(r'\s+', ' ', strip_acc(title).lower())
    if APPLICANT.search(whole):
        return False
    f = whole.strip(' :.«»"\'·-–—')
    for _ in range(3):                      # τα προθέματα έρχονται και διπλά
        g = PRE_RX.sub('', f).strip(' :.«»"\'·-–—')
        if g == f:
            break
        f = g
    f = re.sub(r'\s+', ' ', f)
    if not POS.search(f):
        return False
    if APPLICANT.search(f):
        return False
    if CALL_START.match(f) and PROG_RX.search(f):
        return True                          # π.χ. «2η ΤΡΟΠ. ΠΡΟΣΚΛΗΣΗΣ … ΣΣΚΑΠ»
    return not (NOISE_START.match(f) and not EGKR_OK.match(f))

# ── Σε ποιον απευθύνεται η πρόσκληση ───────────────────────────────────
# «biz»: επενδύσεις, επιχειρήσεις, ιδιώτες, άνεργοι — αυτά που αναλαμβάνει
# ο μελετητής. «pub»: έργα δήμων και φορέων (ΤΠΑ/ΠΠΑ, ύδρευση, πλατείες).
AUD_PUB = re.compile(
    r'(\bτπα\b|\bππα\b|τεχνικ[οο] προγραμμα|πραξεις δημοσιου χαρακτηρα|'
    r'δημοσιου χαρακτηρα|υδρευσ|αποχετευσ|οδικη ασφαλεια|οδοποι|'
    r'δημοτικου φωτισμου|σχολικ|αθλητισμ|πλατει|αναπλασ|πεζοδρομ|'
    r'μνημει|αρχαιολογ|αποκατασταση ζημιων|φυσικων καταστροφων|'
    r'πυροπροστασ|δημοσιου χωρου|εργα υποδομων|αστεγ|'
    r'διοικητικη υποστηριξη|υποστηριξη φορεων)', re.I)
AUD_BIZ = re.compile(
    r'(επιχειρησ|επιχειρηματικ|επενδυτικ|επενδυσ|ιδιωτικου χαρακτηρα|\bμμε\b|'
    r'ανεργ|θεσε(?:ις|ων) εργασιας|απασχοληση|καταρτιση|εργαζομεν|'
    r'αυτοαπασχολ|νεοφυ|startup|spin-?off|καινοτομ|μεταποιησ|'
    r'τουρισμ|καταλυμα|αγροτ|γεωργ|κτηνοτροφ|αλιε|υδατοκαλλιεργ|'
    r'φυσικα προσωπα|εγκατασταση γεωργων|ψηφιακ|'
    r'κοινωνικη[ςσ]? οικονομια|κ\.?αλ\.?ο\b|ευπαθ)', re.I)
AUD_STRONG = re.compile(r'(ιδιωτικου χαρακτηρα|επιχειρησ|επιχειρηματικ|ανεργ|επενδυτικ|'
                        r'εργαζομεν|αυτοαπασχολ|νεοφυ|startup|καταρτιση)', re.I)

def audience(title):
    f = strip_acc(title).lower()
    b, p = bool(AUD_BIZ.search(f)), bool(AUD_PUB.search(f))
    if b and p:
        return 'biz' if AUD_STRONG.search(f) else 'pub'
    return 'biz' if b else 'pub'

TAGRULES = [
    ('Προδημοσίευση',      r'προδημοσ|επικε[ίι]μεν|προγραμματισμ[όο]ς προσκλ|σχ[έε]διο πρ[όο]σκλησ'),
    ('Τροποποίηση',        r'τροποπο[ίι]ηση|ορθ[ήη] επαν[άα]ληψη|παρ[άα]ταση'),
    ('Δημόσιοι φορείς',    r'\bΤΠΑ\b|\bΠΠΑ\b|τεχνικ[όο] πρ[όο]γραμμα|'
                           r'πρ[άα]ξεις δημοσ[ίι]ου χαρακτ[ήη]ρα|δ[ήη]μου [Α-Ω]'),
    ('Επιχειρήσεις',       r'επιχειρ[ήη]σ|επιχειρηματικ|\bΜΜΕ\b|ιδιωτ|επενδυτικ[όο] σχ[έε]διο'),
    ('LEADER',             r'leader|clld|τοπικ[όο] πρ[όο]γραμμα|οτδ'),
    ('Αγροτικά',           r'αγροτικ|κα[πΠ] 2023|υπομ[έε]τρο|μεταπο[ίι]ηση γεωργικ|αλιε[ίι]α'),
    ('Τουρισμός',          r'τουρισ|καταλ[ύυ]μα|ξενοδοχ'),
    ('Ψηφιακά',            r'ψηφιακ|digital|πληροφορικ'),
    ('Ενέργεια',           r'ενεργειακ|εξοικον[όο]μηση|\bΑΠΕ\b|φωτοβολτα'),
    ('Μεταποίηση',         r'μεταπο[ίι]ηση|βιομηχαν|παραγωγικ'),
    ('Απασχόληση',         r'απασχ[όο]ληση|κατ[άα]ρτιση|ανεργ'),
    ('Νεοφυής',            r'νεοφυ|startup|καινοτομ'),
]

# Μια «3η τροποποίηση πρόσκλησης Χ» δεν είναι άλλη πρόσκληση — είναι η Χ με
# νέα προθεσμία. Το κλειδί αγνοεί το πρόθεμα της τροποποίησης, ώστε οι
# εκδόσεις να μπαίνουν στην ίδια ομάδα και να φαίνεται μόνο η τελευταία.
VER_RX = re.compile(
    r'^(?:\d+\s*[ηη][ςσ]?\s+|πρωτη\s*\(?\d*\)?\s+|δευτερη\s+|τριτη\s+)?'
    r'(?:τροπ(?:οποιηση[ςσ]?|\.)|ορθη\s+επαναληψη|παραταση)\s*'
    r'(?:τη[ςσ]\s+|του\s+)?', re.I)

def call_key(title, org):
    # Πρώτα lower() και μετά strip_acc(): αλλιώς το τελικό «ς» γίνεται «σ»
    # πριν πεζοποιηθεί, και η ίδια πρόσκληση παίρνει δύο διαφορετικά κλειδιά.
    f = strip_acc(title.lower()).strip(' :.«»"\'·-–—')
    for _ in range(3):
        g = PRE_RX.sub('', f).strip(' :.«»"\'·-–—')
        if g == f:
            break
        f = g
    for _ in range(3):                       # «1η ΤΡΟΠ. 2ης ΠΡΟΣΚΛΗΣΗΣ …»
        g = VER_RX.sub('', f).strip()
        if g == f:
            break
        f = g
    f = re.sub(r'[^a-zα-ω0-9]+', ' ', f).strip()
    f = re.sub(r'\s+', ' ', f)
    # «1ησ προσκλησησ» (γενική, από την τροποποίηση) ≡ «1η προσκληση»
    # (ονομαστική, από τη βασική). Ο τακτικός αριθμός ΜΕΝΕΙ: η 2η
    # πρόσκληση μιας ΟΤΔ είναι άλλη πρόσκληση, όχι έκδοση της 1ης.
    f = re.sub(r'(\d+)\s*η[ςσ]\b', r'\1η', f)
    f = re.sub(r'\b(προσκλησ|προκηρυξ)[εηι]?[ωω]?[ςσν]?\b', r'\1', f)
    # Ο τίτλος ΔΕΝ κόβεται: στα 90 πρώτα σημεία οι προσκλήσεις των ΟΤΔ
    # είναι κυριολεκτικά ίδιες («1η Πρόσκληση για την Υποβολή Πρότασης
    # στο ΣΣ ΚΑΠ Παρέμβαση Π3-77-4.1 …»), και 19 ομάδες ένωναν εντελώς
    # διαφορετικές προσκλήσεις — 41 εμφανίζονταν ως «παλιά έκδοση» άλλης,
    # 32 από αυτές χωρίς να έχουν λήξει.
    return (strip_acc(org.lower())[:60] + '|' + f) if f else ''

def log(*a): print(*a, file=sys.stderr, flush=True)


def cut(t, n=300):
    """Κόβει σε όριο λέξης και βάζει «…».

    Το σκέτο t[:300] σταματούσε στη μέση της λέξης και ο τίτλος φαινόταν
    να συνεχίζει έξω από την κάρτα."""
    t = re.sub(r'\s+', ' ', (t or '')).strip()
    if len(t) <= n:
        return t
    # n-1, ώστε με το «…» το αποτέλεσμα να μένει κάτω από το n: αλλιώς
    # βγαίνει ακριβώς 300 και ο παλιός έλεγχος το ξανακόβει.
    h = t[:max(1, n - 1)]
    i = h.rfind(' ')
    if i > n * 0.55:
        h = h[:i]
    return h.rstrip(' ·,;:.-–—«»"\'([') + '…'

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

def diavgeia(subject, extra_tags, since, orgmap, pages=None):
    rows = []
    for page in range(pages or PAGES):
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
        if not is_call(subj):
            continue
        ada = x.get('ada') or ''
        ts  = x.get('issueDate') or x.get('publishTimestamp')
        day = (datetime.datetime.fromtimestamp(ts / 1000, datetime.timezone.utc)
                       .strftime('%Y-%m-%d')
               if ts else '')
        org = orgmap.get(str(x.get('organizationId')), '')
        items.append({
            'id':      'dv:' + ada,
            'title':   cut(subj),
            'org':     org[:140],
            'date':    day,
            'source':  'Διαύγεια',
            'url':     'https://diavgeia.gov.gr/decision/view/' + urllib.parse.quote(ada),
            'doc':     x.get('documentUrl') or '',
            'tags':    sorted(set(tags_for(subj) + extra_tags)),
            'aud':     audience(subj),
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
                'title':  cut(title), 'org': name, 'date': day,
                'source': name, 'url': link, 'doc': '',
                'tags':   tags_for(title), 'aud': audience(title),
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

# ── Σε ποιες περιοχές απευθύνεται μια πρόσκληση ─────────────────────────
# Το areas.json παράγεται από τους πίνακες του index.html (areas.py), οπότε
# η γεωγραφία γράφεται μία φορά και τη διαβάζουν και ο browser και εδώ.
_AREAS = None


def areas_data():
    global _AREAS
    if _AREAS is None:
        try:
            _AREAS = json.load(open(AREAS_F, encoding='utf-8'))
        except Exception as e:
            log(f'! areas.json: {str(e)[:60]} — χωρίς εντοπισμό περιοχών')
            _AREAS = {}
    return _AREAS


# ── Θέματα ─────────────────────────────────────────────────────────────
# Το themes.json το διαβάζει ΚΑΙ ο browser. Εδώ τα θέματα αναγνωρίζονται
# πάνω στο ΠΛΗΡΕΣ κείμενο της πρόσκλησης, που ο browser δεν έχει όταν ο
# χρήστης απλώς ψάχνει: έτσι η αναζήτηση «νεανική επιχειρηματικότητα»
# βρίσκει και προσκλήσεις που δεν το λένε στον τίτλο τους.
_THEMES = None
_BOILER = None


def themes_data():
    global _THEMES, _BOILER
    if _THEMES is None:
        try:
            d = json.load(open(THEMES_F, encoding='utf-8'))
            _THEMES = []
            for t in d.get('themes', []):
                if not t.get('id') or not t.get('rx'):
                    continue
                _THEMES.append((t['id'], re.compile(t['rx']),
                                max(1, int(t.get('min') or 1))))
            _BOILER = [re.compile(b) for b in d.get('boiler', [])]
        except Exception as e:
            log(f'! themes.json: {str(e)[:60]} — χωρίς θέματα')
            _THEMES, _BOILER = [], []
    return _THEMES


# Πού σταματούν οι νομικές αναφορές και αρχίζει η ουσία: κάθε απόφαση
# Διαύγειας έχει δεκάδες «έχοντας υπόψη τον ν. …», που αναφέρουν κάθε
# τομέα της οικονομίας. Η ουσία αρχίζει στο «αποφασίζουμε»/«καλεί».
_DECIDE = re.compile(r'αποφασιζ|καλει τ|απευθυνει προσκλησ|προσκαλει')
# Γραμμή που είναι νομική αναφορά, ή σειρά πίνακα ΚΑΔ: και οι δύο
# απαριθμούν ολόκληρη την οικονομία και δεν λένε τι είναι η πρόσκληση.
_CITE = re.compile(r'κανονισμο|οδηγια|(?:^|[^α-ω])ν\.? ?\d{3,4}/|φεκ|υπ. αριθ|'
                   r'αριθμ?\.? ?πρωτ|εγκυκλιο|ταμειο[υσ]? (?:συνοχη|δικαιη|θαλασσ|'
                   r'περιφερειακη)|ευρωπαικο[υσ]? ταμει|διαρθρωτικ')
_KADLINE = re.compile(r'^\d{2}[.\d]*\s')
# Πόσους χαρακτήρες της ουσίας διαβάζουμε και πόσα θέματα κρατάμε. Με
# ολόκληρο το κείμενο τα παραρτήματα ΚΑΔ έδιναν 14 θέματα ανά πρόσκληση
# — δηλαδή κανένα. Με αυτά τα όρια βγαίνουν 2–3, και στα δείγματα είναι
# τα σωστά.
TOPIC_WIN = 15000
TOPIC_TOP = 4


def topic_text(title, org, text):
    """Το κομμάτι του εγγράφου που λέει ΤΙ είναι η πρόσκληση."""
    themes_data()
    body = text or ''
    n = strip_acc(body).lower()
    m = _DECIDE.search(n)
    if m:
        body = body[m.start():]
    body = body[:TOPIC_WIN]
    keep = []
    for ln in body.split('\n'):
        t = ln.strip()
        if not t:
            continue
        f = strip_acc(t).lower()
        if _CITE.search(f) or _KADLINE.match(t):
            continue
        keep.append(t)
    out = strip_acc((title or '') + ' ' + (org or '')).lower() + '\n' + \
        strip_acc('\n'.join(keep)).lower()
    for rx in (_BOILER or []):
        out = rx.sub(' ', out)
    return out


def topics_body(title, org, text):
    """Τα θέματα που πραγματεύεται η πρόσκληση, κατά σειρά βαρύτητας.

    Κρατιούνται τα TOPIC_TOP επικρατέστερα: τα όρια ανά θέμα δεν αρκούν
    μόνα τους, γιατί μια τυποποιημένη ρήτρα εμφανίζεται δύο φορές σε κάθε
    πρόσκληση και θα έβαζε το θέμα σε όλες."""
    t = topic_text(title, org, text)
    if not t.strip():
        return []
    sc = []
    for tid, rx, need in themes_data():
        h = len(rx.findall(t))
        if h >= need:
            sc.append((h, tid))
    sc.sort(key=lambda x: (-x[0], x[1]))
    return [tid for _, tid in sc[:TOPIC_TOP]]


def topics_for(text, min_hits=None):
    """Τα θέματα που πραγματικά πραγματεύεται το κείμενο.

    Ζητούνται πολλές εμφανίσεις (`min` ανά θέμα), γιατί μια πρόσκληση για
    δημοτικό δρόμο αναφέρει μία φορά τη λέξη «επιχειρήσεις» στα «έχοντας
    υπόψη» — και δεν είναι πρόσκληση για επιχειρήσεις. Με `min_hits=1`
    χρησιμοποιείται για τίτλο μόνο, όπου μία αναφορά αρκεί."""
    t = strip_acc(text or '').lower()
    if not t:
        return []
    out = []
    for tid, rx, need in themes_data():
        n = min_hits if min_hits else need
        hits = 0
        for _ in rx.finditer(t):
            hits += 1
            if hits >= n:
                out.append(tid)
                break
    return out


NATIONAL = re.compile(
    r'ΟΛΗ ΤΗΝ ΕΛΛΑΔΑ|ΟΛΗ ΤΗ ΧΩΡΑ|ΣΥΝΟΛΟ ΤΗΣ ΧΩΡΑΣ|ΟΛΟΚΛΗΡΗ ΤΗ ΧΩΡΑ|'
    r'ΕΛΛΗΝΙΚΗ ΕΠΙΚΡΑΤΕΙΑ|ΟΛΗ ΤΗΝ ΕΠΙΚΡΑΤΕΙΑ|ΠΑΝΕΛΛΑΔΙΚ|ΟΛΕΣ ΤΙΣ ΠΕΡΙΦΕΡΕΙΕΣ')


# Όριο λέξης. Το \\b της Python πιάνει και τα ελληνικά, αλλά εδώ θέλουμε
# να μη «κολλάει» σε τελείες και παύλες ονομάτων, γι' αυτό γράφεται ρητά.
_BL = r'(?<![Α-ΩA-Z0-9])'
_BR = r'(?![Α-ΩA-Z0-9])'
_CACHE = {}


def _rx(name, right=True):
    """Κανονική έκφραση για ένα όνομα περιοχής, με ανοχή στα κενά και στις
       παύλες: «Άργους - Μυκηνών» βρίσκεται και ως «Άργους-Μυκηνών».

       right=False για τα λεκτικά των περιφερειών: είναι επίτηδες κομμένα
       («ΔΥΤΙΚΗΣ ΕΛΛΑΔΑ»), ώστε να πιάνουν και ονομαστική και γενική."""
    key = (name, right)
    r = _CACHE.get(key)
    if r is None:
        parts = [re.escape(p) for p in re.split(r'\s*-\s*', strip_acc(name).upper())]
        body = r'\s*-\s*'.join(re.sub(r'\\?\s+', r'\\s+', p) for p in parts)
        r = _CACHE[key] = re.compile(_BL + body + (_BR if right else ''))
    return r


def detect_areas(text):
    """Περιφέρειες, περιφερειακές ενότητες και δήμοι που αναφέρει το κείμενο.

    Είναι ΕΝΔΕΙΞΗ για το φίλτρο της ροής, όχι νομικό συμπέρασμα: η τελική
    κρίση για το πού «πιάνει» η δράση βγαίνει από την ανάλυση της πρόσκλησης.
    """
    A = areas_data()
    if not A:
        return {}
    N = strip_acc(text).upper()
    regs, units, munis = [], [], []
    for r in A.get('regions', []):
        if any(_rx(k, False).search(N) for k in A.get('stems', {}).get(r, [])):
            regs.append(r)
    for pe, names in A.get('munis', {}).items():
        if _rx(pe).search(N):
            units.append(pe)
        for m in names:
            if len(m) < 5:
                continue
            mm = _rx(m).search(N)
            if not mm:
                continue
            # Τα κοντά ονόματα («Πύλης», «Δέλτα») μετρούν μόνο όταν γράφεται
            # δίπλα τους η λέξη ΔΗΜΟΣ — αλλιώς είναι απλή λέξη του κειμένου.
            if len(m) >= 9 or 'ΔΗΜΟ' in N[max(0, mm.start() - 70): mm.start()]:
                munis.append(m)
    nat = bool(NATIONAL.search(N)) or len(regs) >= 11
    out = {}
    if nat:
        out['national'] = True
    if regs:
        out['regs'] = sorted(regs)
    if units:
        out['units'] = sorted(set(units))[:30]
    if munis:
        out['munis'] = sorted(set(munis))[:60]
    return out


RE_URL = re.compile(r'https?://[^\s<>"\')\]}]+', re.I)


def detect_links(text):
    """Οι διευθύνσεις που αναφέρει η πρόσκληση — εκεί κρέμονται συνήθως τα
       παραρτήματα και τα έντυπα που δεν χωρούν στο PDF της Διαύγειας."""
    out, seen = [], set()
    for u in RE_URL.findall(text or ''):
        u = u.rstrip('.,;:)]}\'"»·')
        if len(u) < 14 or len(u) > 220:
            continue
        # Το PDF σπάει τις διευθύνσεις στο τέλος της γραμμής και μένουν
        # κολοβές: «https://.opske.gr/», «https://leader», «https://www.kaek-».
        host = urllib.parse.urlsplit(u).netloc.lower()
        if (not host or host.startswith('.') or host.endswith('.')
                or host.endswith('-') or '.' not in host
                or re.search(r'\.\.|-$|^-', host)
                or not re.match(r'^[a-z0-9.\-]+$', host)
                or not re.search(r'\.[a-z]{2,}$', host)):
            continue
        k = u.lower().rstrip('/')
        if k in seen:
            continue
        seen.add(k)
        out.append(u)
        if len(out) >= 40:
            break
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
    today_iso  = datetime.date.today().isoformat()
    cutoff_docs = (datetime.date.today()
                   - datetime.timedelta(days=DOC_KEEP)).isoformat()
    # Το hasText ερχόταν από τη συγχώνευση με το παλιό feed.json και ΔΕΝ
    # σβηνόταν ποτέ. Όταν το καθάρισμα διέγραφε ένα κείμενο, η εγγραφή
    # συνέχιζε να δηλώνει ότι το έχει: 22 προσκλήσεις υπόσχονταν «άμεση
    # ανάλυση» και το αρχείο δεν υπήρχε. Ξαναϋπολογίζεται στο τέλος.
    for it in items:
        it.pop('hasText', None)
        it.pop('nLinks', None)
    # Περνάμε ΟΛΗ τη λίστα, όχι μόνο την κορυφή: αλλιώς μια ενεργή πρόσκληση
    # του καλοκαιριού δεν θα έπαιρνε ποτέ κείμενο, άρα ούτε προθεσμία. Το όριο
    # αφορά μόνο πόσα ΝΕΑ κατεβαίνουν σε κάθε τρέξιμο — τα υπόλοιπα έρχονται
    # στα επόμενα.
    for it in items:
        ada = it['id'][3:] if it['id'].startswith('dv:') else None
        if not ada or not it.get('doc'):
            continue
        out = os.path.join(DOCS, ada + '.json')
        if os.path.exists(out):
            it['hasText'] = True
            continue
        if got >= DOC_MAX:
            continue
        # Μην κατεβάζεις PDF που το καθάρισμα θα σβήσει αμέσως μετά: παλιά
        # ανάρτηση με προθεσμία που έχει περάσει. Χωρίς αυτόν τον έλεγχο
        # κάθε ωριαίο τρέξιμο κατέβαζε 30 έγγραφα και τα πετούσε.
        if ((it.get('date') or '9999') < cutoff_docs
                and (it.get('groupTo') or it.get('dateTo') or '') < today_iso):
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
            rec = {'v': DOC_V,
                   'ada': ada, 'title': it['title'], 'org': it.get('org', ''),
                   'date': it.get('date', ''), 'url': it['url'], 'doc': it.get('doc', ''),
                   'pages': len(rd.pages), 'text': txt[:TEXT_CAP],
                   'links': detect_links(txt)}
            rec['dateTo'] = _deadline(rec['text'], posted=rec['date'] or None)
            rec['dateFrom'] = _start(rec['text'], date_to=rec['dateTo'],
                                     posted=rec['date'] or None)
            rec['areas'] = detect_areas(it['title'] + ' ' + it.get('org', '') + ' ' + txt)
            rec['topics'] = topics_body(it['title'], it.get('org', ''), txt)
            rec['topicsT'] = topics_for(it['title'] + ' ' + it.get('org', ''), 1)
            json.dump(rec, open(out, 'w', encoding='utf-8'), ensure_ascii=False)
            it['hasText'] = True
            it['areas'] = rec['areas']
            it['nLinks'] = len(rec['links'])
            it['topics'] = rec['topics']
            if rec['topicsT']:
                it['topicsT'] = rec['topicsT']
            if rec['dateTo']:
                it['dateTo'] = rec['dateTo']
            if rec['dateFrom']:
                it['dateFrom'] = rec['dateFrom']
            got += 1
        except Exception as e:
            log(f'  ! {ada}: {str(e)[:70]}')
        time.sleep(0.5)

    # Καθάρισμα: ό,τι είναι παλαιότερο από DOC_KEEP ημέρες φεύγει, όπως και
    # τα κείμενα αναρτήσεων που δεν είναι πια στη λίστα (π.χ. επειδή τα
    # φίλτρα έκριναν ότι δεν ήταν προσκλήσεις).
    cutoff = (datetime.date.today() - datetime.timedelta(days=DOC_KEEP)).isoformat()
    live = {i['id'][3:] for i in items if i['id'].startswith('dv:')}
    for f in os.listdir(DOCS):
        if not f.endswith('.json'):
            continue
        try:
            if f[:-5] not in live:
                os.remove(os.path.join(DOCS, f))
                continue
            d = json.load(open(os.path.join(DOCS, f), encoding='utf-8'))
            # Παλιά ανάρτηση με προθεσμία που δεν έχει περάσει είναι ενεργή
            # πρόσκληση — το κείμενό της μένει όσο χρειάζεται.
            open_until = d.get('dateTo') or ''
            if open_until >= datetime.date.today().isoformat():
                continue
            if (d.get('date') or '9999') < cutoff:
                os.remove(os.path.join(DOCS, f))
        except Exception:
            pass
    have = {}
    for f in os.listdir(DOCS):
        if not f.endswith('.json'):
            continue
        try:
            d = json.load(open(os.path.join(DOCS, f), encoding='utf-8'))
        except Exception:
            continue
        # Παλιά αρχεία δεν έχουν περιοχές — τις υπολογίζουμε τώρα και τις
        # γράφουμε πίσω, ώστε το φίλτρο περιοχής να δουλεύει για όλα.
        # not d.get(...) και όχι «not in»: το κλειδί υπάρχει με κενή τιμή
        # σε 66 έγγραφα, οπότε η συνθήκη ήταν απρόσιτη και η προθεσμία
        # δεν υπολογιζόταν ποτέ ξανά.
        if (d.get('v') != DOC_V or not d.get('areas') or not d.get('links')
                or not d.get('dateTo')):
            d.setdefault('links', detect_links(d.get('text', '')))
            d['areas'] = detect_areas((d.get('title', '') + ' ' + d.get('org', '') +
                                       ' ' + d.get('text', '')))
            d['dateTo'] = _deadline(d.get('text', ''), posted=d.get('date') or None)
            d['dateFrom'] = _start(d.get('text', ''), date_to=d['dateTo'],
                                   posted=d.get('date') or None)
            d['topics'] = topics_body(d.get('title', ''), d.get('org', ''),
                                      d.get('text', ''))
            d['topicsT'] = topics_for(d.get('title', '') + ' ' +
                                      d.get('org', ''), 1)
            d['v'] = DOC_V
            try:
                json.dump(d, open(os.path.join(DOCS, f), 'w', encoding='utf-8'),
                          ensure_ascii=False)
            except Exception:
                pass
        have[f[:-5]] = d
    for it in items:
        ada = it['id'][3:] if it['id'].startswith('dv:') else ''
        d = have.get(ada)
        if d is None:
            # Χωρίς κατεβασμένο PDF κρίνουμε από τίτλο και φορέα — λιγότερο
            # ακριβές, αλλά καλύτερο από το τίποτα.
            a = detect_areas(it['title'] + ' ' + it.get('org', ''))
            if a:
                it['areas'] = a
            # Χωρίς κείμενο, τα θέματα βγαίνουν από τον τίτλο: μία αναφορά
            # αρκεί, γιατί ο τίτλος δεν έχει «έχοντας υπόψη».
            tp = topics_for(it['title'] + ' ' + it.get('org', ''), min_hits=1)
            if tp:
                it['topics'] = tp
                it['topicsT'] = tp
            continue
        it['hasText'] = True
        it['areas'] = d.get('areas') or {}
        it['nLinks'] = len(d.get('links') or [])
        for k in ('topics', 'topicsT', 'dateFrom'):
            if d.get(k):
                it[k] = d[k]
            else:
                it.pop(k, None)
        if d.get('dateTo'):
            it['dateTo'] = d['dateTo']
    # Μία και μόνη πηγή αλήθειας: hasText σημαίνει «υπάρχει το αρχείο
    # τώρα». Ελέγχεται ΜΕΤΑ το καθάρισμα, γιατί εκείνο μπορεί να έσβησε
    # κείμενο εγγραφής που είναι ακόμη στη λίστα.
    fixed = 0
    for it in items:
        ada = it['id'][3:] if it['id'].startswith('dv:') else ''
        real = bool(ada) and os.path.exists(os.path.join(DOCS, ada + '.json'))
        if it.get('hasText') and not real:
            fixed += 1
        if real:
            it['hasText'] = True
        else:
            it.pop('hasText', None)
    if fixed:
        log(f'  · {fixed} εγγραφές δήλωναν κείμενο που δεν υπάρχει — διορθώθηκαν')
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

    # Βαθιά σάρωση: μία φορά την ημέρα, ή όποτε ζητηθεί ρητά.
    if DEEP_NOW or datetime.datetime.now(datetime.timezone.utc).hour == DEEP_HOUR:
        deep_since = (datetime.date.today() -
                      datetime.timedelta(days=DEEP_DAYS)).isoformat()
        found = 0
        for subject, extra in DEEP_QUERIES:
            try:
                got = diavgeia(subject, extra, deep_since, orgmap, pages=DEEP_PAGES)
                fresh = [i for i in got if i['id'] not in items]
                for it in got:
                    items.setdefault(it['id'], it)
                found += len(fresh)
                log(f'✓ βαθιά «{subject}»: {len(got)} ({len(fresh)} νέες)')
            except Exception as e:
                log(f'! βαθιά «{subject}»: {e}')
            time.sleep(0.7)
        sources.append({'name': f'Βαθιά σάρωση {DEEP_DAYS} ημερών', 'ok': True,
                        'note': f'{found} επιπλέον ενεργές'})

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
        # ΔΕΝ καταπίνουμε το σφάλμα: αν το feed.json δεν διαβάζεται, η
        # συγχώνευση θα το αντικαθιστούσε με τις λίγες αναρτήσεις της
        # ημέρας και θα χανόταν ολόκληρο το ιστορικό. Καλύτερα να πέσει
        # το τρέξιμο και να μείνει το παλιό αρχείο ως είναι.
        try:
            prev = json.load(open(OUT, encoding='utf-8'))
            old = {i['id']: i for i in prev.get('items', [])}
        except Exception as e:
            log(f'✗ το {OUT} δεν διαβάζεται ({e}) — διακοπή για να μη χαθεί το ιστορικό')
            raise SystemExit(1)
    today = datetime.date.today().isoformat()
    for k, v in items.items():
        v['firstSeen'] = old.get(k, {}).get('firstSeen', today)
    merged = dict(old)
    merged.update(items)
    # Οι παλιές εγγραφές πέρασαν από παλιότερα, χαλαρότερα φίλτρα: τις
    # ξαναελέγχουμε, ώστε ο θόρυβος να φεύγει και αναδρομικά.
    dropped = [k for k, v in merged.items() if not is_call(v.get('title', ''))]
    for k in dropped:
        del merged[k]
    if dropped:
        log(f'— αφαιρέθηκαν {len(dropped)} παλιές εγγραφές που δεν είναι προσκλήσεις')
    QTAGS = {'ΕΣΠΑ', 'LEADER', 'Αγροτικά', 'Επιχειρηματικότητα'}
    for v in merged.values():
        # Οι παλιές εγγραφές είχαν κοπεί με σκέτο t[:300] ή t[:295…299],
        # στη μέση της λέξης. Κάθε αποθηκευμένος τίτλος κοντά στο όριο που
        # ΔΕΝ τελειώνει σε «…» είναι κομμένος από παλιότερο κώδικα και
        # ξανακόβεται σωστά, σε όριο λέξης.
        t0 = v.get('title', '')
        v['title'] = cut(t0, 290) if (len(t0) >= 295 and not t0.endswith('…')) \
                     else cut(t0)
        t = v.get('title', '')
        v['aud'] = audience(t)
        v['tags'] = sorted(set(tags_for(t)) | (set(v.get('tags') or []) & QTAGS))

    out = sorted(merged.values(),
                 key=lambda i: (i.get('date') or '', i.get('firstSeen') or ''),
                 reverse=True)[:KEEP]

    # Τα κείμενα των προσκλήσεων, ώστε η ανάλυση να γίνεται με ένα κλικ
    if not os.environ.get('FEED_SKIP_DOCS'):
        fetch_docs(out)
    else:
        log('— έγγραφα: παραλείφθηκαν')

    # ── Λήξη και παράταση ────────────────────────────────────────────
    # Πρόσκληση που έληξε δεν εμφανίζεται. Όμως μια «3η τροποποίηση» με νέα
    # καταληκτική ημερομηνία είναι η ΙΔΙΑ πρόσκληση με παράταση: οι εκδόσεις
    # μπαίνουν σε μία ομάδα, μετράει η προθεσμία της πιο πρόσφατης, και έτσι
    # μια πρόσκληση που είχε λήξει επανέρχεται μόλις δοθεί παράταση.
    day = datetime.date.today().isoformat()
    groups = {}
    for it in out:
        # Καθαρισμός πριν την ομαδοποίηση: τα πεδία γράφονταν αλλά ποτέ δεν
        # σβήνονταν, οπότε μια πρόσκληση έμενε για πάντα κρυμμένη πίσω από
        # δείκτη προς έκδοση που δεν υπάρχει πια στη ροή.
        for k_old in ('superseded', 'groupTo', 'versions'):
            it.pop(k_old, None)
        k = call_key(it.get('title', ''), it.get('org', ''))
        it['ckey'] = k
        if k:
            groups.setdefault(k, []).append(it)
    revived = 0
    for g in groups.values():
        g.sort(key=lambda i: (i.get('date') or '', i.get('firstSeen') or ''))
        newest = g[-1]
        due = next((i.get('dateTo') for i in reversed(g) if i.get('dateTo')), '')
        for i in g:
            if i is not newest:
                i['superseded'] = newest['id']
            if due:
                i['groupTo'] = due
        # Νέα τροποποίηση χωρίς αναγνωρίσιμη προθεσμία: η παλιά, ληγμένη
        # ημερομηνία ΔΕΝ ισχύει για αυτήν — αλλιώς μια φρέσκια παράταση
        # κρυβόταν ως ληγμένη. Μένει χωρίς προθεσμία, δηλαδή ορατή.
        if not newest.get('dateTo') and newest.get('groupTo', '') < day:
            newest.pop('groupTo', None)
        if len(g) > 1:
            newest['versions'] = len(g)
            own = newest.get('dateTo') or ''
            older = [i.get('dateTo') or '' for i in g[:-1] if i.get('dateTo')]
            if own and older and min(older) < day <= own:
                revived += 1
    for it in out:
        d = it.get('groupTo') or it.get('dateTo') or ''
        it['expired'] = bool(d and d < day)
    live = [i for i in out if not i.get('expired') and not i.get('superseded')]
    log(f'✓ ενεργές: {len(live)} από {len(out)} '
        f'({sum(1 for i in out if i.get("expired"))} ληγμένες, '
        f'{sum(1 for i in out if i.get("superseded"))} παλιές εκδόσεις)'
        + (f' · {revived} πήραν παράταση' if revived else ''))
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
