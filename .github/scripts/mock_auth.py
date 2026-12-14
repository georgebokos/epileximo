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
import json
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

GOOD_CODE = '123456'
TTL = int(sys.argv[2]) if len(sys.argv) > 2 else 3600

SENT = {}        # email -> πόσες φορές ζητήθηκε κωδικός
TOKENS = {}      # refresh_token -> email


def _tok():
    return secrets.token_hex(16)


def _session(email):
    """Η απάντηση έχει ακριβώς τα πεδία που διαβάζει η σελίδα."""
    rt = _tok()
    TOKENS[rt] = email
    return {
        'access_token': _tok(),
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
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS')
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

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_POST(self):
        path = urlparse(self.path).path
        qs = urlparse(self.path).query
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
