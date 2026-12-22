"""Personal access tokens shared by REST and remote MCP. No OAuth claims."""
import hashlib
import hmac
import json
import logging
import ipaddress
import secrets
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app.config import settings

logger = logging.getLogger('zdwiki.auth')
identity = ContextVar('zdwiki_identity', default=None)
COOKIE = 'zdwiki_session'
LOCAL_COOKIE = 'zdwiki_local_session'
LOCAL_SESSION_KEY = secrets.token_bytes(32)  # Restart revokes automatic local sessions.
LOCAL_SESSION_TTL = 28800
LEVELS = {'read': 0, 'write': 1, 'admin': 2}


class Principal(BaseModel):
    id: str = Field(min_length=1, max_length=100, pattern=r'^[a-zA-Z0-9_.-]+$')
    role: Literal['read', 'write', 'admin'] = 'read'
    kind: Literal['human', 'agent'] = 'agent'
    sha256: str = Field(pattern=r'^[a-f0-9]{64}$', repr=False)

    def permits(self, role):
        return LEVELS[self.role] >= LEVELS[role]


def token_records(config=settings):
    if not config.tokens_file:
        if config.auth_required:
            raise ValueError('ZDWIKI_TOKENS_FILE is required')
        return []
    data = json.loads(Path(config.tokens_file).read_text(encoding='utf-8'))
    records = [Principal.model_validate(row) for row in data['tokens']]
    if not records or len({r.id for r in records}) != len(records) or len({r.sha256 for r in records}) != len(records):
        raise ValueError('Token configuration must contain unique identities and hashes')
    return records


def authenticate(token, config=settings):
    digest = hashlib.sha256(token.encode()).hexdigest()
    for record in token_records(config):
        if hmac.compare_digest(record.sha256, digest):
            return record
    return None


def protected(config=settings):
    return config.auth_required or bool(config.tokens_file)


def local_origin(origin):
    try:
        url = urlsplit(origin)
        return url.scheme in ('http', 'https') and url.hostname == 'localhost' and not url.username
    except ValueError:
        return False


def direct_local_request(request, config=settings):
    """Never trust Host or forwarding headers alone as proof of locality."""
    if not config.local_web_access or request.url.hostname != 'localhost':
        return False
    if any(k == 'forwarded' or k.startswith('x-forwarded-') for k in request.headers):
        return False
    try:
        if not request.client or not ipaddress.ip_address(request.client.host).is_loopback:
            return False
    except ValueError:
        return False
    origin = request.headers.get('origin')
    if origin and (origin not in config.allowed_origins or not local_origin(origin)):
        return False
    if request.headers.get('sec-fetch-site') == 'cross-site':
        return False
    return request.method in ('GET', 'HEAD', 'OPTIONS') or bool(origin)


def local_principal():
    # The local browser is the human owner of this process, not an MCP agent.
    return Principal(id='localhost', kind='human', role='admin', sha256='0' * 64)


def full_web_request(request, config):
    """Opt-in shared access for the configured web authority, never for MCP."""
    if config.web_access_mode != 'full':
        return False
    host = request.headers.get('host', '').lower()
    origin = request.headers.get('origin')
    if request.headers.get('sec-fetch-site') in ('cross-site', 'same-site'):
        return False
    if not origin and request.method not in ('GET', 'HEAD'):
        return False
    return any(url.lower() in (f'http://{host}', f'https://{host}')
               and (not origin or origin == url) for url in config.allowed_origins)


def new_local_session():
    payload = f'{int(time.time()) + LOCAL_SESSION_TTL}.{secrets.token_hex(16)}'
    signature = hmac.new(LOCAL_SESSION_KEY, payload.encode(), hashlib.sha256).hexdigest()
    return f'{payload}.{signature}'


def local_session_principal(request, config=settings):
    """A capability issued directly on loopback; never issued through a proxy."""
    if not config.local_web_access:
        return None
    # Next.js rewrites use an internal Host. The signed cookie, not these headers,
    # authenticates the caller; host checks additionally prevent use on IP/domain.
    host = request.headers.get('x-forwarded-host', request.headers.get('host', ''))
    try:
        if urlsplit('http://' + host).hostname != 'localhost':
            return None
        payload, signature = request.cookies.get(LOCAL_COOKIE, '').rsplit('.', 1)
        expires, nonce = payload.split('.')
        expected = hmac.new(LOCAL_SESSION_KEY, payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected) or int(expires) <= int(time.time()):
            return None
    except (ValueError, TypeError):
        return None
    origin = request.headers.get('origin')
    if origin and (origin not in config.allowed_origins or not local_origin(origin)):
        return None
    if request.headers.get('sec-fetch-site') == 'cross-site':
        return None
    return local_principal()


def required_role(path, method):
    if method in ('GET', 'HEAD', 'OPTIONS'):
        return 'read'
    if path in ('/api/search', '/api/ask', '/api/ask/stream'):
        return 'read'
    if '/proposals/' in path or path == '/api/index/rebuild' or method == 'DELETE':
        return 'admin'
    return 'write'


class AccessMiddleware:
    def __init__(self, app, config=settings):
        self.app, self.config = app, config

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        request = Request(scope, receive)
        path = request.url.path.rstrip('/') or '/'
        is_mcp = path == '/mcp' or path.startswith('/mcp/')
        active = protected(self.config)
        async def reject(message, status):
            headers = {'WWW-Authenticate': 'Bearer realm="zdwiki"'} if status == 401 else {}
            return await JSONResponse({'detail': message}, status_code=status, headers=headers)(scope, receive, send)
        if is_mcp and not active:
            return await reject('Remote MCP requires configured tokens', 404)
        if request.url.hostname not in self.config.allowed_hosts:
            return await reject('Host not allowed', 403)
        origin = request.headers.get('origin')
        if origin and origin not in self.config.allowed_origins:
            return await reject('Origin not allowed', 403)
        if request.method == 'OPTIONS' and origin:
            return await self.app(scope, receive, send)
        if path in ('/health', '/ready'):
            return await self.app(scope, receive, send)
        if path == '/auth/local-session':
            if request.method != 'POST' or request.headers.get('authorization') or not direct_local_request(request, self.config):
                return await reject('Local session requires a direct localhost connection and Origin', 403)
            response = Response(status_code=204, headers={'Cache-Control': 'no-store'})
            response.set_cookie(LOCAL_COOKIE, new_local_session(), httponly=True,
                                secure=request.url.scheme == 'https', samesite='strict',
                                max_age=LOCAL_SESSION_TTL, path='/')
            # Handled before CORSMiddleware: apply only the validated exact origin.
            response.headers['Access-Control-Allow-Origin'] = origin
            response.headers['Access-Control-Allow-Credentials'] = 'true'
            response.headers['Vary'] = 'Origin'
            return await response(scope, receive, send)
        if path in ('/auth/login', '/auth/logout'):
            if path == '/auth/login' and request.method == 'GET' and full_web_request(request, self.config):
                return await RedirectResponse('/', status_code=303, headers={'Cache-Control': 'no-store'})(scope, receive, send)
            if request.method == 'POST' and not origin:
                return await reject('Origin required', 403)
            return await self.app(scope, receive, send)
        authorization = request.headers.get('authorization', '')
        token = authorization[7:] if authorization.lower().startswith('bearer ') else ''
        cookie_auth = not authorization and not is_mcp
        if cookie_auth:
            token = request.cookies.get(COOKIE, '')
        try:
            principal = authenticate(token, self.config) if token else None
        except (OSError, ValueError, KeyError, TypeError):
            return await reject('Authentication configuration unavailable', 503)
        # Explicit Authorization always wins, even when invalid or read-only.
        if 'authorization' not in request.headers and not is_mcp and not principal:
            principal = local_session_principal(request, self.config)
            if not principal and direct_local_request(request, self.config):
                principal = local_principal()
            if not principal and path.startswith('/api/') and full_web_request(request, self.config):
                principal = Principal(id='web-full', kind='human', role='admin', sha256='0' * 64)
        if not principal:
            return await reject('Bearer token required or invalid', 401)
        if cookie_auth and request.method not in ('GET', 'HEAD', 'OPTIONS') and not origin:
            return await reject('Origin required for cookie requests', 403)
        if not is_mcp and not principal.permits(required_role(path, request.method)):
            return await reject('Insufficient permission', 403)
        scope.setdefault('state', {})['principal'] = principal
        marker = identity.set(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            identity.reset(marker)


router = APIRouter(prefix='/auth', include_in_schema=False)
LOGIN = '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Sign in to zdWiki</title><body style="font-family:system-ui;max-width:28rem;margin:12vh auto;padding:1rem">
<h1>Sign in to zdWiki</h1><p>Enter your personal access token.</p>
<form method="post"><label>Access token <input name="token" type="password" required autocomplete="off" style="width:100%;padding:.6rem;box-sizing:border-box"></label>
<button style="margin-top:1rem;padding:.6rem 1rem">Sign in</button></form></body></html>'''


@router.get('/login')
async def login_page():
    return HTMLResponse(LOGIN, headers={'Cache-Control': 'no-store', 'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"})


@router.post('/login')
async def login(request: Request):
    token = str((await request.form()).get('token', ''))
    try:
        principal = authenticate(token)
    except (OSError, ValueError, KeyError, TypeError):
        return JSONResponse({'detail': 'Authentication unavailable'}, status_code=503)
    if not principal or principal.kind != 'human':
        return HTMLResponse('Invalid human access token. <a href="/auth/login">Try again</a>', status_code=401)
    response = RedirectResponse('/', status_code=303, headers={'Cache-Control': 'no-store'})
    response.set_cookie(COOKIE, token, httponly=True, secure=settings.cookie_secure, samesite='strict', max_age=28800, path='/')
    return response


@router.post('/logout')
async def logout():
    response = RedirectResponse('/auth/login', status_code=303)
    response.delete_cookie(COOKIE, path='/')
    response.delete_cookie(LOCAL_COOKIE, path='/')
    return response
