from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'dist' / 'Claude-Portable'

# 用户可见入口：安装目录根部必须存在（无密钥版不交付管理员修复工具）
ENTRY_EXECUTABLES = ('卸载工具.exe',)
ENTRY_SCRIPT = '一键修复卡死服务(右键管理员运行).bat'
# 卸载引擎脚本：安装后位于 <安装目录>/app/windows/
REMOVAL_SCRIPTS = ('Uninstall.ps1', 'UninstallCore.ps1', 'UninstallJob.ps1')


class UninstallEntryPackaging(unittest.TestCase):
    """卸载与故障修复入口必须随安装包交付，并在安装后被复制到安装目录。"""

    def test_launcher_sources_exist(self):
        self.assertTrue((ROOT / 'windows' / 'UninstallLauncher.cs').is_file())
        self.assertTrue((ROOT / 'windows' / 'FixWsl.cs').is_file())
        self.assertTrue((ROOT / 'windows' / 'FixWsl.manifest').is_file())

    def test_removal_engine_scripts_exist(self):
        for name in REMOVAL_SCRIPTS:
            with self.subTest(script=name):
                self.assertTrue((ROOT / 'windows' / name).is_file())

    @unittest.skipUnless(PACKAGE.is_dir(), 'packaged distribution is not built')
    def test_distribution_ships_entry_executables(self):
        for name in ENTRY_EXECUTABLES:
            with self.subTest(entry=name):
                path = PACKAGE / name
                self.assertTrue(path.is_file(), 'missing from dist: ' + name)
                self.assertGreater(path.stat().st_size, 0, 'empty entry executable: ' + name)

    @unittest.skipUnless(PACKAGE.is_dir(), 'packaged distribution is not built')
    def test_distribution_omits_admin_repair_entry(self):
        path = PACKAGE / ENTRY_SCRIPT
        self.assertFalse(path.exists(),
                         'no-key edition must not ship an admin-only repair entry: ' + ENTRY_SCRIPT)

    @unittest.skipUnless(PACKAGE.is_dir(), 'packaged distribution is not built')
    def test_distribution_ships_removal_engine_scripts(self):
        for name in REMOVAL_SCRIPTS:
            with self.subTest(script=name):
                self.assertTrue((PACKAGE / 'windows' / name).is_file(),
                                'missing from dist/windows: ' + name)

    def test_register_instance_copies_removal_scripts_into_runtime(self):
        source = (ROOT / 'windows' / 'RegisterInstance.ps1').read_text(encoding='utf-8-sig')
        for name in REMOVAL_SCRIPTS:
            with self.subTest(script=name):
                self.assertIn(name, source,
                              'RegisterInstance must deploy ' + name + ' into app/windows')
        self.assertIn('$appWindows', source)

    def test_register_instance_copies_entries_into_install_root(self):
        source = (ROOT / 'windows' / 'RegisterInstance.ps1').read_text(encoding='utf-8-sig')
        for name in ENTRY_EXECUTABLES:
            with self.subTest(entry=name):
                self.assertIn(name, source,
                              'RegisterInstance must deploy ' + name + ' to the install root')
        self.assertIn('$installDir', source)

    def test_uninstall_launcher_supports_installed_layout(self):
        """安装后脚本位于 app/windows/，启动器必须回退到该路径。"""
        source = (ROOT / 'windows' / 'UninstallLauncher.cs').read_text(encoding='utf-8-sig')
        # 第一级：安装包/源码目录布局
        self.assertIn('Path.Combine(root,"windows","Uninstall.ps1")', source)
        # 第二级：安装后真实布局
        self.assertIn('Path.Combine(root,"app","windows","Uninstall.ps1")', source)

    def test_removal_engine_deletes_install_root_entry(self):
        """卸载完成后安装目录根部的卸载工具应被清理。"""
        source = (ROOT / 'windows' / 'UninstallCore.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('卸载工具.exe', source)
        self.assertIn('$current.Directory', source)

    def test_entry_executables_are_gui_subsystem(self):
        """用户可见入口必须是 GUI 子系统，避免弹出黑色控制台窗口。"""
        for name in ENTRY_EXECUTABLES:
            with self.subTest(entry=name):
                path = ROOT / name
                if not path.is_file():
                    self.skipTest('entry executable not built: ' + name)
                data = path.read_bytes()
                pe_offset = int.from_bytes(data[0x3C:0x40], 'little')
                subsystem = int.from_bytes(data[pe_offset + 0x5C:pe_offset + 0x5E], 'little')
                self.assertEqual(subsystem, 2, name + ' must be a GUI (winexe) binary')


class UserFacingRedLines(unittest.TestCase):
    """红线 2：面向用户的界面文案不得出现底层专有术语。"""

    LOW_LEVEL_TERMS = ('WSL', 'Linux', 'Ubuntu', 'Bubblewrap', 'bwrap',
                       'FlClash', 'Sing-box', 'Xpra', 'VcXsrv', 'Drift')

    def _user_visible_strings(self, source):
        """只取 MessageBox 的用户可见文案，跳过命令行参数。"""
        blocks = []
        start = 0
        marker = 'MessageBox.Show('
        while True:
            index = source.find(marker, start)
            if index < 0:
                break
            end = source.find(');', index)
            blocks.append(source[index:end if end > 0 else len(source)])
            start = index + len(marker)
        return blocks

    def test_repair_launcher_messages_avoid_low_level_terms(self):
        source = (ROOT / 'windows' / 'FixWsl.cs').read_text(encoding='utf-8-sig')
        blocks = self._user_visible_strings(source)
        self.assertTrue(blocks, 'expected user-visible messages in FixWsl.cs')
        for block in blocks:
            for term in self.LOW_LEVEL_TERMS:
                with self.subTest(term=term):
                    self.assertNotIn(term, block,
                                     'low-level term in user-visible message: ' + term)

    def test_repair_launcher_reports_failure_honestly(self):
        """修复失败必须如实报告，不能无条件宣称成功。"""
        source = (ROOT / 'windows' / 'FixWsl.cs').read_text(encoding='utf-8-sig')
        self.assertIn('WaitForExit', source)
        self.assertIn('ExitCode', source)
        self.assertIn('修复未完成', source)


if __name__ == '__main__':
    unittest.main()
