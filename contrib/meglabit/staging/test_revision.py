"""Negative checks for private test archive labels. No binaries are executed."""
from hashlib import sha256
from io import BytesIO
import stat
import tarfile
import unittest
import zipfile

from check_revision import PROGRAMS, read_files, verify


ROOT = 'meglabit-regtest-seed'
COMMIT = '4d151962eff291ae05d02713af23852eed4c6451'
LABEL = b'\0v29.2.0-4d151962eff2\0'
IMAGE = b'\x7fELF'+LABEL


def checksum(files):
    files['SHA256SUMS'] = b''.join(sha256(data).hexdigest().encode()+b'  '+name.encode()+b'\n'
                                   for name, data in sorted(files.items()) if name != 'SHA256SUMS')


def fixture(root=ROOT):
    files = {'SOURCE': (COMMIT+'\n').encode()}
    for name in PROGRAMS[root]:
        files[name] = b'MZ'+LABEL if name.endswith('.exe') else IMAGE
    checksum(files)
    return files


class Revision(unittest.TestCase):
    def test_windows_names(self):
        root = 'meglabit-regtest-win64'
        for extra in ['source', 'MEGLABITD.EXE', 'help.', 'doc/CON.txt', 'aux', 'COM1.bin', 'lpt9',
                      'SHA256SUMS/more', 'a'*256]:
            files = fixture(root)
            files[extra] = b'placeholder'
            checksum(files)
            stream = BytesIO()
            with zipfile.ZipFile(stream, 'w') as archive:
                for name, data in files.items():
                    archive.writestr(root+'/'+name, data)
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                package, contents = read_files(stream.getvalue())
                verify(package, contents, COMMIT)

    def test_conflicting_paths(self):
        for names in [('dir', 'dir/note'), ('dir/note', 'dir')]:
            stream = BytesIO()
            with tarfile.open(fileobj=stream, mode='w:gz') as archive:
                for name in names:
                    archive.addfile(tarfile.TarInfo(ROOT+'/'+name))
            with self.subTest(names=names), self.assertRaises(ValueError):
                read_files(stream.getvalue())

    def test_layouts(self):
        for root, programs in PROGRAMS.items():
            with self.subTest(root=root):
                self.assertEqual(verify(root, fixture(root), COMMIT), len(programs))

    def test_labels_after_recomputing_checksums(self):
        for label in (b'', b'4d1519', b'4d15196-dirty', b'e8c6d81', b'unk', b'4d15196', b'4d15196\0v29.2.0-e8c6d81'):
            with self.subTest(label=label):
                files = fixture()
                files['meglabitd'] = IMAGE.replace(COMMIT[:12].encode(), label)
                checksum(files)
                with self.assertRaises(ValueError):
                    verify(ROOT, files, COMMIT)

    def test_source(self):
        files = fixture()
        for rev in (COMMIT[:7], COMMIT[:-1]+'2', COMMIT.upper()):
            with self.subTest(rev=rev), self.assertRaises(ValueError):
                verify(ROOT, files, rev)

    def test_missing_extra_or_wrong_target(self):
        for name, data in [('meglabitd', None), ('extra', IMAGE), ('meglabit-cli', b'MZ'+LABEL)]:
            files = fixture()
            if data is None:
                del files[name]
            else:
                files[name] = data
            checksum(files)
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify(ROOT, files, COMMIT)

    def test_checksums(self):
        files = fixture()
        original = files['SHA256SUMS']
        for sums in (b'', original+original, original[:-5]):
            files['SHA256SUMS'] = sums
            with self.subTest(length=len(sums)), self.assertRaises(ValueError):
                verify(ROOT, files, COMMIT)
        files['SHA256SUMS'] = original
        files['meglabitd'] += b'X'
        with self.assertRaises(ValueError):
            verify(ROOT, files, COMMIT)

    def test_tar(self):
        for names, kind in [(['x', 'x'], tarfile.REGTYPE), (['../x'], tarfile.REGTYPE),
                            (['x'], tarfile.SYMTYPE), (['x'], tarfile.LNKTYPE)]:
            stream = BytesIO()
            with tarfile.open(fileobj=stream, mode='w:gz') as archive:
                for name in names:
                    entry = tarfile.TarInfo(ROOT+'/'+name)
                    entry.type = kind
                    archive.addfile(entry)
            with self.subTest(names=names, kind=kind), self.assertRaises(ValueError):
                read_files(stream.getvalue())

    def test_zip(self):
        stream = BytesIO()
        with zipfile.ZipFile(stream, 'w') as archive:
            member = zipfile.ZipInfo('meglabit-regtest-win64/meglabitd.exe')
            member.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(member, 'other')
        with self.assertRaises(ValueError):
            read_files(stream.getvalue())


if __name__ == '__main__':
    unittest.main()
