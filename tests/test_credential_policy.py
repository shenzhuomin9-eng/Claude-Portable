import pathlib
import sys
import threading
import types
import unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'linux'))
from input_backend import Backend


class CredentialPolicy(unittest.TestCase):
    def backend(self):
        backend = Backend.__new__(Backend)
        backend.active = None
        backend.stopping = threading.Event()
        backend.GLib = types.SimpleNamespace(Error=RuntimeError)
        backend.x = types.SimpleNamespace(focus=lambda: {'allowed': True, 'credential_dialog': True, 'xid': 1})
        backend.imports = types.SimpleNamespace(begin=lambda *_: self.fail('credential file import attempted'))
        backend.finish = lambda job, ok, error=None, **extra: setattr(job, 'result', (ok, error))
        return backend

    def test_copy_images_and_files_rejected_for_keyring(self):
        for action in ('copy_out', 'paste_png', 'paste_file', 'file_begin', 'file_chunk', 'file_end', 'file_cancel'):
            backend = self.backend()
            job = types.SimpleNamespace(request={'action': action}, cancelled=False)
            backend.dispatch(job)
            self.assertFalse(job.result[0], action)

    def test_user_text_uses_key_events_and_no_selection(self):
        backend = self.backend()
        calls = []
        backend.x.type_keyring_text = lambda text, expected: calls.append(len(text))
        job = types.SimpleNamespace(request={'action': 'commit_text', 'text': 'Synthetic-Only!'}, cancelled=False)
        backend.dispatch(job)
        self.assertTrue(job.result[0])
        self.assertEqual(calls, [15])
        self.assertNotIn('text', job.request)


if __name__ == '__main__':
    unittest.main()
