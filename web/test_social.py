from html.parser import HTMLParser
from pathlib import Path
import re,struct,unittest
from frame import OG_IMAGE,OG_WIDTH,OG_HEIGHT,social_metadata
ROOT=Path(__file__).resolve().parent
class Head(HTMLParser):
 def __init__(self,text):super().__init__();self.meta={};self.links=[];self.feed(text)
 def handle_starttag(self,tag,attrs):
  d=dict(attrs)
  if tag=='meta':
   key=d.get('property',d.get('name'))
   if key:self.meta.setdefault(key,[]).append(d.get('content'))
  if tag=='link':self.links.append(d)
class SocialTests(unittest.TestCase):
 def test_real_image_dimensions_and_supported_size(self):
  raw=(ROOT/OG_IMAGE).read_bytes();self.assertEqual(raw[:8],b'\x89PNG\r\n\x1a\n');self.assertEqual(struct.unpack('>II',raw[16:24]),(OG_WIDTH,OG_HEIGHT));self.assertLess(len(raw),5_000_000)
 def test_all_pages_have_one_complete_canonical_card(self):
  for name in ('index','testing','developers','guide','mining','network','status','roadmap'):
   h=Head((ROOT/(name+'.html')).read_text());url='https://meglabit.org/'+('' if name=='index' else name)
   for key in ('og:type','og:site_name','og:locale','og:title','og:description','og:url','og:image','og:image:secure_url','og:image:type','og:image:width','og:image:height','og:image:alt','twitter:card','twitter:url','twitter:title','twitter:description','twitter:image','twitter:image:alt'):
    self.assertEqual(len(h.meta.get(key,[])),1,(name,key))
   self.assertEqual(h.meta['og:url'],[url]);self.assertEqual(h.meta['twitter:url'],[url]);self.assertEqual(h.meta['og:image'],h.meta['twitter:image']);self.assertEqual(h.meta['og:image'],['https://meglabit.org/'+OG_IMAGE]);self.assertEqual(h.meta['twitter:card'],['summary_large_image']);self.assertIn({'rel':'canonical','href':url},h.links);self.assertNotIn('PRIVATE TESTING',h.meta['og:image:alt'][0])
 def test_metadata_text_is_escaped(self):
  data=social_metadata('index','https://meglabit.org/','Title "quoted" & <tag>','A description "quoted" <script>')
  self.assertNotIn('<script>',data);h=Head(data);self.assertEqual(h.meta['og:title'],['Title "quoted" & <tag>']);self.assertEqual(h.meta['twitter:description'],['A description "quoted" <script>'])
if __name__=='__main__':unittest.main()
