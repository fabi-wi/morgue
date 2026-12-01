#!/usr/bin/env python3
"""Builds dist/Morgue.html: the whole app in one file, fonts embedded."""
import base64
import pathlib

here = pathlib.Path(__file__).resolve().parent
root = here.parent
version = (root / "VERSION").read_text().strip()
fonts = ""
for weight in (400, 500):
    data = (here / "fonts" / f"ibm-plex-mono-latin-{weight}-normal.woff2").read_bytes()
    fonts += ('@font-face{font-family:"IBM Plex Mono";font-weight:%d;font-style:normal;'
              'src:url(data:font/woff2;base64,%s) format("woff2")}\n' % (weight, base64.b64encode(data).decode()))
html = (here / "app.html").read_text("utf-8").replace("/*FONTS*/", fonts).replace("__VERSION__", version)
out = root / "dist" / "Morgue.html"
out.parent.mkdir(exist_ok=True)
out.write_text(html, "utf-8")
print("built", out, "%d kB" % (len(html) // 1024))
