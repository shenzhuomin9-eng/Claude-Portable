import base64
import hashlib
import pathlib
import tempfile
import unittest
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'linux'))
from transfers import Transfers


class Tests(unittest.TestCase):
    def test_batch_collisions_and_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Transfers(tmp, reserve=0)
            names = []
            for _ in range(140):
                t = store.begin('test.txt', 3)
                store.chunk(t, 0, base64.b64encode(b'abc').decode())
                names.append(store.finish(t, hashlib.sha256(b'abc').hexdigest()))
            self.assertEqual(len(set(names)), 140)
            self.assertEqual(len(list(pathlib.Path(tmp).iterdir())), 140)

    def test_traversal_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Transfers(tmp, reserve=0)
            for name in ('../x', 'a/b', 'a\\b', 'C:x', '.', '\x00'):
                with self.assertRaises(ValueError): store.begin(name, 1)
            t = store.begin('test.txt', 3)
            with self.assertRaises(ValueError): store.chunk(t, 1, 'YWJj')
            store.chunk(t, 0, 'YWJj')
            with self.assertRaises(ValueError): store.finish(t, '0' * 64)
            store.cancel(t)
            self.assertEqual(list(pathlib.Path(tmp).iterdir()), [])

    def test_space_exhaustion(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Transfers(tmp, reserve=0)
            with self.assertRaises(ValueError): store.begin('x', 2 ** 62)


if __name__ == '__main__': unittest.main()
