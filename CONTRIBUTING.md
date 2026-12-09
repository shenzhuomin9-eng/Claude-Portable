# 贡献指南（Contributing）

> 相关文档：[安装](docs/INSTALL.md) · [FAQ](docs/FAQ.md) · [架构](docs/ARCHITECTURE.md) · [故障排查](docs/TROUBLESHOOTING.md) · [隐私](docs/PRIVACY.md) · [安全](SECURITY.md)

感谢参与 Claude-Portable。本文档说明开发环境、代码结构、提交前检查和 Issue / PR 规范。提交代码即表示你同意贡献按本项目的 MIT License 发布。

## 1. 开发环境

推荐配置：

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 11 x64 |
| PowerShell | Windows PowerShell 5.1 或 PowerShell 7+ |
| Python | 3.10+（3.11 / 3.12 推荐） |
| 测试框架 | pytest |
| Node.js | 20+（仓库运行时为 24.x） |
| .NET Framework | 4.x，包含 `csc.exe`，用于编译 Windows 启动器 |
| WSL2 | 集成测试与端到端测试需要 |
| Git | 任意近期版本 |

初始化：

```powershell
git clone https://github.com/shenzhuomin9-eng/Claude-Portable.git
cd Claude-Portable

python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -U pip pytest
```

说明：

- 单元测试主要使用 `unittest` 编写，pytest 可以直接发现并运行。
- 涉及 WSL、注册表、Edge 或 Windows 任务计划的测试，在非 Windows 或未配置 WSL2 的环境中会跳过或失败；请在 PR 中注明实际运行环境。
- 不要提交 `.venv/`、`node_modules/`、日志、实例清单或任何真实凭证。

## 2. 代码结构

```text
windows/        Windows 宿主机：安装向导、调度引擎、后台主管、卸载与修复工具
linux/          WSL2 实例内部：入口服务、网络、沙箱、显示与文件传输
display/        本地显示桥、控制台 API 与 Web 前端（Node.js）
runtime/        便携式 Node.js 运行时（发布物，不提交二进制）
tests/          Python 单元 / 集成 / 安全回归测试
docs/           架构、运维与发布说明
opensource/     公开发布用的许可证、安全、贡献与用户文档
artifacts/      预构建镜像与第三方安装包（大体积，不提交）
dist/           最终用户分发目录（不提交）
instances/      实例清单与运行配置（含本机信息，不提交）
```

修改代码时请遵循现有风格：

- Python：4 空格缩进，优先使用标准库，不引入不必要的第三方依赖。
- PowerShell：保持现有函数命名与错误处理方式，新增用户可见文案使用中文。
- JavaScript：与 `display/` 下现有文件风格一致，不引入构建步骤。
- C#：保持 `BackendHost.cs`、`SetupLauncher.cs` 等单文件、无外部依赖的编译方式。

架构或安全边界发生变化时，同步更新公开发布版架构文档 `opensource/docs/ARCHITECTURE.md`。

## 3. 提交前检查

### 3.1 运行测试

```powershell
python -m pytest tests -q
```

只运行相关测试：

```powershell
python -m pytest tests/test_proxy_policy.py -q
python -m pytest tests/test_security_regressions.py -q
```

如果测试依赖 WSL 或 Windows 专属组件，请在 PR 描述中写明哪些通过、哪些跳过、哪些因环境限制未运行。

### 3.2 PowerShell 语法检查

```powershell
$failed = $false
Get-ChildItem windows -Filter *.ps1 -Recurse | ForEach-Object {
    $tokens = $null
    $errors = $null
    [System.Management.Automation.Language.Parser]::ParseFile(
        $_.FullName, [ref]$tokens, [ref]$errors
    ) | Out-Null
    if ($errors) {
        $failed = $true
        $errors | ForEach-Object {
            Write-Error ("{0}: {1}" -f $_.Extent.File, $_.Message)
        }
    }
}
if ($failed) { exit 1 }
```

### 3.3 JavaScript 与 Python 语法检查

```powershell
node --check display/backend.js
node --check display/control_server.js
node --check display/local_server.js

python -m compileall -q linux tests
```

### 3.4 不要提交 secrets

提交前检查暂存区：

```powershell
git diff --cached
git status --short
```

确认没有：

- 真实代理地址、用户名、密码，或任何 `IP:Port:User:Pass` 形式的真实凭证；
- 访问密码、`accessToken`、`sessionKey`、本机访问令牌、`*.pem`、`*.key`、`.env*`；
- 任何内部部署配置或未公开的安全联系信息；
- `instances/`、`*.log`、`*.vhdx`、`artifacts/*.wsl`、`artifacts/*.deb`、`dist/`；
- 浏览器配置、Cookie、下载内容或用户工作空间文件。

文档示例统一使用 `IP:Port:User:Pass`、`192.0.2.1`、`example.com` 等保留地址或占位符。

### 3.5 其他检查

```powershell
git diff --check
```

- 不要提交生成文件、缓存或编译产物。
- 用户可见文案保持中文，避免在 GUI/日志中出现不必要的底层术语。
- 安全相关改动请在 PR 中说明威胁模型、攻击面和回归测试。
- 新增网络请求、文件写入或权限提升路径必须特别说明理由。

## 4. Issue 规范

提交 Issue 前先搜索是否已有相同问题。安装类问题请先阅读 [docs/INSTALL.md](docs/INSTALL.md) 与 [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) 的常见错误，账号/平台规则类问题请先阅读 [docs/FAQ.md](docs/FAQ.md)。

请提供：

1. 版本：Release 标签。
2. 环境：Windows 版本、WSL2 版本、是否已启用虚拟化。
3. 复现步骤：从双击哪个程序开始，填写了哪些非敏感配置。
4. 预期结果与实际结果。
5. 失败步骤编号（安装向导的 7 步中的哪一步）与错误提示。
6. 已脱敏的日志片段或截图。

请勿提供：

- 真实代理账号、密码、IP 或端口；
- 访问密码、令牌、机器名、会话凭据；
- 未脱敏的完整日志、浏览器配置目录或工作空间文件；
- 账号邮箱、验证码、聊天内容或个人信息。

安全问题不要开公开 Issue，请按 [SECURITY.md](SECURITY.md) 私密报告。

## 5. Pull Request 规范

- 一个 PR 只解决一个明确问题，避免混入无关格式化或重构。
- 标题简洁描述改动；描述中说明背景、方案、影响范围和测试结果。
- UI 改动请附截图（脱敏），并说明在 100% / 125% / 150% 缩放下的表现。
- 修改安装、网络、沙箱或卸载逻辑时，必须说明安全影响和回滚方式。
- 不要提交第三方二进制或安装包；第三方版本通过 `components.lock.json` 固定。
- 不要修改 `dist/` 下的发布物来“顺手修复”；源文件修改后由维护者重新构建。
- 维护者可能会要求拆分 PR、补充测试或调整用户可见文案。

## 6. 行为准则

- 保持专业、直接、基于事实的讨论。
- 不发布他人的凭证、日志、截图或个人信息。
- 不讨论规避平台风控、共享账号、盗版或违反服务条款的用法。
- 尊重不同经验水平的用户；安装文档面向非专业用户，请避免居高临下的表达。
