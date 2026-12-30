"""Firefox and WebKit checks on the owned static preview; no live accounts."""
from importlib.util import spec_from_file_location,module_from_spec
from pathlib import Path
import re
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
spec=spec_from_file_location('preview',ROOT/'tests/preview.py')
preview=module_from_spec(spec);spec.loader.exec_module(preview)
ROUTES=('/', '/network','/testing','/developers','/guide','/mining','/status','/roadmap')


with sync_playwright() as p:
    for engine in ('firefox','webkit'):
        browser=getattr(p,engine).launch(headless=True)
        for width in (320,390,1440):
            context=browser.new_context(viewport={'width':width,'height':950},reduced_motion='no-preference')
            context.route('https://meglabit.org/**',preview.handle)
            page=context.new_page();errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('console',lambda e:errors.append(e.text) if e.type=='error' else None)
            for route in ROUTES:
                assert page.goto('https://meglabit.org'+route,wait_until='networkidle').ok
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(engine,width,route)
                assert page.locator('h1').count()==1
                if route=='/mining':
                    for img in page.locator('#visual-guide img').all():
                        img.scroll_into_view_if_needed()
                        page.wait_for_function('(src)=>{const i=document.querySelector(`img[src="${src}"]`);return i.complete&&i.naturalWidth===1280&&i.naturalHeight===900}',arg=img.get_attribute('src'))
                if route=='/testing':
                    assert page.get_by_role('link',name='Create a GitHub account',exact=True).get_attribute('href')=='https://github.com/signup'
                if width<=1200:
                    summary=page.locator('.mobile-menu summary');summary.focus();page.keyboard.press('Enter')
                    assert page.locator('.mobile-menu').get_attribute('open') is not None
                    page.keyboard.press('Escape');expect(summary).to_be_focused()
                    assert page.locator('.mobile-menu').get_attribute('open') is None
            # The skip link must move actual keyboard focus to content.
            page.goto('https://meglabit.org/testing',wait_until='networkidle')
            page.keyboard.press('Tab');expect(page.locator('.skip')).to_be_focused()
            page.keyboard.press('Enter');expect(page.locator('#content')).to_be_focused()
            # Reduced motion changes the animated coin to the static source
            # and removes the map's animation class.
            page.goto('https://meglabit.org/network',wait_until='networkidle')
            plane=page.locator('.regional-map-plane');plane.scroll_into_view_if_needed()
            expect(plane).to_have_class(re.compile(r'\bmap-pulsing\b'))
            page.emulate_media(reduced_motion='reduce')
            expect(plane).not_to_have_class(re.compile(r'\bmap-pulsing\b'))
            page.goto('https://meglabit.org/',wait_until='networkidle')
            page.wait_for_function("document.querySelector('.scene picture img').currentSrc.endsWith('/coin-v3.webp')")
            assert page.locator('.light-field').is_hidden()
            assert not errors,(engine,width,errors)
            context.close()
            print('PASS',engine,width,'eight routes, keyboard focus, mobile menu and reduced motion.',flush=True)
        browser.close()
