"""Check the rendered homepage in a browser with Playwright and Chromium installed.

Run python3 -B check_stars.py before and after publication. The default target
is the public site. Pass --preview to serve the built files inside Playwright.
"""
import argparse
import mimetypes
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
SITE = 'https://meglabit.org/'


def preview(route):
    url = urlsplit(route.request.url)
    name = url.path.lstrip('/') or 'index.html'
    if name in ('status', 'roadmap'):
        name += '.html'
    path = ROOT / name
    if url.hostname != 'meglabit.org' or path.resolve().parent != ROOT or not path.is_file():
        return route.abort()
    headers = {}
    if name == 'index.html':
        scripts, = [line.split('"')[1] for line in (ROOT/'nginx.conf').read_text().splitlines()
                    if line.startswith(' /index.html ')]
        headers['Content-Security-Policy'] = (
            "default-src 'none'; img-src 'self'; style-src 'self'; manifest-src 'self'; " + scripts)
    route.fulfill(path=path, headers=headers, content_type=mimetypes.guess_type(name)[0])


# Count actual transitions. An animation object can exist without a visible pulse.
SAMPLE = """async () => {
  const stars = [...document.querySelectorAll('.twinkles circle, .spark')];
  const counts = stars.map(() => 0), bright = stars.map(() => false);
  const until = performance.now() + 12000;
  do {
    stars.forEach((el, i) => {
      const a = Number(getComputedStyle(el).opacity);
      if (a >= .58) bright[i] = true;
      if (a <= .25 && bright[i]) {
        counts[i]++;
        bright[i] = false;
      }
    });
    if (counts.every(n => n >= 2)) break;
    await new Promise(resolve => setTimeout(resolve, 70));
  } while (performance.now() < until);
  return counts;
}"""


def check_coin(page, file, size):
    # The picture swap can finish after the CSS media query. Wait for the new
    # source to decode before changing the motion setting again.
    page.wait_for_function("""([file, size]) => {
      const coins = [...document.querySelectorAll('.scene picture img')];
      return coins.length === 1 && coins.every(img =>
        img.currentSrc.endsWith('/' + file) && img.complete && img.naturalWidth === size);
    }""", arg=[file, size])
    page.evaluate("Promise.all([...document.querySelectorAll('.scene picture img')].map(img=>img.decode()))")


def check(browser, width, local):
    mobile = width <= 760
    page = browser.new_page(viewport={'width': width, 'height': 900},
                            device_scale_factor=2 if mobile else 1,
                            is_mobile=mobile, has_touch=mobile,
                            reduced_motion='no-preference')
    page.set_default_timeout(8000)
    if local:
        page.route('**/*', preview)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: errors.append(m.text[:120]) if m.type == 'error' else None)
    page.on('requestfailed', lambda r: errors.append((urlsplit(r.url).path, r.failure)))
    page.on('response', lambda r: errors.append(r.status) if r.status >= 400 else None)
    response = page.goto(SITE)
    assert response.ok and response.body() == (ROOT/'index.html').read_bytes()
    page.locator('.progress.loaded').wait_for()
    page.locator('.scene.twinkling .light-field').wait_for()
    check_coin(page, 'meglabit-animated-v1.webp', 768)
    assert page.locator('.scene button,.scene [role=button],.scene .motion-control').count() == 0
    assert page.locator('.twinkles circle').count() == 337
    assert page.locator('.spark').count() == 8
    assert page.evaluate("""() => {
      const scene = document.querySelector('.scene');
      const sky = scene.querySelector('.light-field');
      return getComputedStyle(scene).backgroundSize.startsWith('0px 0px') &&
        getComputedStyle(sky).backgroundImage.includes('/ribbons-v1.svg') &&
        document.documentElement.scrollWidth <= innerWidth;
    }""")
    before = page.locator('.intro').bounding_box()
    counts = page.evaluate(SAMPLE)
    assert len(counts) == 345 and min(counts) >= 2, (width, [i for i,n in enumerate(counts) if n < 2])
    assert before == page.locator('.intro').bounding_box()
    page.evaluate("window.scrollTo({top:document.body.scrollHeight,behavior:'instant'})")
    page.wait_for_function("() => !document.querySelector('.twinkles').getAnimations({subtree:true}).length")
    page.evaluate("window.scrollTo({top:0,behavior:'instant'})")
    resumed = "() => document.querySelector('.twinkles').getAnimations({subtree:true}).length === 337"
    page.wait_for_function(resumed)
    page.emulate_media(reduced_motion='reduce')
    page.wait_for_function("() => !document.querySelector('.scene').getAnimations({subtree:true}).length")
    assert page.locator('.light-field').is_hidden()
    check_coin(page, 'coin-v3.webp', 1254)
    assert page.evaluate("""() => {
      const bg = getComputedStyle(document.querySelector('.scene'));
      return bg.backgroundImage.includes('/flow-v3.svg') && !bg.backgroundSize.startsWith('0px 0px');
    }""")
    page.emulate_media(reduced_motion='no-preference')
    check_coin(page, 'meglabit-animated-v1.webp', 768)
    page.wait_for_function(resumed)
    assert not errors, errors
    print('PASS', width, 'pixels, all', len(counts), 'stars completed at least', min(counts),
          'pulses, offscreen suspension, both coin images decoded, reduced motion and restart', flush=True)
    page.close()


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run with assertions enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        for width in (1366, 390, 761, 760, 320):
            check(browser, width, args.preview)
        browser.close()
