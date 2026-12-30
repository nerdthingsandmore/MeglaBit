from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from verify_source import MANIFEST,verify


class SourceManifestTest(unittest.TestCase):
    def setUp(self):
        self.work=tempfile.TemporaryDirectory();self.addCleanup(self.work.cleanup)
        self.root=Path(self.work.name)
        (self.root/'sample').write_text('reviewed source\n')
        self.data={'sample':sha256((self.root/'sample').read_bytes()).hexdigest()}
        self.save()

    def save(self):
        (self.root/MANIFEST).write_text(json.dumps(self.data))

    def test_valid_and_modified_bytes(self):
        self.assertEqual(verify(self.root),1)
        (self.root/'sample').write_text('changed source\n')
        with self.assertRaises(ValueError):verify(self.root)

    def test_traversal_and_duplicate_records(self):
        self.data={'../sample':'0'*64};self.save()
        with self.assertRaises(ValueError):verify(self.root)
        (self.root/MANIFEST).write_text('{"sample":"'+'0'*64+'","sample":"'+'0'*64+'"}')
        with self.assertRaises(ValueError):verify(self.root)

    def test_symlink_and_missing_file(self):
        (self.root/'sample').unlink()
        with self.assertRaises(ValueError):verify(self.root)
        (self.root/'other').write_text('reviewed source\n')
        (self.root/'sample').symlink_to(self.root/'other')
        with self.assertRaises(ValueError):verify(self.root)

    def test_git_index_coverage(self):
        subprocess.run(['git','init','-q',str(self.root)],check=True)
        subprocess.run(['git','-C',str(self.root),'add','sample',MANIFEST],check=True)
        self.assertEqual(verify(self.root),1)
        (self.root/'extra').write_text('another source file\n')
        subprocess.run(['git','-C',str(self.root),'add','extra'],check=True)
        with self.assertRaises(ValueError):verify(self.root)


if __name__=='__main__':
    unittest.main()
