from asyncio import timeout
from ipaddress import IPv6Address, ip_address, ip_network
from time import monotonic

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOCAL_ORIGINS = [
    "http://127.0.0.1:5173", "http://localhost:5173",
    "http://127.0.0.1:8000", "http://localhost:8000",
]

_PUBLIC_RESPONSE_HEADERS = {
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "font-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    ),
    "X-Frame-Options": "DENY",
}


def error_response(status: int, code: str, message: str, *, retry_after: int | None = None) -> JSONResponse:
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status,
                        headers=headers)


class PublicRequestLimit:
    def __init__(self):
        self.window = -1
        self.total = 0
        self.posts = 0
        self.clients: dict[str, tuple[int, int]] = {}

    @staticmethod
    def _client(headers: Headers) -> str:
        # Render's public edge overwrites this field. Never use caller-supplied X-Forwarded-For.
        addresses = headers.getlist("cf-connecting-ip")
        if len(addresses) == 1 and len(addresses[0]) <= 45 and "%" not in addresses[0]:
            try:
                address = ip_address(addresses[0])
                if isinstance(address, IPv6Address):
                    return str(address.ipv4_mapped or ip_network(f"{address}/64", strict=False))
                return str(address)
            except ValueError:
                pass
        return "unattributed"

    def retry_after(self, headers: Headers, *, write: bool) -> int | None:
        now = int(monotonic())
        window, second = divmod(now, 60)
        if window != self.window:
            self.window = window
            self.total = self.posts = 0
            self.clients.clear()
        client = self._client(headers)
        requests, posts = self.clients.get(client, (0, 0))
        if self.total >= 360 or requests >= 150 or (write and (self.posts >= 12 or posts >= 5)):
            return 60 - second
        self.total += 1
        self.posts += int(write)
        self.clients[client] = requests + 1, posts + int(write)
        return None


class WebPolicy:
    def __init__(self, app: ASGIApp, *, render_hostname: str | None = None):
        self.app = app
        self.render_hostname = render_hostname
        self.origins = [f"https://{render_hostname}"] if render_hostname else LOCAL_ORIGINS
        self.limiter = PublicRequestLimit() if render_hostname else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path, method = scope["path"], scope["method"]
        is_api = path.startswith("/api/")
        headers = Headers(scope=scope)

        async def protected_send(message):
            if message["type"] == "http.response.start":
                response_headers = MutableHeaders(scope=message)
                if is_api:
                    response_headers["Cache-Control"] = "no-store"
                    response_headers["X-Content-Type-Options"] = "nosniff"
                    response_headers["Referrer-Policy"] = "no-referrer"
                if self.render_hostname:
                    for key, value in _PUBLIC_RESPONSE_HEADERS.items():
                        response_headers[key] = value
            await send(message)

        if self.render_hostname:
            hosts = headers.getlist("host")
            if len(hosts) != 1 or hosts[0].lower() not in {self.render_hostname, f"{self.render_hostname}:443"}:
                await error_response(400, "invalid_host", "This hostname is not allowed.")(scope, receive, protected_send)
                return
            if self.limiter is not None and (path, method) != ("/api/health", "GET"):
                retry_after = self.limiter.retry_after(headers, write=method == "POST")
                if retry_after is not None:
                    await error_response(429, "rate_limited", "Too many requests. Try again shortly.",
                                         retry_after=retry_after)(scope, receive, protected_send)
                    return

        if not is_api:
            await self.app(scope, receive, protected_send if self.render_hostname else send)
            return
        if self.render_hostname and path.rstrip("/") == "/api/reports/import":
            await error_response(404, "import_disabled", "Report import is available only in the local workspace.")(
                scope, receive, protected_send)
            return
        origins = headers.getlist("origin")
        if ((origins or (self.render_hostname and method == "POST"))
                and (len(origins) != 1 or origins[0] not in self.origins)):
            await error_response(403, "invalid_origin", "This browser origin is not allowed.")(
                scope, receive, protected_send)
            return

        if method != "POST":
            await self.app(scope, receive, protected_send)
            return
        maximum = 2_000_000 if path.rstrip("/") == "/api/reports/import" else 16_384
        oversized = error_response(413, "body_too_large", "This request exceeds the upload limit.")
        length = headers.get("content-length")
        if length is not None and (not length.isdigit() or len(length) > 10 or int(length) > maximum):
            await oversized(scope, receive, protected_send)
            return
        body = bytearray()
        try:
            async with timeout(5 if self.render_hostname else None):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    if len(body) + len(chunk) > maximum:
                        await oversized(scope, receive, protected_send)
                        return
                    body.extend(chunk)
                    if not message.get("more_body"):
                        break
        except TimeoutError:
            await error_response(408, "body_timeout", "The request upload took too long.")(
                scope, receive, protected_send)
            return
        replayed = False

        async def replay():
            nonlocal replayed
            if replayed:
                return await receive()
            replayed = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, protected_send)
