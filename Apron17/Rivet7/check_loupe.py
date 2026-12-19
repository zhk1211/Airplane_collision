"""Offline screenshot check of a compiled lab. Isolated ephemeral Chrome profile.
Run on macOS: python3 -B check_loupe.py. Writes two test screenshots in out/review/.
Does not attach to running browsers, access live sites or start 3-D rendering.
"""
from pathlib import Path
import tempfile,subprocess as sp
from PIL import Image
import numpy as np
from offline import ROOT,optical

def run():
    chrome=Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    page=ROOT/'Rivet7-Lab.html'
    if not chrome.is_file():raise FileNotFoundError('Local Chrome is required')
    optical()
    with tempfile.TemporaryDirectory(dir=ROOT/'out') as wd:
        for w,h in [(1280,930),(388,1110)]:
            dst=Path(wd)/'screen.png'
            # Some desktop Chrome builds impose a native minimum width of
            # 500 px. An iframe fixes the CSS viewport even in those builds.
            parent=Path(wd)/'test.html'
            parent.write_text('<!doctype html><style>*{margin:0;border:0}iframe{display:block}</style>'
                   f'<iframe width="{w}" height="{h}" src="{page.as_uri()}#optics"></iframe>')
            cmd=[str(chrome),'--headless','--user-data-dir='+wd+'/profile','--disable-background-networking',
               '--no-first-run','--no-default-browser-check','--disable-sync','--disable-extensions',
               '--disable-component-update','--disable-gpu','--disable-features=Translate',
               '--host-resolver-rules=MAP * ~NOTFOUND','--hide-scrollbars','--force-device-scale-factor=1',
               '--virtual-time-budget=5000',f'--window-size={max(800,w)},{h}','--screenshot='+str(dst),parent.as_uri()]
            sp.run(cmd,stdout=sp.PIPE,stderr=sp.PIPE,check=True,timeout=25)
            with Image.open(dst) as screenshot:
                im=screenshot.crop((0,0,w,h))
                pixels=np.array(im.convert('RGB'))
                if (im.size!=(w,h) or np.std(pixels)<20 or np.mean(pixels[:,w-5:])>40
                    or np.mean(abs(pixels[:,0].astype(float)-pixels[:,-1]))>5):
                    raise ValueError('Blank or cropped screenshot')
                target=ROOT/'out/review'/('loupe-'+str(w)+'.png')
                target.parent.mkdir(exist_ok=True,parents=True)
                im.save(target)
                print('Inspect',target.relative_to(ROOT),im.size)

if __name__=='__main__':run()
