# 架构说明（Architecture）

> 适用版本：开源版（Open Source Edition），内置 Claude Desktop `18.35363.2`。  
> 本文面向维护者与贡献者，说明各层职责、显示与控制链路、网络边界、工作空间、启动就绪判定和更新流程。  
> 相关文档：[安装](INSTALL.md) · [FAQ](FAQ.md) · [故障排查](TROUBLESHOOTING.md) · [隐私](PRIVACY.md) · [安全](../SECURITY.md)

![Claude-Portable 四层架构](images/architecture.svg)

图：`docs/images/architecture.svg`，展示 Windows 宿主、本地显示桥、WSL2 运行环境与固定住宅出口之间的关系。

## 1. 范围与边界

Claude-Portable 把 Claude Desktop 放进一个独立的 WSL2 发行版，再在该发行版内使用私有网络命名空间和 bwrap 沙箱运行。Windows 侧只负责启动、显示、输入桥接和本机工作台，不把 Claude 作为 Windows 进程运行。本文描述开源版的实际结构；项目不包含项目账号系统或后端服务。

## 2. 分层总览

| 层 | 主要组件 | 职责 | 关键边界 |
| --- | --- | --- | --- |
| Windows 宿主 | Edge 独立窗口、工作台、后台主管、计划任务 | 显示窗口、控制入口、进程守护、快捷方式 | 只通过 `127.0.0.1` 访问本机端口 |
| 本地显示桥 | `display/backend.js`、`local_server.js`、`control_server.js` | HTTP/WebSocket 桥接、固定控制 API、日志 | 显示桥与控制台默认只绑回环 |
| WSL2 运行环境 | `entry.py`、私有网络命名空间、FlClash、bwrap、Xpra、Claude、Firefox | 运行应用、隔离网络与文件、提供画面 | 应用侧无默认路由，仅工作空间和少量用户目录可写 |
| 固定住宅出口 | 静态 ISP 代理、代理核心、出口探测 | 固定出口 IP、时区与位置对齐 | 不提供直连回退，不承诺账号处置结果 |

## 3. Windows 宿主层

### 3.1 桌面入口

安装完成后生成三个快捷方式：

| 快捷方式 | 目标 | 说明 |
| --- | --- | --- |
| Claude 窗口 | Edge `--app` 打开 `http://127.0.0.1:18776` | 使用独立 Edge 用户目录，本机回环令牌免密 |
| Claude 工作台 | Edge `--app` 打开 `http://127.0.0.1:19777` | 状态、启停、Claude 更新、代理更新、专用浏览器 |
| Claude 工作空间 | 资源管理器打开工作空间目录 | 默认 `<安装目录>\workspace` |

端口 `18776` / `19777` 是发布验证环境的常见值；安装器实际从显示范围 `18775..19775`、工作台范围 `19776..20775` 中选空闲端口，因此不同实例可能顺延。

### 3.2 后台主管

登录 Windows 后，计划任务 `ClaudePortableBackend-<实例名>` 启动 `ClaudePortableBackend.exe --instance <实例名>`。该进程是 winexe，不显示黑框，负责：

- 拉起并守护一个 `runtime/node.exe display/backend.js` 子进程；该 Node 同时托管显示桥、工作台和 WSL 生命周期；
- 子进程异常退出时自动重启，正常停止（退出码 0）不重启；
- 持有单实例互斥，避免同一实例启动两个主管；
- 把主管自身的启动、退出和崩溃记录写入 `%LOCALAPPDATA%\ClaudePortable\logs\<实例名>-host.log`。

## 4. 本地显示桥

### 4.1 显示链路：Xpra → 18776 → Edge

1. 沙箱内的 Xpra 在实例私有目录创建 `display.sock`，只允许同一实例的 `runner` 用户连接。
2. Node 显示桥在 `127.0.0.1:18776` 提供 HTTP 与 WebSocket。
3. Edge `--app` 加载 `http://127.0.0.1:18776/index.html?path=/xpra...`，页面使用 xpra-html5 5.6 客户端。
4. 页面向 `/xpra` 发起 WebSocket；显示桥校验 Host、Origin、会话与访问令牌后，启动 `wsl.exe -d <实例> -u runner --exec python3 -I /opt/claude-portable/stream.py display`。
5. `stream.py` 连接 Xpra 的私有套接字，并把画面、输入和剪贴板事件在 WebSocket 与套接字之间转发。

本机显示使用 `encoding=rgb24` 原始帧，不做 JPEG 二次压缩；远程模式才切换为 JPEG。画面刷新按可见页面的实际动画节奏自适应批处理，不承诺固定帧率。

### 4.2 单查看器

同一显示层同一时间只允许一个查看器。第二个 Claude 窗口、浏览器标签页或远程页面会与第一个竞争，表现为闪烁、空白或反复加载。工作台的「启动 Claude 窗口」会先关闭旧窗口再打开新窗口。

### 4.3 本机免密

「Claude 窗口」URL 带一次性 `localBootstrap` 令牌。显示桥只对来自 `127.0.0.1` 的回环请求接受该令牌；LAN 或公网请求不能使用它。本项目默认不提供公网转发，工作台也不展示访问凭据。

## 5. 控制链路：19777

工作台由 `control_server.js` 提供，只绑定 `127.0.0.1`，常见端口 `19777`。它只暴露固定 API，不提供任意命令执行：

| API | 作用 |
| --- | --- |
| `GET /api/status` | 后台、Claude、端口、代理、版本状态 |
| `POST /api/app/start` / `stop` | 启动或停止 Claude 运行环境 |
| `POST /api/claude/update` | 离线重装内置 Claude 包 |
| `POST /api/proxy` | 校验并更新代理出口 |
| `POST /api/browser/launch` | 在 WSLg 中打开专用 Firefox |
| `POST /api/browser/clipboard` | 把文本写入专用浏览器剪贴板 |
| `GET /api/logs` | 读取本机运行日志尾部 |

安全约束：

- 所有 POST 必须带 `X-CP-Control: 1`；
- 校验 `Host` 与 `Origin`，拒绝跨站请求；
- 控制台页面使用严格 CSP，不加载外部脚本；
- 工作台端口不参与端口映射，不暴露到局域网或公网。

工作台不返回访问密码或实例凭据；代理卡片、专用浏览器卡片和 Claude 更新按钮是主要操作入口。

## 6. WSL2 运行环境

### 6.1 发行版与入口

安装器把离线镜像导入为名为 `Claude-Portable` 的 WSL2 发行版，虚拟磁盘为安装目录根的 `ext4.vhdx`。容器内固定入口为 `/opt/claude-portable/entry.py`，只接受固定动作：

- `prepare`：校验网络命名空间与隔离规则，准备沙箱；
- `start`：启动私有会话、Xpra、输入桥和 Claude；
- `wait-ready`：等待应用窗口就绪，最长 120 秒；
- `status` / `stop`：查询状态或停止当前实例进程。

`entry.py` 不接受任意命令参数，避免把控制接口变成通用执行器。

### 6.2 私有网络命名空间

`linux/network.py` 为每个实例创建独立命名空间和一对 veth：

- 命名空间形如 `cp-<hash>`，应用侧地址位于 `10.231.x.0/30`；
- 应用侧没有默认路由、NAT 或宿主转发；
- nftables 输出链默认拒绝，只允许回环、已建立连接，以及发往实例代理地址的 TCP；
- 应用只能连接实例内中继，中继再连接属于当前控制进程的 FlClash 核心；
- 不提供直连 DNS 回退；应用通过 HTTP 代理完成域名解析与出站。

因此 Claude 和专用浏览器都只能走同一个固定出口，不能直接访问公网或宿主机内网端口。

### 6.3 bwrap 沙箱

应用在 bwrap 中运行：

- `--unshare-user --uid 1000 --gid 1000`，非 root；
- 根文件系统只读挂载；
- `/mnt` 与 HOME 用 tmpfs 覆盖，宿主 C/D 盘和 `/mnt/wslg` 不进入沙箱；
- 工作空间 bind 到 `/home/runner/workspace`；
- 仅 `.config/Claude`、`.claude`、`.local/share/Claude`、`Transfers/inbox`、`Transfers/outbox` 等少量用户数据目录可写；
- 清空环境变量，只注入 `HOME`、`TZ`、代理地址、期望出口、位置等白名单变量。

这层隔离的目标是文件与网络边界，不是虚拟机级隔离。Windows 管理员仍可访问 WSL 文件和进程，宿主机被入侵时也不在本项目的防护范围内。

## 7. 固定住宅出口

代理配置由 `linux/configure_proxy.py` 写入 FlClash 0.9.2 的 SQLite 数据库，生成固定出口 profile，并把 `PRAGMA user_version` 设为 `21`，避免 Drift 迁移重复建索引。

启动与更新时执行同一套校验：

1. 启动网络核心，等待属于当前控制进程的监听端口就绪；
2. 通过代理探测实际出口 IP；
3. 反查国家、地区、城市、经纬度与精度约 25 km 的坐标；
4. 把出口 IP、时区与位置写入实例配置，并以 `CP_EXPECTED_EXIT`、`TZ`、`CP_LOCATION` 传入沙箱；
5. 出口不符或代理不可达时拒绝启动应用。

固定出口解决的是出口 IP 频繁变化导致的登录环境漂移，不是匿名工具，也不改变 Anthropic 的账号、订阅或平台规则。

## 8. 工作空间

工作空间是 Windows 与沙箱之间唯一的双向文件桥：

```text
<安装目录>\workspace  ↔  /home/runner/workspace
```

- Windows 侧由用户选择，默认在安装目录下创建 `workspace`；
- 安装器拒绝整盘根目录、系统目录、用户目录根、程序目录和重解析点；
- 入口把工作空间挂到私有暂存目录，再 bind 到沙箱 HOME；
- 卸载默认保留工作空间，程序目录与 `ext4.vhdx` 由卸载工具清理。

工作空间对沙箱内应用可读写，敏感文件应自行评估后再放入。

## 9. 启动与就绪判定

1. 计划任务启动 `ClaudePortableBackend.exe`。
2. 主管启动 Node，Node 绑定显示端口与工作台端口，校验实例清单和端口归属。
3. 若实例配置允许自动启动，Node 调用 `Runner.ps1 -Command start -BackendMode`。
4. Runner 确认 WSL 实例归属，执行 `entry.py start`。
5. `entry.py` 校验网络命名空间、启动私有会话与 Xpra、在沙箱内启动 Claude。
6. Runner 执行 `entry.py wait-ready`；`application_ready.py` 按窗口类 `com.anthropic.claude` / `claude-desktop` 和最小尺寸判定窗口出现，最长等待 120 秒。
7. Node 把状态置为 `ready`，工作台显示「运行中」；用户打开「Claude 窗口」后，显示桥建立 WebSocket，Xpra 发送首帧。

首次冷启动通常需要几十秒，主要耗时在网络核心、Xpra 和 Claude 首帧。页面先打开但暂时黑屏不一定代表失败，应等待首帧并确认只有一个查看器。

## 10. 更新与代理切换

### 10.1 更新 Claude

工作台「更新 Claude 版本」调用 `POST /api/claude/update`：

- 若 Claude 仍在运行，拒绝更新，提示先保存并正常退出；
- 执行 `python3 -I /opt/claude-portable/update_app.py`；
- 从实例内 `/var/lib/claude-portable/claude-desktop.deb` 离线安装内置 `18.35363.2`；
- 遇到 apt 锁会等待并重试；依赖索引过旧时刷新系统软件源后重试；更新完成后不自动启动 Claude。

### 10.2 更新代理出口

工作台「更新代理出口」调用 `POST /api/proxy`，Runner 执行 `update-proxy`：

1. 停止当前 Claude 会话；
2. 校验 `IP:Port:User:Pass`，拒绝任意命令与文件路径；
3. 写入新的 FlClash profile；
4. 启动网络核心，等待监听就绪，并探测新出口 IP 与时区；
5. 校验通过后重启 Claude；校验失败则报错并保持环境停止。

本项目不会自动恢复旧代理配置。失败后需要重新填入可用代理再试；代理密码不写入日志，也不出现在命令行参数中。

## 11. 端口与数据位置

### 11.1 端口

| 端口 | 用途 | 绑定 | 说明 |
| --- | --- | --- | --- |
| `18776` | Claude 显示桥 HTTP/WebSocket | `127.0.0.1` | 常见默认；范围 `18775..19775` |
| `19777` | 工作台 HTTP/API | `127.0.0.1` | 常见默认；范围 `19776..20775` |
| `17990` 起 | 实例内代理中继 | 命名空间内部 | 只允许应用 veth 访问 |

### 11.2 数据

| 数据 | 位置 |
| --- | --- |
| 运行环境磁盘 | `<安装目录>\ext4.vhdx` |
| 程序与组件 | `<安装目录>\app\` |
| 实例清单与后端配置 | `<安装目录>\app\instances\` |
| 工作空间 | `<安装目录>\workspace`（可自定义） |
| Edge / 工作台配置 | `%LOCALAPPDATA%\ClaudePortable\profiles\<实例名>-edge`、`<实例名>-control-edge` |
| 运行日志 | `%LOCALAPPDATA%\ClaudePortable\logs\` |
| 容器状态 | WSL 内 `/var/lib/claude-portable/` |
| 专用浏览器配置 | WSL 内 `~/.mozilla/claude-portable-browser` |

## 12. 安全边界与不承诺

- 能阻止：沙箱读取工作空间外的宿主文件、应用直连公网、出口 IP 漂移后继续启动。
- 不能阻止：Windows 管理员或内核级恶意软件读取 WSL 文件与内存、键盘记录、屏幕录制、代理供应商日志。
- 不承诺：账号不被限制、匿名、规避地区或支付规则、永久可用、代理质量。
- 本项目默认只绑回环，不提供公网转发；不要把工作台端口映射到公网。
