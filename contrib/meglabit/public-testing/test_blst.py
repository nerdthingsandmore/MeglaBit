import importlib.util,os
from pathlib import Path
import tempfile,unittest
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('pinned_blst',Path(__file__).with_name('blst.py'))
blst=importlib.util.module_from_spec(spec);spec.loader.exec_module(blst)
class SourceGuards(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
    def test_unverified_bytes_cannot_execute_build_or_create_output(self):
        source=self.root/'bad.tar.gz';source.write_bytes(b'unverified source');work=self.root/'build'
        with patch.object(blst.subprocess,'run') as command:
            with self.assertRaisesRegex(ValueError,'checksum mismatch'):blst.build(work,source)
            command.assert_not_called()
        self.assertFalse(work.exists())
    def test_symlink_archive_is_not_followed(self):
        source=self.root/'source';source.write_bytes(b'x');link=self.root/'link';link.symlink_to(source)
        with self.assertRaises(OSError):blst.build(self.root/'build',link)
        self.assertFalse((self.root/'build').exists())
    def test_fifo_archive_cannot_block_or_start_build(self):
        source=self.root/'pipe';os.mkfifo(source,0o600)
        with self.assertRaisesRegex(ValueError,'Invalid archive'):blst.build(self.root/'build',source)
        self.assertFalse((self.root/'build').exists())
    def test_existing_output_preserved(self):
        work=self.root/'keep';work.mkdir();marker=work/'marker';marker.write_text('keep')
        with self.assertRaisesRegex(ValueError,'new build directory'):blst.build(work)
        self.assertEqual(marker.read_text(),'keep')
if __name__=='__main__':unittest.main()
