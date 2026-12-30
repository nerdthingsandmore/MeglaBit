"""Owned-page preview with the real page CSP, without exposing a file server."""
from pathlib import Path
import mimetypes
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
PAGES={'/':'index','/network':'network','/guide':'guide','/mining':'mining',
       '/status':'status','/roadmap':'roadmap','/testing':'testing','/developers':'developers'}


def handle(route):
    url=urlsplit(route.request.url)
    if url.hostname!='meglabit.org':
        return route.continue_()
    path=url.path
    if path in PAGES:
        name=PAGES[path]
        file=ROOT/(name+'.html')
        key='/roadmap' if name=='roadmap' else '/'+name+'.html'
        line,=[x for x in (ROOT/'nginx.conf').read_text().splitlines() if x.startswith(' '+key+' "script-src ')]
        scripts=line.split('"')[1]
        headers={'Content-Security-Policy':"default-src 'none'; img-src 'self'; manifest-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; "+scripts,
                 'Cache-Control':'no-cache, no-transform','X-Content-Type-Options':'nosniff'}
        return route.fulfill(path=file,headers=headers,content_type='text/html')
    if path=='/api/v1/release.json':
        return route.fulfill(path=ROOT/'release-api.json',headers={'Cache-Control':'no-store, no-transform',
            'Access-Control-Allow-Origin':'*','X-Content-Type-Options':'nosniff'},content_type='application/json')
    name=path.removeprefix('/')
    file=ROOT/name
    if (file.parent==ROOT and file.is_file() and file.suffix in ('.css','.js','.png','.webp','.svg','.ico','.jpg','.webmanifest')
            and name not in ('site-ui.js','network-motion.js','portal.css')):
        return route.fulfill(path=file,content_type=mimetypes.guess_type(name)[0] or 'application/octet-stream')
    return route.fulfill(status=404,body='Not found',content_type='text/plain')
