import sys
import tempfile
import unittest
from pathlib import Path
from companion.shell.hover_art import resolve_hover_art, resolve_hover_art_list, MAX_FILE_BYTES

class HoverArtTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()  # Windows temp paths may use an 8.3 alias.
        self.roots = {name: self.base/name for name in ('library_root','private_root','item_root')}
        for root in self.roots.values(): root.mkdir()
        self.art = self.roots['library_root']/'static'/'25.png'
        self.art.parent.mkdir(); self.art.write_bytes(b'fixture')
        self.url = '/assets/library/static/25.png?v=7'
    def test_existing(self):
        self.assertEqual(resolve_hover_art(self.url, **self.roots), self.art)
    def test_remote_and_nonlocal(self):
        for url in ('https://x/assets/library/static/25.png','file:///tmp/x.png','//x/a.png','/assets/anything/25.png', '/assets/library/static/25.png#x'):
            self.assertIsNone(resolve_hover_art(url, **self.roots))
    def test_traversal(self):
        for s in ('..','%2e%2e','%5c','%00','%2e%2e%2fstatic'):
            self.assertIsNone(resolve_hover_art(f'/assets/library/static/{s}/25.png', **self.roots))
    def test_symlink_escape(self):
        outside=self.base/'outside.png'; outside.write_bytes(b'x')
        link=self.art.parent/'other.png'
        try: link.symlink_to(outside)
        except OSError: self.skipTest('symlinks unavailable')
        self.assertIsNone(resolve_hover_art('/assets/library/static/other.png',**self.roots))
    def test_missing_and_size(self):
        self.assertIsNone(resolve_hover_art('/assets/library/static/missing.png',**self.roots))
        self.art.write_bytes(b'x'*(MAX_FILE_BYTES+1))
        self.assertIsNone(resolve_hover_art(self.url,**self.roots))
    def test_bounded_and_dedup(self):
        self.assertEqual(resolve_hover_art_list([self.url]*8, **self.roots),[self.art])
        self.assertEqual(resolve_hover_art_list([None]*6+[self.url], **self.roots),[])
        self.assertEqual(resolve_hover_art_list(self.url, **self.roots),[])
    def test_private_and_items(self):
        p=self.roots['private_root']/'icons'/'sprite.png'; p.parent.mkdir(); p.write_bytes(b'x')
        i=self.roots['item_root']/'1.png'; i.write_bytes(b'x')
        self.assertEqual(resolve_hover_art('/assets/private/icons/sprite.png',**self.roots),p)
        self.assertEqual(resolve_hover_art('/assets/item-icons/1.png',**self.roots),i)

if __name__=='__main__': unittest.main()
