from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class InstallerWiring(unittest.TestCase):
    def test_application_installer_reads_published_nonsecret_topology(self):
        network = (ROOT / 'linux' / 'network.py').read_text(encoding='utf-8')
        installer = (ROOT / 'windows' / 'InstallApplications.ps1').read_text(encoding='utf-8')
        self.assertIn("public = pathlib.Path('/etc/claude-portable')", network)
        self.assertIn("target = public / 'network.json'", network)
        self.assertIn('/etc/claude-portable/network.json', installer)
        self.assertNotIn('/var/lib/claude-portable/network.json', installer)

    def test_wizard_wires_one_click_deploy_with_install_directory(self):
        wizard = (ROOT / 'windows' / 'Wizard.ps1').read_text(encoding='utf-8')
        self.assertIn("-Command deploy", wizard)
        self.assertIn("-InstallDirectory", wizard)
        self.assertIn("-Edition friend", wizard)
        self.assertIn("QuickPath", wizard)

    def test_sandbox_probe_is_kept_with_installer_source(self):
        runner = (ROOT / 'windows' / 'Runner.ps1').read_text(encoding='utf-8')
        self.assertIn("$probe=Join-Path (Join-Path $Project 'windows') $lock.interopProbe.file", runner)
        self.assertTrue((ROOT / 'windows' / 'InteropProbe.cs').is_file())


if __name__ == '__main__':
    unittest.main()
