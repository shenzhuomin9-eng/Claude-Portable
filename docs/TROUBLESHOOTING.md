# 故障排查（Troubleshooting）

> 适用版本：开源版（Open Source Edition）。  
> 相关文档：[安装](INSTALL.md) · [FAQ](FAQ.md) · [架构](ARCHITECTURE.md) · [隐私](PRIVACY.md) · [安全](../SECURITY.md)

本文按现象给出排查顺序。先收集日志，再动手；不要在未备份工作空间时删除 `ext4.vhdx` 或执行 `wsl --unregister`。

## 1. 先收集信息

| 信息 | 位置 |
| --- | --- |
| 安装向导日志 | 向导底部「运行详情」；可展开后复制或保存 |
| 后台主管日志 | `%LOCALAPPDATA%\ClaudePortable\logs\<实例名>-host.log` |
| 显示/工作台日志 | `%LOCALAPPDATA%\ClaudePortable\logs\<实例名>-backend.log` |
| 专用浏览器日志 | WSL 内 `~/.local/run/claude-portable/browser.log` |
| 实例配置 | `<安装目录>\app\instances\` |

提交 Issue 前请删除代理 IP、端口、用户名、密码、访问令牌、机器名和个人目录。

## 2. 代理 TLS 校验失败或网络核心启动失败

现象：安装第 4 步报 `FlClash listener failed to start`、`TLS` 校验失败、连接超时；工作台「更新代理出口」报新出口不可达。

处理顺序：

1. 在代理服务商面板确认代理状态为「运行中」，套餐未过期。
2. 核对格式是否为 `IP:Port:User:Pass`，端口是否为 HTTP/HTTPS 入口，而不是 SOCKS5 或需要额外参数的入口。
3. 如果服务商要求 IP 白名单，把当前家庭公网 IP 加入白名单；家庭 IP 变化后要更新。
4. 用系统工具确认端口可达（不发送账号密码）：

```powershell
Test-NetConnection 203.0.113.10 -Port 8080
```

5. 回到向导或工作台重试 2–3 次。代理服务商的瞬时故障也会导致失败。
6. 工作台更新代理失败后，本项目不会自动恢复旧配置；重新填入可用代理，再点一次「更新代理出口」。

不要把代理密码粘贴到 Issue、聊天记录或截图中。

## 3. 端口被占用

现象：提示显示端口被占用，或工作台打不开、后台反复重启。

常见端口：显示 `18776`（范围 `18775..19775`），工作台 `19777`（范围 `19776..20775`）。

```powershell
Get-NetTCPConnection -LocalPort 18776 -ErrorAction SilentlyContinue |
  Select-Object LocalAddress,LocalPort,OwningProcess
Get-Process -Id <PID>
```

处理：

1. 关闭所有 Claude 窗口、工作台窗口和多余的远程页面。
2. 确认没有同时运行两份安装目录。
3. 只结束确认属于旧 Claude/Edge/Node 的残留进程；不确定的进程不要结束。
4. 重启电脑后重试。安装器会在范围内重新选择空闲端口，不要手工改 `app\instances\` 下的配置。

## 4. WSL 卡死或 `wsl --status` 无响应

现象：安装长时间停在第一步，`wsl --status` 卡住，或资源管理器打开 `\\wsl$` 无响应。

1. **优先重启电脑**。这是最安全、对数据影响最小的处理。
2. 不要执行 `wsl --unregister`，不要删除 `ext4.vhdx`，也不要执行 `wsl --shutdown`：后者会同时停止你机器上的其他 WSL 发行版。
3. 高级用户可在确认没有其他 WSL 任务运行时，以管理员身份执行：

```powershell
Restart-Service wslservice -Force
```

4. 本项目不包含需要管理员权限的修复工具；重启后重新运行安装向导即可，已写入的镜像和工作空间会保留。

## 5. 进度停在约 90%

90% 对应第 5 步「校验桌面运行组件并安装内置 Claude」。常见原因是内置 `.deb` 安装较慢、系统软件包依赖处理、apt 锁被其他任务占用，或杀毒软件拦截磁盘写入。

处理：

1. 不要关闭向导，也不要结束后台进程。
2. 展开「运行详情」，确认是否仍有新日志。
3. 等待 10–15 分钟；首次安装在该阶段停留几分钟是正常的。
4. 仍然没有进展时，保存日志，重启电脑，再运行向导重试。
5. 不要把安装目录放在网络盘、移动硬盘、OneDrive 同步目录或压缩盘；确认安装盘有 20 GB 以上空间。
6. 不要把安装目录加入实时扫描的排除项之外再反复重试；如果杀毒软件拦截，先把安装目录加入白名单再安装。

## 6. 显示首帧慢或窗口空白

1. 首次冷启动通常需要几十秒，网络核心、Xpra 和 Claude 首帧都可能耗时。
2. 确认同一时间只有一个查看器：关闭其他 Claude 窗口、浏览器标签页和远程页面。
3. 在工作台点「启动 Claude 窗口」重新打开；不要连续快速点击。
4. 等待 30–60 秒再判断是否黑屏。仍无画面时查看 `<实例名>-backend.log`，确认后台状态是否为「运行中」。
5. 如果工作台显示后台未运行，先点「启动后台」，再打开窗口。

## 7. 工作台打不开

1. 确认 `ClaudePortableBackend-<实例名>` 计划任务存在并在运行：

```powershell
Get-ScheduledTask -TaskName 'ClaudePortableBackend-*' |
  Select-Object TaskName,State
```

2. 检查工作台端口是否被占用（见第 3 节），确认没有旧工作台 Edge 窗口占用独立配置目录。
3. 查看 `%LOCALAPPDATA%\ClaudePortable\logs\<实例名>-host.log` 与 `<实例名>-backend.log`。
4. 需要手动启动主管时，在安装目录执行：

```powershell
& "D:\Claude-Portable\app\windows\ClaudePortableBackend.exe" --instance Claude-Portable
```

5. 不要手工修改 `app\instances\` 下的端口或令牌；需要重置时使用安装目录根的 `卸载工具.exe` 后重装。

## 8. 专用浏览器不出窗口

专用浏览器是 WSLg 中的 Firefox 原生窗口，不占用 Claude 显示端口。

1. 确认 Windows 11 与 WSL2 正常，`wsl --status` 不卡住。
2. 在工作台再点一次「打开专用浏览器」，首次启动可能需要几秒。
3. 查看 WSL 内 `~/.local/run/claude-portable/browser.log`；可通过 `\\wsl$\<实例名>\home\runner\.local\run\claude-portable\browser.log` 打开。
4. 如果日志提示显示环境未就绪，重启电脑后重试。
5. 远程桌面或非本地会话下 WSLg 可能不可用；请在本机登录会话中打开。

## 9. 更新按钮提示先退出 Claude

这是有意设计：更新会替换 Claude 程序文件，运行中更新可能损坏正在使用的文件。

1. 在 Claude 中保存工作，正常关闭窗口并等待进程退出。
2. 回到工作台点「更新 Claude 版本」；更新会离线重装内置 `18.35363.2`。
3. 更新完成后 Claude 不会自动启动，点「启动 Claude 窗口」即可。
4. 如果 Claude 无法正常退出，重启 Windows 后先更新，再打开 Claude 窗口；不要直接结束进程。

## 10. 卸载与数据保留

1. 先在 Claude 中保存并正常退出。
2. 打开安装目录根，双击 `卸载工具.exe`，勾选当前实例并确认。
3. 卸载会清理程序文件、`ext4.vhdx`、桌面快捷方式、登录自启动任务和专用 Edge 配置。
4. **工作空间默认保留**；不需要时手动删除。删除前请自行备份。
5. 运行日志可能保留在 `%LOCALAPPDATA%\ClaudePortable\logs\`，可手动删除。
6. 不要手工删除 `ext4.vhdx` 或执行 `wsl --unregister`，除非卸载工具失败且你已备份工作空间。
