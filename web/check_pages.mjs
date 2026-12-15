// Exercise the real WebHID guard. Loopback browser tests alone bypass the Pages path check.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

function guard(file) {
  const html = readFileSync(new URL(file, import.meta.url), 'utf8');
  const [, expression] = html.match(/const localPage=([^;]+);/);
  const allowed = new Function('window', 'location', 'return (' + expression + ')');
  return (url, secure = true, framed = false) => {
    const window = { isSecureContext: secure };
    window.top = framed ? {} : window;
    return allowed(window, new URL(url));
  };
}

const hosted = guard('../docs/index.html');
const offline = guard('esp32-rmk-dongle.html');
const localFile = 'file:///tmp/esp32-rmk-dongle.html';
assert(offline(localFile));
assert(!hosted(localFile));
const base = 'https://realhen.github.io/esp32-rmk-dongle/';
assert(hosted(base));
assert(hosted(base + 'index.html'));
assert(!hosted(base + 'other.html'));
assert(!hosted(base, false));
assert(!hosted(base, true, true));
assert(!hosted('https://example.org/esp32-rmk-dongle/'));
assert(!offline(base));
for (const path of ['other-project/', 'other-project/index.html', 'esp32-rmk-dongle/extra/']) {
  assert(!hosted('https://realhen.github.io/' + path));
}
assert(!hosted('https://realhen.github.io/'));
assert(!hosted('https://realhen.github.io/esp32-rmk-dongle-copy/'));
console.log('WebHID origin and route checks passed for both Pages paths and the offline file.');
