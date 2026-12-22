#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Εικονικός διακομιστής ταυτοποίησης — μόνο για δοκιμές.

Μιμείται τα τέσσερα αιτήματα του Supabase Auth που χρησιμοποιεί η σελίδα,
ώστε ο αυτόματος έλεγχος να δοκιμάζει ΟΛΗ τη ροή εισόδου (αποστολή κωδικού,
λάθος κωδικός, επιτυχία, ανανέωση συνεδρίας, αποσύνδεση) χωρίς πραγματικό
λογαριασμό, χωρίς πραγματικό email και χωρίς κανένα μυστικό στο workflow.

Δοκιμάζει τον ΔΙΚΟ ΜΑΣ κώδικα, όχι τον πάροχο. Ο πάροχος δοκιμάζεται από
τους πραγματικούς χρήστες — γι' αυτό οι απαντήσεις εδώ έχουν τη μορφή που
δίνει ο αληθινός, μαζί με τα σφάλματά του.

    python3 .github/scripts/mock_auth.py 8788

Ο σωστός κωδικός είναι πάντα 123456. Email που περιέχει «blocked»
επιστρέφει 429, ώστε να ελέγχεται και το μήνυμα υπερβολικών προσπαθειών.
"""
import os
import json
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

GOOD_CODE = '123456'
TTL = int(sys.argv[2]) if len(sys.argv) > 2 else 3600

SENT = {}        # email -> πόσες φορές ζητήθηκε κωδικός
TOKENS = {}      # refresh_token -> email
ACCESS = {}      # access_token -> email  (για τον έλεγχο της αποθήκης)
SERVICE_KEY = 'mock-service-key'   # ο «πίσω» κωδικός, μόνο για ανέβασμα
STORE = {}       # bucket/key -> bytes
NOPLAN = 'nosub' # email που περιέχει αυτό ⇒ 403, για να δοκιμάζεται η συνδρομή


def _tok():
    return secrets.token_hex(16)


def _session(email):
    """Η απάντηση έχει ακριβώς τα πεδία που διαβάζει η σελίδα."""
    rt = _tok()
    TOKENS[rt] = email
    at = _tok()
    ACCESS[at] = email
    return {
        'access_token': at,
        'refresh_token': rt,
        'token_type': 'bearer',
        'expires_in': TTL,
        'user': {'id': 'mock-' + str(abs(hash(email)) % 10**8), 'email': email},
    }


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def _cors(self):
        o = self.headers.get('Origin') or '*'
        self.send_header('Access-Control-Allow-Origin', o)
        self.send_header('Vary', 'Origin')
        self.send_header('Access-Control-Allow-Headers',
                         'authorization, apikey, content-type, x-client-info')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, OPTIONS')
        self.send_header('Access-Control-Max-Age', '600')

    def _send(self, code, obj=None):
        body = b'' if obj is None else json.dumps(obj).encode()
        self.send_response(code)
        self._cors()
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _raw(self, code, body, ctype='application/json'):
        self.send_response(code)
        self._cors()
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _whoami(self):
        """Ποιος ζητά το αρχείο: επιστρέφει (email, σφάλμα)."""
        h = self.headers.get('Authorization') or ''
        if not h.startswith('Bearer '):
            return None, 401
        tok = h[7:].strip()
        if tok == SERVICE_KEY:        # ο συλλέκτης, όχι χρήστης
            return '*service*', None
        email = ACCESS.get(tok)
        if not email:
            return None, 401
        if NOPLAN in email:           # συνδεδεμένος αλλά χωρίς συνδρομή
            return None, 403
        return email, None

    def do_GET(self):
        path = urlparse(self.path).path
        if not path.startswith('/storage/v1/object/'):
            return self._send(404, {'message': 'not found'})
        if not self.headers.get('apikey'):
            return self._send(401, {'message': 'No API key found in request'})
        who, err = self._whoami()
        if err == 401:
            return self._send(401, {'message': 'Invalid JWT'})
        if err == 403:
            return self._send(403, {'message': 'new row violates row-level security policy'})
        key = unquote(path[len('/storage/v1/object/'):])
        if key in STORE:
            return self._raw(200, STORE[key], 'application/json')
        # Ό,τι δεν ανέβηκε ρητά, σερβίρεται από τον δίσκο — ώστε οι
        # δοκιμές να τρέχουν πάνω σε αληθινά δεδομένα.
        disk = os.path.normpath(os.path.join(ROOT, key))
        if disk.startswith(ROOT + os.sep) and os.path.isfile(disk):
            with open(disk, 'rb') as f:
                return self._raw(200, f.read(), 'application/json')
        return self._send(404, {'message': 'Object not found'})

    def do_PUT(self):
        return self._upload()

    def _upload(self):
        path = urlparse(self.path).path
        if not path.startswith('/storage/v1/object/'):
            return self._send(404, {'message': 'not found'})
        h = self.headers.get('Authorization') or ''
        if h[7:].strip() != SERVICE_KEY:
            return self._send(403, {'message': 'only the service role may upload'})
        n = int(self.headers.get('Content-Length') or 0)
        key = unquote(path[len('/storage/v1/object/'):])
        STORE[key] = self.rfile.read(n)
        return self._send(200, {'Key': key})

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_POST(self):
        path = urlparse(self.path).path
        qs = urlparse(self.path).query
        if path.startswith('/storage/v1/object/'):
            return self._upload()
        n = int(self.headers.get('Content-Length') or 0)
        try:
            body = json.loads(self.rfile.read(n) or b'{}')
        except Exception:
            return self._send(400, {'error_description': 'invalid json'})

        # Ο αληθινός απαιτεί το δημόσιο κλειδί σε κάθε αίτημα.
        if not self.headers.get('apikey'):
            return self._send(401, {'message': 'No API key found in request'})

        if path == '/auth/v1/otp':
            email = str(body.get('email') or '').strip().lower()
            if '@' not in email:
                return self._send(400, {'error_description': 'Unable to validate email address'})
            if 'blocked' in email:
                return self._send(429, {'message': 'Email rate limit exceeded'})
            SENT[email] = SENT.get(email, 0) + 1
            print(f'[mock] κωδικός για {email}: {GOOD_CODE}', flush=True)
            return self._send(200, {})

        if path == '/auth/v1/verify':
            email = str(body.get('email') or '').strip().lower()
            code = str(body.get('token') or '')
            if email not in SENT:
                return self._send(400, {'error_description': 'Token has expired or is invalid'})
            if code != GOOD_CODE:
                return self._send(400, {'error_description': 'Token has expired or is invalid'})
            return self._send(200, _session(email))

        if path == '/auth/v1/token' and 'refresh_token' in qs:
            rt = str(body.get('refresh_token') or '')
            email = TOKENS.pop(rt, None)          # περιστροφή: μιας χρήσης
            if not email:
                return self._send(400, {'error_description': 'Invalid Refresh Token'})
            return self._send(200, _session(email))

        if path == '/auth/v1/logout':
            return self._send(204)

        return self._send(404, {'message': 'not found'})


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8788
    srv = ThreadingHTTPServer(('127.0.0.1', port), H)
    print(f'[mock] ταυτοποίηση στο http://127.0.0.1:{port} '
          f'(κωδικός {GOOD_CODE}, διάρκεια {TTL}s)', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
