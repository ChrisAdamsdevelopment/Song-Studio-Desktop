"""Run against render_copy.py in a disposable Chromium profile."""
import shutil
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=shutil.which('chromium'))
    for name in ('style','new'):
        for size,w,h in [('desktop',1280,800),('phone',390,844)]:
            context=browser.new_context(viewport=dict(width=w,height=h),is_mobile=size=='phone',
                                        has_touch=size=='phone',permissions=['clipboard-read','clipboard-write'])
            page=context.new_page()
            page.set_default_timeout(4000)
            page.on('pageerror',lambda e: print(str(e)))
            page.goto('http://127.0.0.1:8361/?'+name+'-'+size)
            frame=page.frame_locator('iframe')
            if name=='style':
                button=frame.get_by_role('button',name='Copy exclusions')
                button.click()
                frame.get_by_text('Exclude copied',exact=True).wait_for()
                target=frame.get_by_placeholder('Paste to verify')
                target.click()
                target.press('Control+v')
                frame.locator('#notice').get_by_text('Recorded',exact=False).or_(frame.get_by_text('Recorded: clipboard-roundtrip')).first.wait_for()
            else:
                frame.get_by_label("What's the idea?").fill('A quiet train ride')
                frame.locator('select').select_option('style')
                frame.get_by_role('button',name='Create song').click()
                frame.get_by_text('Recorded: empty-style-route').wait_for()
            page.screenshot(path=name+'-'+size+'.png')
            print(name,size,'ok')
            context.close()
    browser.close()
