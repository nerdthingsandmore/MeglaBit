"""Fetch the pinned axe-core test engine; never served to visitors."""
from pathlib import Path
from hashlib import sha512
import base64,io,tarfile,urllib.request
ROOT=Path(__file__).resolve().parent
URL='https://registry.npmjs.org/axe-core/-/axe-core-4.14.1.tgz'
INTEGRITY='sha512-FHfa+lmNjQZfJz1q8wKqIDwC6DExcHt/pkjNQb09a3NPjCKg2rhu5qb2S4r76ASyFNNtuFooJpZe37OgudVGtQ=='
with urllib.request.urlopen(URL,timeout=30) as response:body=response.read()
assert 'sha512-'+base64.b64encode(sha512(body).digest()).decode()==INTEGRITY
with tarfile.open(fileobj=io.BytesIO(body),mode='r:gz') as archive:
    (ROOT/'axe.min.js').write_bytes(archive.extractfile('package/axe.min.js').read())
    (ROOT/'axe.LICENSE').write_bytes(archive.extractfile('package/LICENSE').read())
print('Pinned axe-core integrity and license verified.')
