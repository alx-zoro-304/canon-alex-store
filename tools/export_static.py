# -*- coding: utf-8 -*-
"""Export public storefront pages as a static GitHub Pages mirror into docs/."""
import os
import re
import shutil
import sys

PROJECT = "/home/zoro/canon-alex-redesign"
PREFIX = "/canon-alex-store"
SITE = "https://alx-zoro-304.github.io" + PREFIX
sys.path.insert(0, PROJECT)
os.chdir(PROJECT)

# disposable copy of the dev DB so export never mutates the real one
tmp_db = "/tmp/opencode/static-export.db"
if os.path.exists(tmp_db):
    os.remove(tmp_db)
src_db = os.path.join(PROJECT, "data", "canon.db")
if os.path.exists(src_db):
    shutil.copy(src_db, tmp_db)

from canon import create_app  # noqa: E402

app = create_app({"DATABASE": tmp_db, "SECRET_KEY": "static-export", "SITE_URL": SITE})
client = app.test_client()

SKIP_PREFIXES = ("/admin", "/pay/", "/order/", "/checkout", "/cart/add", "/cart/update",
                 "/cart/remove", "/cart/coupon", "/api/", "/track?")

def clean_path(url: str) -> str | None:
    url = url.strip()
    if not url or url.startswith(("#", "http://", "https://", "//", "mailto:", "tel:", "javascript:")):
        return None
    path = url.split("#")[0].split("?")[0]
    if not path.startswith("/") or path.startswith("/static/"):
        return None
    if any(path.startswith(p) for p in SKIP_PREFIXES):
        return None
    if path in ("/sitemap.xml", "/robots.txt", "/favicon.ico"):
        return None
    return path if path == "/" else path.rstrip("/")

def rewrite(html: str) -> str:
    html = html.replace("http://127.0.0.1:5000", SITE)
    def attr_repl(m):
        attr, url = m.group(1), m.group(2)
        if url.startswith("//"):
            return m.group(0)
        path, sep, rest = url.partition("?")
        p, hashsep, frag = path.partition("#")
        if p in ("", "/"):
            new = PREFIX + "/"
        else:
            has_ext = "." in p.rstrip("/").rsplit("/", 1)[-1]
            new = PREFIX + p if (p.endswith("/") or has_ext) else PREFIX + p + "/"
        if sep:
            new += "?" + rest
        if hashsep:
            new += "#" + frag
        return f'{attr}="{new}"'
    html = re.sub(r'(href|src|action)="(/[^"]*)"', attr_repl, html)
    # JS API/base URLs embedded as "/..." string literals inside <script> config
    for pfx in ("/api/", "/cart", "/checkout", "/admin", "/product/", "/shop", "/search",
                "/track", "/finder", "/category/", "/offers", "/compare", "/wishlist"):
        html = html.replace(f'"{pfx}', f'"{PREFIX}{pfx}')
    return html

# crawl public GET pages starting from home
queue = ["/"]
seen = set()
pages = {}
while queue:
    path = queue.pop(0)
    if path in seen:
        continue
    seen.add(path)
    rv = client.get(path)
    if rv.status_code != 200:
        print("SKIP", rv.status_code, path)
        continue
    html = rv.get_data(as_text=True)
    pages[path] = html
    for url in re.findall(r'href="([^"]+)"', html):
        cp = clean_path(url)
        if cp and cp not in seen and cp not in queue:
            queue.append(cp)
    # also seed shop/category pages that home tabs may hide (hidden tab panels still render links)

print(f"crawled {len(pages)} pages")
for p in sorted(pages):
    print(" ", p)

out = os.path.join(PROJECT, "docs")
if os.path.isdir(out):
    shutil.rmtree(out)
os.makedirs(out, exist_ok=True)

for path, html in pages.items():
    dest = os.path.join(out, "index.html") if path == "/" else os.path.join(out, path.lstrip("/"), "index.html")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8") as f:
        f.write(rewrite(html))

# static assets (css/js/fonts/images) copied verbatim; CSS uses relative font urls
shutil.copytree(os.path.join(PROJECT, "canon", "static"), os.path.join(out, "static"))

# sitemap / robots (rewritten host)
for name in ("sitemap.xml", "robots.txt"):
    rv = client.get("/" + name)
    if rv.status_code == 200:
        txt = rv.get_data(as_text=True).replace("http://127.0.0.1:5000", SITE)
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(txt)

open(os.path.join(out, ".nojekyll"), "w").close()
print("docs written to", out)
