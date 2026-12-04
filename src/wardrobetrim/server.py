from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import os
import sqlite3
from urllib.parse import parse_qsl, unquote, urlsplit

from .settings import QUERY_ROUTE
from .storage import Fault, canonical, record
from .conservation_gate.contracts import Reader


ACTIONS = ('stage', 'publish', 'cancel', 'rollback')


class HttpService:
    def __init__(self, desk, operator='', identities=None):
        self.engine = desk
        self.admin = ('Bearer ' + operator).encode() if operator else b''
        self.identities = {(f'Bearer {token}').encode(): Reader.decode(profile) for token, profile in (identities or {}).items()}
        self.routes = {('GET', '/healthz'): self.health, ('GET', '/routes'): self.names,
                       ('GET', '/api/editions'): self.versions, ('POST', QUERY_ROUTE): self.query}
        self.routes.update({('POST', f'/api/changes/{verb}'): partial(self.mutate, verb) for verb in ACTIONS})

    def principal(self, credential):
        if not credential:
            return Reader()
        encrypted = credential.encode()
        for secret, actor in self.identities.items():
            if hmac.compare_digest(secret, encrypted):
                return actor
        raise Fault('BAD_CREDENTIAL', '身份访问凭据无效', 401)

    def health(self, _auth, _parameters, _body):
        published = tuple(self.engine.editions().values())
        return dict(status='ok' if all(published) else 'empty', service='wardrobetrim')

    def names(self, *_request):
        all_routes = [f'{method} {route}' for method, route in self.routes]
        return {'routes': all_routes + ['GET /api/receipt/{id}']}

    def versions(self, _auth, params, _body):
        return self.engine.editions(params.get('channel'))

    def query(self, auth, _params, payload):
        return self.engine.query(payload, self.principal(auth))

    def mutate(self, verb, auth, _params, payload):
        if not self.admin or not hmac.compare_digest(self.admin, auth.encode()):
            raise Fault('OPERATOR_REQUIRED', '操作登记册需要值班员凭据', 403)
        return self.engine.apply(verb, payload)

    def dispatch(self, method, path, body=None, credential=''):
        parsed = urlsplit(path)
        selected = self.routes.get((method, parsed.path))
        if selected is not None:
            return selected(credential, dict(parse_qsl(parsed.query, max_num_fields=30)), body)
        if method == 'GET' and parsed.path.startswith('/api/receipt/'):
            identifier = unquote(parsed.path.split('/', 3)[3])
            return self.engine.receipt(identifier, self.principal(credential))
        raise Fault('NO_ROUTE', '请求地址未登记', 404)


class RequestHandler(BaseHTTPRequestHandler):
    def __init__(self, adapter, *args, **kwargs):
        self.adapter = adapter
        super().__init__(*args, **kwargs)

    def handle_json(self):
        try:
            obj = self.document() if self.command == 'POST' else None
            data = self.adapter.dispatch(self.command, self.path, obj, self.headers.get('Authorization', ''))
            self.respond(200, data)
        except Fault as condition:
            self.respond(condition.status, dict(error=condition.reason, message=str(condition)))
        except sqlite3.OperationalError:
            self.respond(503, dict(error='STORE_BUSY', message='交易库暂不可访问'))
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def respond(self, code, value):
        blob = canonical(value).encode('utf-8')
        self.send_response(code)
        for label, val in (('Content-Type', 'application/json; charset=utf-8'), ('Content-Length', str(len(blob))), ('Cache-Control', 'no-store')):
            self.send_header(label, val)
        self.end_headers()
        self.wfile.write(blob)

    def document(self):
        size = self.headers.get('Content-Length')
        if size is None or not size.isascii() or not size.isdecimal() or len(size) > 8:
            raise Fault('BAD_LENGTH', '请求大小无效', 400)
        length = int(size)
        if not 1 <= length <= 1024**2:
            raise Fault('BAD_LENGTH', '请求允许 1 MiB 内容', 413)
        if self.headers.get_content_type() != 'application/json':
            raise Fault('BAD_CONTENT_TYPE', '请输入 JSON 数据', 415)
        try:
            decoded = json.loads(self.rfile.read(length).decode('utf-8'))
        except (json.JSONDecodeError, UnicodeError) as error:
            raise Fault('INVALID_JSON', '无法解析请求内容', 400) from error
        return record(decoded)

    do_GET = do_POST = handle_json


def serve(desk, host, port, stop=None):
    identity_data = os.getenv('SERVICE_READERS', '')
    identity_map = record(json.loads(identity_data)) if identity_data else {}
    router = HttpService(desk, os.getenv('SERVICE_OPERATOR_KEY', ''), identity_map)
    with ThreadingHTTPServer((host, port), partial(RequestHandler, router)) as listener:
        address, service_port = listener.server_address
        print(f'wardrobetrim listening at {address}:{service_port}', flush=True)
        listener.serve_forever()
