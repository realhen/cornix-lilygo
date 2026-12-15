"""Build a static configurator with no firmware-file input or external assets."""
import argparse
import base64
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Allow only the current and planned project routes during the repository rename.
BASES = ("/esp32-rmk-dongle/", "/cornix-lilygo/")


def build():
    html = (ROOT/"web/esp32-rmk-dongle.html").read_text()
    a = html.index('<details id="release"')
    b = html.index('</main>',a)
    html = html[:a]+html[b:]
    html = html[:html.index("// Offline release preflight.")]+"</script></body></html>\n"
    html = html.replace("a secure local page", "the official HTTPS configurator or localhost")
    paths = [base + page for base in BASES for page in ("", "index.html")]
    local = "location.protocol==='file:'||"
    if html.count(local) != 1:
        raise ValueError("Expected one local WebHID origin check")
    html = html.replace(local, f"(location.origin==='https://realhen.github.io'&&{paths!r}.includes(location.pathname))||")
    html = html.replace("Receiver dashboard</title>","Bluetooth configurator</title>")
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
