from pathlib import Path
from importlib.util import spec_from_file_location,module_from_spec
import json
from playwright.sync_api import sync_playwright,expect

W=Path(__file__).resolve().parent;ROOT=Path(__file__).resolve().parents[1]
spec=spec_from_file_location('preview',W/'preview.py');preview=module_from_spec(spec);spec.loader.exec_module(preview)
results=[]
routes=('/', '/network','/guide','/mining','/status','/roadmap','/testing','/developers')
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    for width in (320,390,760,761,1024,1440):
        context=browser.new_context(viewport={'width':width,'height':950},permissions=['clipboard-read','clipboard-write'])
        context.route('https://meglabit.org/**',preview.handle)
        page=context.new_page();errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('console',lambda e:errors.append(e.text) if e.type=='error' else None)
        for route in routes:
            response=page.goto('https://meglabit.org'+route,wait_until='networkidle');assert response.ok
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,route)
            assert page.locator('h1').count()==1
            if route!='/':
                assert page.evaluate("performance.getEntriesByType('resource').every(x=>!x.name.includes('meglabit-animated-v1.webp'))"),(width,route)
            if route=='/':
                assert page.locator('#public-miners a[href="/mining"]').count()==1
                assert page.locator('#public-miners a[href="/mining#visual-guide"]').count()==1
            if route=='/mining':
                assert page.locator('#visual-guide figure').count()==2
                assert 'not a specific miner’s firmware or a live mining session' in page.locator('#visual-guide').inner_text()
                for img in page.locator('#visual-guide img').all():
                    img.scroll_into_view_if_needed()
                    page.wait_for_function('(src)=>{const i=document.querySelector(`img[src="${src}"]`);return i.complete&&i.naturalWidth===1280&&i.naturalHeight===900}',arg=img.get_attribute('src'))
                assert page.locator('#session-checklist').count()==1
                assert page.locator('#test-record').count()==1
            if route=='/testing':
                assert page.locator('.workflow>li').count()==8
                assert page.locator('#troubleshooting details').count()==5
                assert page.get_by_role('link',name='Sign in on GitHub',exact=True).get_attribute('href').startswith('https://github.com/login?return_to=')
                assert page.get_by_role('link',name='Create a GitHub account',exact=True).get_attribute('href')=='https://github.com/signup'
                button=page.locator('[data-copy-command="kit-check"]');button.click()
                expect(page.locator('#kit-check').locator('xpath=..').locator('[role=status]')).to_have_text('Command copied.')
                assert page.evaluate('navigator.clipboard.readText()')=='sha256sum -c TESTING_KIT_20261230_FINAL_SHA256SUMS'
                if width in (390,1440):page.screenshot(path=str(W/f'preview-testing-{width}.png'),full_page=True)
            if width<=1200:
                menu=page.locator('.mobile-menu');summary=menu.locator('summary')
                summary.focus();page.keyboard.press('Enter');assert menu.get_attribute('open') is not None
                assert menu.get_by_role('link',name='Developers',exact=True).is_visible()
                page.keyboard.press('Escape');assert menu.get_attribute('open') is None
                expect(summary).to_be_focused()
            if route=='/developers' and width in (390,1440):page.screenshot(path=str(W/f'preview-developers-{width}.png'),full_page=True)
        assert not errors,(width,errors)
        context.close();print('PASS eight pages, CSP, headings, layout, copy, account destinations and navigation at',width,flush=True)
    context=browser.new_context(java_script_enabled=False,viewport={'width':390,'height':900})
    context.route('https://meglabit.org/**',preview.handle);page=context.new_page()
    for route in ('/testing','/developers'):
        assert page.goto('https://meglabit.org'+route).ok
        assert page.locator('.command pre').first.is_visible()
        assert page.locator('[data-copy-command]:visible').count()==0
        page.locator('.mobile-menu summary').click();assert page.locator('.mobile-menu nav').is_visible()
    context.close();print('PASS no-script commands, links and native mobile navigation.',flush=True)
    context=browser.new_context(viewport={'width':390,'height':900},permissions=['clipboard-read','clipboard-write'])
    context.route('https://meglabit.org/**',preview.handle)
    context.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:()=>Promise.reject(new Error('unavailable'))}})")
    page=context.new_page();page.goto('https://meglabit.org/testing');page.locator('[data-copy-command="kit-check"]').click()
    expect(page.locator('#kit-check').locator('xpath=..').locator('[role=status]')).to_have_text('Copy unavailable. Select the command and copy it manually.')
    context.close();print('PASS blocked clipboard shows manual-copy fallback.',flush=True)
    for width in (390,1440):
        context=browser.new_context(bypass_csp=True,viewport={'width':width,'height':950})
        context.route('https://meglabit.org/**',preview.handle);page=context.new_page()
        for route in routes:
            page.goto('https://meglabit.org'+route,wait_until='networkidle');page.add_script_tag(path=str(W/'axe.min.js'))
            audit=page.evaluate("async()=>{const r=await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa','best-practice']}});return {violations:r.violations,incomplete:r.incomplete,passes:r.passes.length}}")
            results.append(dict(route=route,width=width,axe=audit))
            print('AXE',width,route,[(v['id'],v['impact'],len(v['nodes'])) for v in audit['violations']],flush=True)
        context.close()
    browser.close()
(W/'PREVIEW_BROWSER_AUDIT.json').write_text(json.dumps(results,indent=2)+'\n')
assert not any(x['axe']['violations'] for x in results),'Accessibility findings remain; inspect the saved report'
print('PASS axe scans for all eight owned pages at phone and desktop widths.')
