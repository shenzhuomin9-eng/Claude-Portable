import ast
import asyncio
import ntpath
import pathlib
import re
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load_functions(file, names, namespace):
    source = ast.parse((ROOT / file).read_text(encoding='utf-8-sig'))
    nodes = [node for node in source.body
             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), file, 'exec'), namespace)
    return namespace


class WorkspaceBoundaries(unittest.TestCase):
    def setUp(self):
        self.functions = load_functions('linux/entry.py', {'validate_workspace'}, {'ntpath': ntpath, 're': re})

    def test_rejects_roots_system_and_runtime(self):
        check = self.functions['validate_workspace']
        for path in ('C:\\', 'C:\\Windows\\Temp', 'C:\\Program Files\\Tool', 'C:\\Users\\someone',
                     'Z:\\Claude-Portable', 'Z:\\Claude-Portable\\app\\linux', 'Z:\\'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                check(path, 'Z:\\Claude-Portable')

    def test_accepts_default_and_external_workspace(self):
        check = self.functions['validate_workspace']
        for path in ('Z:\\Claude-Portable\\workspace', 'C:\\Users\\someone\\Documents\\Work'):
            self.assertEqual(check(path, 'Z:\\Claude-Portable'), path)

    def test_mount_failure_is_not_silenced(self):
        functions = load_functions('linux/entry.py', {'validate_workspace', 'setup_workspace'},
                                  {'ntpath': ntpath, 're': re, 'pathlib': mock.Mock(),
                                   'subprocess': mock.Mock()})
        functions['subprocess'].run.side_effect = [
            types.SimpleNamespace(returncode=1), types.SimpleNamespace(returncode=1)]
        with self.assertRaisesRegex(RuntimeError, 'workspace_mount_failed'):
            functions['setup_workspace']('Z:\\Claude-Portable\\workspace', 'Z:\\Claude-Portable')


class ProxyOwnership(unittest.IsolatedAsyncioTestCase):
    async def test_no_owned_listener_never_connects(self):
        namespace = {'json': mock.Mock(), 'pathlib': mock.Mock(),
                     'wait_proxy': mock.Mock(), 'asyncio': mock.Mock()}
        namespace['wait_proxy'].active_port.return_value = None
        namespace['json'].loads.return_value = {'controller': {'pid': 12, 'ticks': '34'}}
        function = load_functions('linux/proxy_relay.py', {'open_local_upstream'}, namespace)['open_local_upstream']
        with self.assertRaises(ConnectionRefusedError):
            await function([17991, 17990])
        namespace['asyncio'].open_connection.assert_not_called()

    async def test_ownership_change_closes_connection_without_fallback(self):
        writer = types.SimpleNamespace(close=mock.Mock(), wait_closed=mock.AsyncMock())
        connector = mock.AsyncMock(return_value=(object(), writer))
        namespace = {'json': mock.Mock(), 'pathlib': mock.Mock(),
                     'wait_proxy': mock.Mock(),
                     'asyncio': types.SimpleNamespace(open_connection=connector, wait_for=asyncio.wait_for)}
        namespace['wait_proxy'].active_port.side_effect = [17991, 17990]
        namespace['json'].loads.return_value = {'controller': {'pid': 12, 'ticks': '34'}}
        function = load_functions('linux/proxy_relay.py', {'open_local_upstream'}, namespace)['open_local_upstream']
        with self.assertRaises(ConnectionRefusedError):
            await function([17991, 17990])
        connector.assert_awaited_once_with('127.0.0.1', 17991)
        writer.close.assert_called_once()
