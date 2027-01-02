#!/usr/bin/env python3
"""Link QA for the live pmoves.ai site: pages, assets, sitemap, calendar destinations."""
import re
import ssl
import sys
import urllib.parse
import urllib.request
import urllib.error

BASE = "https://pmoves.ai"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 PMOVES-linkcheck/1.0"}
CTX = ssl.create_default_context()
START_PAGES = ["/", "/chit-tour/", "/persona/", "/hyperdim/", "/stage/", "/embeds/beats-constellation/", "/chit-demo/", "/sitemap.xml"]
CALENDAR_TARGETS = ["https://persona.pmoves.ai/", "https://www.pmoves.ai/"]


def fetch(url, timeout=20, head=False):
    method = "HEAD" if head else "GET"
    req = urllib.request.Request(url, headers=UA, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""
    except Exception as e:
        return None, str(e).encode()


def main():
    links = set()
    print("=== LIVE PAGES ===", flush=True)
    for p in START_PAGES:
        u = BASE + p
        st, body = fetch(u)
        print(f"{st} {len(body):>8}  {u}", flush=True)
        if st == 200 and body:
            text = body.decode("utf-8", "ignore")
            for m in re.finditer(r'(?:href|src)=[\'\"]([^\'\"#]+)[\'\"]', text):
                h = m.group(1).strip()
                if h.startswith(("mailto:", "javascript:", "data:")):
                    continue
                links.add(urllib.parse.urljoin(u, h))
        if p == "/sitemap.xml" and st == 200:
            for m in re.finditer(r"<loc>([^<]+)</loc>", body.decode("utf-8", "ignore")):
                links.add(m.group(1).strip())

    links.update(CALENDAR_TARGETS)
    internal = sorted(u for u in links if "pmoves.ai" in u)
    external = sorted(u for u in links if "pmoves.ai" not in u)

    print(f"\n=== INTERNAL ({len(internal)}) ===", flush=True)
    broken = []
    for u in internal:
        st, body = fetch(u, timeout=15)
        tag = "OK" if st == 200 else "BROKEN" if isinstance(st, int) else "UNREACHABLE"
        if st != 200:
            broken.append((st, u))
        print(f"{st} {len(body):>8}  {u}  {tag}", flush=True)

    print(f"\n=== EXTERNAL ({len(external)}) ===", flush=True)
    soft_blocked = []
    for u in external:
        st, _ = fetch(u, timeout=8, head=True)
        if st is None or st in (403, 405, 429, 999):
            st, _ = fetch(u, timeout=8)
        note = ""
        if isinstance(st, int) and st in (403, 429, 999):
            note = "  (bot-blocked? verify in browser)"
            soft_blocked.append((u, st))
        elif st is None or st >= 400:
            note = "  <-- CHECK"
        print(f"{st}  {u}{note}", flush=True)

    print("\n=== SUMMARY ===", flush=True)
    print(f"internal links: {len(internal)} | external: {len(external)}")
    print("broken internal:", broken if broken else "NONE")
    print("externals to browser-verify:", soft_blocked if soft_blocked else "NONE")


if __name__ == "__main__":
    main()
