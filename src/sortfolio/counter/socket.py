"""Standard-library HTTP adapter for the receiving station."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlparse

from ..logbook import Conflict, Unknown
from .terminal import ACTIONS


class BodyError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def duplicates_rejected(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f'duplicate JSON field {key}')
        data[key] = value
    return data


def parse(raw):
    return json.loads(raw, object_pairs_hook=duplicates_rejected)


def read_payload(headers, source):
    mime = headers.get('Content-Type', '').split(';', 1)[0].lower().strip()
    if mime != 'application/json':
        raise BodyError(415, 'expected application/json')
    if headers.get('Transfer-Encoding'):
        raise BodyError(400, 'chunked requests are unsupported')
    text_length = headers.get('Content-Length', '')
    if not text_length.isdecimal() or not text_length.isascii() or len(text_length) > 9:
        raise BodyError(411, 'supply a content length')
    limit = int(text_length)
    if limit > 2_097_152:
        raise BodyError(413, 'cart request too large')
    chunk = source.read(limit)
    if len(chunk) != limit:
        raise BodyError(400, 'truncated request')
    try:
        return parse(chunk.decode('utf-8'))
    except (UnicodeError, ValueError) as exc:
        raise BodyError(400, str(exc)) from exc


def dispatch(counter, method, path, receive):
    address = urlparse(path).path
    if method == 'GET' and address == '/healthz':
        return 200, {'state': 'ready', 'service': 'sortfolio'}
    if method == 'GET' and address == '/routes':
        return 200, {'GET': ['/healthz', '/routes'], 'POST': [f'/api/{action}' for action in ACTIONS]}
    action = address.removeprefix('/api/')
    if not address.startswith('/api/') or action not in ACTIONS:
        return 404, {'error': 'unassigned operation'}
    if method != 'POST':
        return 405, {'error': 'use POST for operations'}
    try:
        return 200, counter.do(action, receive())
    except BodyError as problem:
        return problem.status, {'error': str(problem)}
    except Unknown as problem:
        return 404, {'error': str(problem)}
    except Conflict as problem:
        return 409, {'error': str(problem)}
    except (ValueError, TypeError, KeyError) as problem:
        return 422, {'error': str(problem)}


def listener(host, port, counter):
    class TicketRequest(BaseHTTPRequestHandler):
        def exchange(self):
            status, reply = dispatch(counter, self.command, self.path,
                                     lambda: read_payload(self.headers, self.rfile))
            body = json.dumps(reply, sort_keys=True).encode('ascii')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = exchange
        do_POST = exchange

        def log_message(self, format_text, *args):
            return

    return ThreadingHTTPServer((host, port), TicketRequest)
