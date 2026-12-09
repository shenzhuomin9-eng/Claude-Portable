import base64
import ctypes
import json
import hashlib
import os
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == 'nt', 'Windows native argument and path checks')
class WindowsBoundaries(unittest.TestCase):
    def run_powershell(self, script):
        helper = str(ROOT / 'windows' / 'InstanceSafety.ps1').replace("'", "''")
        source = ("[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); $ErrorActionPreference='Stop'; "
                  ". '" + helper + "'; " + script)
        encoded = base64.b64encode(source.encode('utf-16le')).decode()
        executable = str(pathlib.Path(os.environ['SystemRoot']) /
                         'System32/WindowsPowerShell/v1.0/powershell.exe')
        result = subprocess.run([executable, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', encoded],
                                capture_output=True, text=True, encoding='utf-8', timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_builtin_hash_command_uses_current_host_module(self):
        result = self.run_powershell(
            "$stream=New-Object IO.MemoryStream(,[Text.Encoding]::UTF8.GetBytes('compatibility-test')); "
            "try{$hash=Get-FileHash -InputStream $stream -Algorithm SHA256}finally{$stream.Dispose()}; "
            "@{digest=$hash.Hash;module=(Get-Command Get-FileHash).Module.Path;home=$PSHOME}|ConvertTo-Json")
        self.assertEqual(result['digest'].lower(), hashlib.sha256(b'compatibility-test').hexdigest())
        self.assertTrue(result['module'].lower().startswith(result['home'].lower()))

    def test_native_quoting_round_trips(self):
        slash = chr(92)
        values = ['C:' + slash + 'Client Deliverables' + slash + 'app.js',
                  'C:' + slash + 'A B' + slash, '', 'a"b', 'plain']
        payload = base64.b64encode(json.dumps(values).encode()).decode()
        quoted = self.run_powershell(
            "$values=ConvertFrom-Json ([Text.Encoding]::UTF8.GetString("
            "[Convert]::FromBase64String('" + payload + "'))); "
            "$result=@($values | ForEach-Object {QuoteNativeArgument $_}); "
            "ConvertTo-Json -InputObject $result -Compress")
        self.assertEqual(len(quoted), len(values))
        shell = ctypes.WinDLL('shell32')
        shell.CommandLineToArgvW.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int)]
        shell.CommandLineToArgvW.restype = ctypes.POINTER(ctypes.c_wchar_p)
        kernel = ctypes.WinDLL('kernel32')
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        for original, escaped in zip(values, quoted):
            count = ctypes.c_int()
            arguments = shell.CommandLineToArgvW('program.exe ' + escaped, ctypes.byref(count))
            try:
                self.assertEqual(count.value, 2)
                self.assertEqual(arguments[1], original)
            finally:
                kernel.LocalFree(ctypes.cast(arguments, ctypes.c_void_p))

    def test_native_quoting_keeps_wsl_flags_unquoted(self):
        quoted = self.run_powershell(
            "$result=@('--terminate','--unregister','Claude-Portable-Test' | ForEach-Object {QuoteNativeArgument $_}); "
            "ConvertTo-Json -InputObject $result -Compress")
        self.assertEqual(quoted, ['--terminate', '--unregister', 'Claude-Portable-Test'])

    def test_workspace_boundary_rejects_unsafe_choices(self):
        script = (
            "$results=@(); "
            "foreach($path in @('C:/','C:/Windows/Temp','C:/PortableApp','C:/PortableApp/app/data')){"
            "try{$null=AssertWorkspaceDirectory ($path.Replace('/',[char]92)) ('C:/PortableApp'.Replace('/',[char]92));$results+=$false}"
            "catch{$results+=$true}}; "
            "ConvertTo-Json -InputObject $results -Compress")
        self.assertEqual(self.run_powershell(script), [True] * 4)

    def test_workspace_accepts_default_folder(self):
        result = self.run_powershell(
            "$path=AssertWorkspaceDirectory ('C:/PortableApp/workspace'.Replace('/',[char]92)) "
            "('C:/PortableApp'.Replace('/',[char]92)); ConvertTo-Json -InputObject $path")
        self.assertEqual(result.replace(chr(92), '/'), 'C:/PortableApp/workspace')
