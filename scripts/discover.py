#!/usr/bin/env python3
"""Discover *.unimplemented.fr projects and write projects.json.

Sources: Certificate Transparency logs (crt.sh, certspotter) + overrides.json.
Each host is probed over HTTPS; its <title>, description, og:image and favicon
are scraped. Hand-written fields in overrides.json always win.

Standard library only, so the GitHub Action needs no install step.
"""
from __future__ import annotations

import json
import re
import ssl
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

DOMAIN = "unimplemented.fr"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "projects.json"
OVERRIDES = ROOT / "overrides.json"
UA = "unimplemented-discover/1.0 (+https://github.com/RodolpheThienard/unimplemented)"
TIMEOUT = 15
# Hosts that are infrastructure, not projects.
DEFAULT_IGNORE = {DOMAIN, f"www.{DOMAIN}", f"mail.{DOMAIN}", f"autodiscover.{DOMAIN}"}


def get(url: str, accept: str = "*/*") -> tuple[int, str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as r:
        body = r.read(600_000).decode(r.headers.get_content_charset() or "utf-8", "replace")
        return r.status, r.geturl(), body


def from_crtsh() -> set[str]:
    _, _, body = get(f"https://crt.sh/?q=%25.{DOMAIN}&output=json", "application/json")
    names = set()
    for row in json.loads(body):
        for n in (row.get("name_value") or "").splitlines():
            names.add(n)
    return names


def from_certspotter() -> set[str]:
    url = (f"https://api.certspotter.com/v1/issuances?domain={DOMAIN}"
           "&include_subdomains=true&expand=dns_names")
    _, _, body = get(url, "application/json")
    return {n for row in json.loads(body) for n in row.get("dns_names", [])}


def clean(names: set[str]) -> set[str]:
    out = set()
    for n in names:
        n = n.strip().lower().lstrip("*.")
        if n.endswith("." + DOMAIN) and re.fullmatch(r"[a-z0-9.-]+", n):
            out.add(n)
    return out


class Meta(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.title, self._in_title = "", False
        self.meta: dict[str, str] = {}
        self.icon = ""

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key and "content" in a:
                self.meta.setdefault(key, a["content"].strip())
        elif tag == "link" and "icon" in a.get("rel", "").lower() and not self.icon:
            self.icon = a.get("href", "")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def probe(host: str) -> dict:
    info = {"host": host, "url": f"https://{host}/", "alive": False}
    try:
        status, final, body = get(info["url"], "text/html")
    except Exception as e:  # noqa: BLE001 — any failure means "down"
        info["error"] = type(e).__name__
        return info
    info["alive"] = status < 400
    p = Meta()
    try:
        p.feed(body)
    except Exception:  # noqa: BLE001
        pass
    m = p.meta
    title = (m.get("og:title") or p.title).strip()
    info["name"] = re.split(r"\s+[|—–-]\s+", title)[0].strip() or host.split(".")[0]
    info["description"] = m.get("og:description") or m.get("description") or ""
    if m.get("og:image"):
        info["image"] = urllib.parse.urljoin(final, m["og:image"])
    info["icon"] = urllib.parse.urljoin(final, p.icon or "/favicon.ico")
    if m.get("theme-color"):
        info["color"] = m["theme-color"]
    return info


def main() -> int:
    overrides = json.loads(OVERRIDES.read_text()) if OVERRIDES.exists() else {}
    ignore = DEFAULT_IGNORE | set(overrides.pop("_ignore", []))
    previous = json.loads(OUT.read_text()) if OUT.exists() else {"projects": []}

    hosts = {p["host"] for p in previous["projects"]}  # never lose a host on an API outage
    hosts |= {h for h in overrides if not h.startswith("_")}
    for source in (from_crtsh, from_certspotter):
        try:
            found = clean(source())
            print(f"{source.__name__}: {len(found)} hosts", file=sys.stderr)
            hosts |= found
        except Exception as e:  # noqa: BLE001
            print(f"{source.__name__} failed: {e}", file=sys.stderr)
    hosts -= ignore

    with ThreadPoolExecutor(8) as pool:
        probed = list(pool.map(probe, sorted(hosts)))

    old = {p["host"]: p for p in previous["projects"]}
    today = datetime.now(timezone.utc).date().isoformat()
    projects = []
    for info in probed:
        o = overrides.get(info["host"], {})
        if o.get("hidden"):
            continue
        prev = old.get(info["host"], {})
        seen_alive = info["alive"] or prev.get("seen_alive", False)
        # CT logs keep expired certs forever: skip hosts that have never answered
        # (dead subdomains), unless they are listed in overrides.json.
        if not seen_alive and info["host"] not in overrides:
            print(f"skip {info['host']}: never reachable", file=sys.stderr)
            continue
        entry = {**info, **o, "seen_alive": seen_alive}
        entry["first_seen"] = prev.get("first_seen", today)
        projects.append(entry)

    projects.sort(key=lambda p: (not p["alive"], p.get("order", 999), p["first_seen"], p["host"]))
    data = {"domain": DOMAIN, "projects": projects}
    # Only rewrite when content changed, so the Action doesn't commit every day.
    if {k: v for k, v in previous.items() if k != "updated"} != data:
        data["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        OUT.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        print(f"wrote {len(projects)} projects", file=sys.stderr)
    else:
        print("no change", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
