# scraper.py
import re
import time
import threading
import queue as queue_mod
from collections import deque
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

import db

USER_AGENT = "ContactScraperBot/1.0 (local research tool)"
REQUEST_TIMEOUT = 10
POLITE_DELAY = 0.5  # seconds between requests to the same site

PRIORITY_KEYWORDS = ["contact", "about", "support", "reach", "team", "connect", "get-in-touch"]

EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_RE = re.compile(
    r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{2,4}\)?[-.\s]?\d{3,4}[-.\s]?\d{3,4}(?:[-.\s]?\d{2,4})?"
)

# Common false-positive sources to filter out of email matches
EMAIL_BLOCKLIST_SUBSTR = [
    "example.com", "sentry.io", "wixpress.com", "domain.com",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp",
]

_job_queue = queue_mod.Queue()
_worker_started = False


def normalize_phone(raw):
    digits = re.sub(r"\D", "", raw)
    return digits


def is_probably_real_phone(digits):
    return 7 <= len(digits) <= 15


def extract_contacts_from_html(html, page_url):
    soup = BeautifulSoup(html, "html.parser")
    found = []  # (type, value)

    # Most reliable signal: explicit mailto: / tel: links
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.lower().startswith("mailto:"):
            email = href[7:].split("?")[0].strip()
            if email:
                found.append(("email", email.lower()))
        elif href.lower().startswith("tel:"):
            phone = href[4:].strip()
            digits = normalize_phone(phone)
            if is_probably_real_phone(digits):
                found.append(("phone", phone))

    text = soup.get_text(" ", strip=True)

    for m in EMAIL_RE.finditer(text):
        email = m.group(0).lower()
        if any(bad in email for bad in EMAIL_BLOCKLIST_SUBSTR):
            continue
        found.append(("email", email))

    for m in PHONE_RE.finditer(text):
        raw = m.group(0)
        digits = normalize_phone(raw)
        if is_probably_real_phone(digits):
            found.append(("phone", raw.strip()))

    return found


def extract_internal_links(html, page_url, domain):
    soup = BeautifulSoup(html, "html.parser")
    links = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("mailto:") or href.startswith("tel:") or href.startswith("javascript:"):
            continue
        absolute = urljoin(page_url, href)
        parsed = urlparse(absolute)
        if parsed.netloc == domain and parsed.scheme in ("http", "https"):
            clean = parsed._replace(fragment="").geturl()
            links.add(clean)
    return links


def get_robots_parser(domain, scheme="https"):
    rp = RobotFileParser()
    try:
        rp.set_url(f"{scheme}://{domain}/robots.txt")
        rp.read()
    except Exception:
        pass  # if robots.txt can't be fetched, proceed without restriction
    return rp


def crawl_job(job_id):
    job = db.get_job(job_id)
    start_url = job["start_url"]
    domain = job["domain"]
    max_pages = job["max_pages"]

    db.update_job(job_id, status="running")
    db.append_log(job_id, f"=== Starting crawl of {domain} (max {max_pages} pages) ===")

    parsed_start = urlparse(start_url)
    robots = get_robots_parser(domain, parsed_start.scheme)

    visited = set()
    queue = deque([start_url])
    pages_crawled = 0
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    while queue and pages_crawled < max_pages:
        url = queue.popleft()
        if url in visited:
            continue
        visited.add(url)

        try:
            if not robots.can_fetch(USER_AGENT, url):
                db.append_log(job_id, f"  skip (robots.txt disallows): {url}")
                continue
        except Exception:
            pass

        try:
            resp = session.get(url, timeout=REQUEST_TIMEOUT)
            content_type = resp.headers.get("Content-Type", "")
            if resp.status_code != 200 or "text/html" not in content_type:
                db.append_log(job_id, f"  skip (status {resp.status_code}): {url}")
                continue
        except Exception as e:
            db.append_log(job_id, f"  failed to fetch {url}: {e}")
            continue

        pages_crawled += 1
        db.update_job(job_id, pages_crawled=pages_crawled)

        found = extract_contacts_from_html(resp.text, url)
        new_count = 0
        for type_, value in found:
            if db.add_contact(job_id, type_, value, url):
                new_count += 1

        db.append_log(job_id, f"[{pages_crawled}/{max_pages}] {url} — {new_count} new contact(s) found")

        links = extract_internal_links(resp.text, url, domain)
        new_links = [l for l in links if l not in visited]
        new_links.sort(key=lambda l: 0 if any(k in l.lower() for k in PRIORITY_KEYWORDS) else 1)
        for l in new_links:
            queue.append(l)

        time.sleep(POLITE_DELAY)

    contacts = db.get_contacts(job_id)
    emails = [c for c in contacts if c["type"] == "email"]
    phones = [c for c in contacts if c["type"] == "phone"]

    db.append_log(
        job_id,
        f"\n=== Finished: {pages_crawled} page(s) crawled — "
        f"{len(emails)} email(s), {len(phones)} phone(s) found ===",
    )
    db.update_job(job_id, status="done", completed_at=db.now_iso())


def _worker_loop():
    while True:
        job_id = _job_queue.get()
        try:
            crawl_job(job_id)
        except Exception as e:
            db.append_log(job_id, f"\n❌ Crawl failed with an unexpected error: {e}")
            db.update_job(job_id, status="failed", completed_at=db.now_iso())


def enqueue_job(job_id):
    _job_queue.put(job_id)


def start_workers(n=3):
    """Start n background worker threads — crawling is plain HTTP, so
    several jobs can safely run at once (unlike browser-automation tasks)."""
    global _worker_started
    if _worker_started:
        return
    _worker_started = True
    for _ in range(n):
        t = threading.Thread(target=_worker_loop, daemon=True)
        t.start()
