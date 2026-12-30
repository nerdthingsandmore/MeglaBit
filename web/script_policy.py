"""Derive exact Nginx script allowlists from the built pages and SRI bytes."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re


def write_script_policy(root):
    lines=['map $uri $megb_scripts {',' default "";']
    for name in ('index','network','testing','developers','status','guide','mining','roadmap'):
        html=(root/(name+'.html')).read_text()
        scripts=re.findall(r'<script defer src="/([^"/]+)" integrity="(sha256-[^"]+)"></script>',html)
        if not scripts or html.count('<script')!=len(scripts):
            raise ValueError('Every script needs an integrity record')
        hashes=[]
        for filename,pin in scripts:
            expected='sha256-'+b64encode(sha256((root/filename).read_bytes()).digest()).decode()
            if pin!=expected:
                raise ValueError('Script integrity differs from its bytes')
            hashes.append("'"+pin+"'")
        route='/roadmap' if name=='roadmap' else '/'+name+'.html'
        connect=' connect-src https://meglabit.org/roadmap;' if name=='index' else ''
        lines.append(' '+route+' "script-src '+' '.join(hashes)+';'+connect+'";')
    lines.append('}')
    config=root/'nginx.conf'
    text,count=re.subn(r'\Amap \$uri \$megb_scripts \{\n.*?\n\}', '\n'.join(lines),config.read_text(),count=1,flags=re.S)
    if count!=1:
        raise ValueError('Expected one script-policy map')
    config.write_text(text)
