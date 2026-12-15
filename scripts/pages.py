"""Build a static configurator with no firmware-file input or external assets."""
import argparse
import base64
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/realhen/cornix-lilygo"
BASE = "/cornix-lilygo/"


def build():
    html = (ROOT/"web/Cornix-monitor.html").read_text()
    a = html.index('<section id="release"')
    b = html.index('<footer>',a)
    html = html[:a]+html[b:]
    html = html[:html.index("// Offline release preflight.")]+"</script></body></html>\n"
    html = html.replace("Local only · Only Bluetooth timing", "WebHID · Only Bluetooth timing")
    html = html.replace("The local file", "This page").replace("The page has no analytics, network requests or persistent storage.", "Device data stays in this tab. This page uses no analytics or external scripts.")
    html = html.replace("Open this file in desktop Chrome or Edge.", "Use desktop Chrome or Edge on this project’s GitHub Pages site.")
    html = html.replace("Only a top-level local file or secure loopback page can request the device.", "The browser asks for device permission for the realhen.github.io origin. Disconnect when finished. Use the offline dashboard if you prefer a local file.")
    html = html.replace("a secure local page", "the official HTTPS configurator or a local preview")
    html = html.replace("location.protocol==='file:'||",f"(location.origin==='https://realhen.github.io'&&['{BASE}','{BASE}index.html'].includes(location.pathname))||")
    html = html.replace("Receiver dashboard</title>","Bluetooth configurator</title>")
    html = html.replace('<p id="message"',f'''<div class="row help"><span>For the custom LilyGO receiver · Desktop Chrome or Edge</span><a href="{REPO}#getting-started" target="_blank" rel="noopener noreferrer">Setup guide ↗</a></div>
<p id="message"''')
    html = html.replace('</style>', '''.help{color:var(--muted);font-size:14px;margin-bottom:18px}
.help a{color:var(--mint);font-weight:600;text-decoration:none}
.help a:hover{text-decoration:underline}
</style>''')
    js = html.split("<script>")[1].split("</script>")[0]
    digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    html = html.replace("script-src 'unsafe-inline'",f"script-src 'sha256-{digest}'")
    if any(x in html for x in ('type="file"', "const filenames=", "fetch(", "XMLHttpRequest", "<script src=")):
        raise ValueError("Unexpected file or network access in the hosted build")
    return html


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    target = ROOT/"docs/index.html"
    if parser.parse_args().check:
        if target.read_text() != build():
            raise SystemExit("Run python3 scripts/pages.py to refresh docs/index.html")
    else:
        target.parent.mkdir(exist_ok=True)
        (target.parent/".nojekyll").touch()
        target.write_text(build())
