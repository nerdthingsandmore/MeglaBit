import importlib.util
from io import BytesIO
from pathlib import Path
import tarfile
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('pinned_libevent',Path(__file__).with_name('libevent.py'))
libevent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(libevent)


class SourceGuards(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def archive(self, name, kind=tarfile.REGTYPE):
        raw = BytesIO()
        with tarfile.open(fileobj=raw,mode='w:gz') as archive:
            entry = tarfile.TarInfo(name)
            entry.type = kind
            entry.linkname = '/tmp/meglabit-must-not-write'
            entry.size = 1 if kind == tarfile.REGTYPE else 0
            archive.addfile(entry,BytesIO(b'x') if entry.size else None)
        return raw.getvalue()

    def test_checksum_before_build(self):
        path = self.root/'source.tar.gz'
        path.write_bytes(b'unverified source')
        with self.assertRaisesRegex(ValueError,'checksum mismatch'):
            libevent.archive_bytes(path)

    def test_symlink_input(self):
        path = self.root/'source.tar.gz'
        path.symlink_to('/dev/null')
        with self.assertRaises(OSError): libevent.archive_bytes(path)

    def test_traversal(self):
        with self.assertRaisesRegex(ValueError,'source path'):
            libevent.extract(self.archive('libevent-2.1.13-stable/../../escape'),self.root)
        self.assertFalse((self.root/'escape').exists())

    def test_link_member(self):
        with self.assertRaisesRegex(ValueError,'source entry'):
            libevent.extract(self.archive('libevent-2.1.13-stable/link',tarfile.SYMTYPE),self.root)

    def test_other_archive_root(self):
        with self.assertRaisesRegex(ValueError,'source path'):
            libevent.extract(self.archive('unapproved-version/source.c'),self.root)

    def test_existing_work_preserved(self):
        directory = self.root/'keep'
        directory.mkdir()
        marker = directory/'existing.txt'
        marker.write_text('keep')
        with self.assertRaisesRegex(ValueError,'new libevent build directory'):
            libevent.build(directory)
        self.assertEqual(marker.read_text(),'keep')


if __name__ == '__main__': unittest.main()
