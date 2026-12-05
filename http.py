"""LangMix module "http": talk to websites.  get module "http"

LangMix gives this file the name `lm`, which is the interpreter itself.
"""
import http.client
import urllib.error
import urllib.parse
import urllib.request


def send(url, method="GET", data=None, size=0, headers=None):
    """Returns (status code, up to `size` bytes of the reply)."""
    url = str(url).strip()
    if urllib.parse.urlsplit(url).scheme.lower() not in ("http", "https"):
        raise lm.bad_value("a URL must start with http:// or https://")
    try:
        request = urllib.request.Request(
            url, data=data, method=method,
            headers={"User-Agent": "LangMix", **(headers or {})})
        try:
            reply = urllib.request.urlopen(request, timeout=20)
        except urllib.error.HTTPError as err:      # 404, 418, 500 ...
            reply = err
        with reply:
            return reply.code, reply.read(size) if size else b""
    except (OSError, ValueError, http.client.HTTPException) as err:
        raise lm.LangError(0x0e, "NETWORK_ERROR", str(err))


def text_of(code, body):
    if code >= 400:
        raise lm.LangError(0x0e, "NETWORK_ERROR", f"the website answered {code}")
    return lm.fits(body.decode("utf-8", errors="replace"))


def get(size, url):
    try:
        size = int(str(size).strip())
    except ValueError:
        raise lm.bad_value("packet size must be a whole number of bytes")
    if not 1 <= size <= lm.MAX_TEXT:
        raise lm.bad_value(f"packet size must be 1 to {lm.MAX_TEXT}")
    return text_of(*send(url, size=size))


def post(data, url):
    body = str(data).encode("utf-8", errors="replace")
    return text_of(*send(url, "POST", body, lm.MAX_TEXT,
                         {"Content-Type": "text/plain; charset=utf-8"}))


def code(url):
    return send(url)[0]


def httpcp(url):
    """Ask the website to brew coffee (HTCPCP, the April Fools protocol)."""
    answer = send(url, "BREW", b"start", headers={
        "Content-Type": "message/coffeepot"})[0]
    if answer == 418:
        return "HTCPCP: yes, 418 I'm a teapot"
    return f"HTCPCP: no sign of it (answered {answer})"


COMMANDS = {"get": get, "post": post, "code": code, "httpcp": httpcp}
