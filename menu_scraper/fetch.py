"""Get permitted sources with Crawlee. A refusal is a result to report, never something to work around."""
import asyncio, hashlib, logging, re, mimetypes, uuid
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse
from .model import issue

AGENT = 'ZuldeiraMenuReader/0.1 (authorized menu data; honest identification, no browser disguise)'
STOP = {401: "ACCESS_DENIED", 402: "ACCESS_DENIED", 403: "ACCESS_DENIED", 407: "ACCESS_DENIED", 451: "ACCESS_DENIED", 429: "RATE_LIMITED", 404: "NOT_FOUND", 410: "NOT_FOUND"}
WALL = re.compile(rb"g-recaptcha|h-captcha|cf-challenge|cf-turnstile|verify (?:that )?you are (?:a )?human|are you a robot|unusual traffic", re.I)
LOGIN = re.compile(rb"<input[^>]+type=[\"']?password", re.I)


def allowed(url, rules):
    """rules: [{'prefix': 'https://site/menu', 'basis': 'owner emailed permission 2026-12-01'}]"""
    u = urlparse(url)
    for r in rules or []:
        p = urlparse(r["prefix"])
        if r.get("basis") and (u.scheme, u.netloc) == (p.scheme, p.netloc) and (u.path or "/").startswith(p.path or "/"): return r
    return None


def kind(body, ctype, url):
    if body[:1024].lstrip().startswith(b"%PDF") : return "pdf"
    if body[:4] in (b"\x89PNG", b"RIFF") or body[:3] == b"\xff\xd8\xff" or body[:4] in (b"II*\0", b"MM\0*"): return "image"
    if "html" in (ctype or "") or re.search(rb"<(!doctype html|html|body|div|table|ul|section|h\d)\b", body[:4096], re.I): return "html"
    return None


def check_body(body, ctype, url):
    if not body.strip(): return None, [issue("EMPTY_CONTENT", url, "the source answered but sent nothing")]
    k = kind(body, ctype, url)
    if not k: return None, [issue("UNSUPPORTED_TYPE", url, f"not a web page, PDF or image ({ctype})")]
    if k == "html" and WALL.search(body): return None, [issue("CAPTCHA", url, "the site asks for a human check; stopped")]
    if k == "html" and LOGIN.search(body): return None, [issue("LOGIN_REQUIRED", url, "the page is a sign-in page; stopped")]
    return k, []


async def _fetch(urls, rules, timeout, retries):
    from crawlee import ConcurrencySettings, Request
    from crawlee.crawlers import HttpCrawler, HttpCrawlingContext
    from crawlee.http_clients import ImpitHttpClient
    from crawlee.storage_clients import MemoryStorageClient
    got, issues = {}, []
    crawler = HttpCrawler(
        respect_robots_txt_file=True, retry_on_blocked=False, use_session_pool=False, max_session_rotations=0,   # Crawlee's own defaults differ
        max_request_retries=retries, http_client=ImpitHttpClient(browser=None, timeout=timeout, headers={'User-Agent': AGENT}), max_requests_per_crawl=len(urls) + 5, storage_client=MemoryStorageClient(), configure_logging=False, navigation_timeout=timedelta(seconds=timeout),
        request_handler_timeout=timedelta(seconds=timeout + 5), ignore_http_error_status_codes=[*range(400, 500)],
        concurrency_settings=ConcurrencySettings(min_concurrency=1, max_concurrency=1, desired_concurrency=1, max_tasks_per_minute=60))
    logging.getLogger("crawlee").setLevel(logging.CRITICAL); crawler.log.setLevel(logging.CRITICAL)

    @crawler.router.default_handler
    async def handler(c: HttpCrawlingContext):
        url, final, code = c.request.url, c.request.loaded_url or c.request.url, c.http_response.status_code
        if not allowed(final, rules): issues.append(issue("REDIRECT_NOT_AUTHORIZED", url, f"sent to {final}, which is not on the permission list")); return
        if code >= 400: issues.append(issue(STOP.get(code, "HTTP_ERROR"), url, f"the site answered {code}; stopped")); return
        body = await c.http_response.read(); h = dict(c.http_response.headers)
        ln = h.get("content-length")
        if ln and ln.isdigit() and "content-encoding" not in h and len(body) != int(ln): issues.append(issue("TRUNCATED", url, f"got {len(body)} of {ln} bytes")); return
        k, bad = check_body(body, h.get("content-type"), url)
        if bad: issues.extend(bad); return
        enc = re.search(r"charset=([\w-]+)", h.get("content-type", ""))
        got[url] = dict(url=url, final_url=final, status=code, kind=k, body=body, encoding=enc[1] if enc else None)

    @crawler.failed_request_handler
    async def failed(c, err):
        t = type(err).__name__; m = str(err)[:160]
        code = "SERVER_ERROR" if re.search(r"\b5\d\d\b", m) else "NETWORK_ERROR"
        issues.append(issue(code, c.request.url, f"failed after {retries + 1} tries ({t}: {m})"))

    @crawler.on_skipped_request
    async def skipped(url, reason): issues.append(issue("ROBOTS_DISALLOWED", url, "robots.txt asks crawlers not to open this page; stopped"))
    await crawler.run([Request.from_url(u, unique_key=uuid.uuid4().hex) for u in urls])     # fresh key: a repeat run must fetch again
    return got, issues


def fetch(sources, rules, timeout=20, retries=2):
    """sources: URLs or local file paths. Returns ({source: page}, issues)."""
    got, issues, web = {}, [], []
    for s in dict.fromkeys(map(str, sources)):
        if re.match(r"https?://", s):
            (web.append(s) if allowed(s, rules) else issues.append(issue("NOT_AUTHORIZED", s, "no permission is recorded for this address; it was not opened")))
            continue
        try: body = Path(s.removeprefix("file://")).read_bytes()
        except OSError as e: issues.append(issue("NOT_FOUND", s, f"the file could not be read ({type(e).__name__})")); continue
        k, bad = check_body(body, mimetypes.guess_type(s)[0], s)
        if bad: issues += bad
        else: got[s] = dict(url=s, final_url=s, status=None, kind=k, body=body, encoding=None)
    if web:
        g, i = asyncio.run(_fetch(web, rules, timeout, retries)); got.update(g); issues += i
        for u in web:                                              # nothing may vanish without a word
            if u not in g and not any(x["source_url"] == u for x in i): issues.append(issue("NO_RESULT", u, "the page was never answered"))
    for p in got.values(): p["sha256"] = hashlib.sha256(p["body"]).hexdigest()
    return got, issues
