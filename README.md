<div align="center">

# Claude Portable

**给 Claude 一间自己的房间：固定出口、独立环境、文件有边界。**

<img src="docs/images/logo.svg" alt="Claude Portable" width="110" />

每月约 24 美元，在 Windows 11 上稳定使用 Claude：免管理员安装、固定住宅出口、一键部署。

[![Platform](https://img.shields.io/badge/platform-Windows%2011%20x64-0078D4)](#)
[![Runtime](https://img.shields.io/badge/runtime-WSL2-4E9A06)](#)
[![Claude](https://img.shields.io/badge/Claude%20Desktop-18.35363.2-D97757)](#)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Release](https://img.shields.io/badge/release-v1.0.0-orange)](#)

**[下载安装包](https://github.com/shenzhuomin9-eng/Claude-Portable/releases) · [安装指南](docs/INSTALL.md) · [常见问题](docs/FAQ.md) · [架构](docs/ARCHITECTURE.md) · [安全](SECURITY.md)**

[简体中文](README.md) · [English](README.en.md)

</div>

Claude Portable 是一个面向 Windows 11 x64 的 **Claude Desktop 隔离运行环境 + 一键安装器**。它把 Claude 放进独立的 WSL2 发行版、私有网络命名空间和 bwrap 沙箱，用一条固定住宅出口连接 Anthropic；你在本机通过回环窗口使用，文件只经过一个双向工作空间。

它不是 Anthropic 官方客户端，也不改变 Anthropic 的账号、订阅或平台规则；Claude 账号与订阅需要自备。

## 为什么需要它

- 今天在家、明天在咖啡店，出口 IP 跟着变，时区和定位对不上；
- 系统代理、浏览器插件、VPN 互相打架，Claude 到底走哪条线路说不清；
- 浏览器登录状态、扩展和 Cookie 与 Claude 混在一起，出问题很难排除；
- 文件有没有交到 Claude 手里、它能不能看见本机其他目录，心里没底；
- 每次重装都要重新配一遍环境，折腾时间比用 Claude 还长。

解法很直接：**把 Claude 放进独立环境，只给它一条固定出口、一个工作空间和一套受控的显示与输入通道。** 它把运行环境、网络出口和文件边界变得稳定、可解释，降低环境漂移带来的误判概率；账号与平台判定仍由 Anthropic 负责。

## 它做什么

| 能力 | 说明 |
| --- | --- |
| 独立运行环境 | 单独 WSL2 发行版，不挂载宿主机 C/D 盘；卸载时清理运行环境，工作空间保留 |
| 固定住宅出口 | Claude 与专用浏览器共用一条静态 `IP:Port:User:Pass` 代理；启动前核对实际出口 IP，不一致不启动 |
| 阻断直连 | 私有网络命名空间内没有公网默认路由，DNS 与流量只能进固定出口 |
| 应用沙箱 | bwrap 以非 root UID 1000 运行；根文件系统只读，`/mnt` 与 HOME 用 tmpfs 覆盖，只挂载工作空间与少量配置 |
| 本机无损显示 | 回环 `rgb24` 原始帧，约 20 Hz；窗口 1280×720，不经过公网压缩 |
| 专用浏览器 | WSLg Firefox，独立 profile、固定代理，不占用 Claude 显示端口 |
| 双向工作空间 | `<安装目录>\workspace` ↔ `/home/runner/workspace`，双向实时读写 |
| 内置 Claude | 安装包内置 `18.35363.2`，工作台可离线重装 |
| 登录自启 | Windows 计划任务在登录后拉起后台主管进程 |

![Claude Portable 工作台](docs/images/workbench.png)

*图：工作台，包含状态、启停、专用浏览器、更新 Claude 与代理出口。*

## 成本：约 US$24 / 月

不租云主机，也不额外购买 Windows 许可；月度成本主要是 Claude 订阅与一个静态住宅 IP。

![月度成本构成](docs/images/cost.svg)

| 组成 | 参考价格 | 说明 |
| --- | --- | --- |
| Claude Pro | 约 US$20/月 | 以 Anthropic 官网为准 |
| 静态 ISP 住宅 IP | 约 US$4/30 天 | 1 个专属代理；地区与币种可能不同 |
| **合计** | **约 US$24/月** | 不含硬件、电费与超额费用 |

价格为 2026-12 参考价，可能随供应商调整，以结算页为准。

**购买静态住宅 IP**：打开 <https://iproyal.cn/?r=1720209>，选 **ISP / Static Residential**（不要选旋转住宅），套餐选 **30 Days**、代理数量 1，地区尽量与账号常用地区一致。下单后得到 `IP:Port:User:Pass`，只填入安装向导，不要写进仓库、Issue、聊天记录或截图。也可以使用其他供应商，只要提供静态 `IP:Port:User:Pass`。

![IPRoyal 静态 ISP 订单示例](docs/images/iproyal-order.png)

*图：30 天、1 个专属代理、4.00 美元的订单示例（2026-12 截图价）。*

## 订阅与账号

Claude 账号、订阅与付款由 Anthropic 及其应用商店处理；本项目不代购、不共享账号。下面的手机订阅流程来自实际操作记录，核心是让手机与电脑在登录、订阅时使用同一个住宅出口，减少地区不一致验证。

> **风险提示**：切换商店地区、用代理统一手机与电脑出口，可能违反 Anthropic、Apple、Google 的条款，可能出现订阅失败、支付风控或账号处置；不保证成功，也不构成建议。请自行评估并承担后果。

### 方式一：Apple App Store（美区账号）

适合有 iPhone / iPad 和美区 Apple ID 的情况。

1. 准备三个同一邮箱的账号：美区 Apple ID、Google 账号、Claude 登录账号，建议都用同一个 Gmail，避免邮箱不一致触发额外验证。
2. 在 iPhone / iPad 下载 Claude App，**先不要登录**。在电脑的代理客户端里导出一份手机可用的 YAML 配置（即当前电脑使用的固定住宅 IP）。
3. 手机导入这份 YAML，开启**全局代理**，让手机登录和订阅时的出口 IP 与电脑虚拟环境一致。
4. 手机全局代理后，按你的网络环境可能无法访问 Google 等站点（明文 HTTP 代理容易被防火墙拦截），但 Anthropic 通常仍可访问；这一步只用于登录和订阅，不要在手机上日常使用 Claude。
5. 在手机 Claude 里登录同一个账号，进入设置 → Account，检查登录设备是否显示同一地区 / 出口。**如果地区或 IP 不一致，先不要订阅**，回到第 3 步检查代理。
6. 确认一致后，在手机 Claude 内发起订阅，调起 App Store 支付。美区账号需要有余额或可用的美区付款方式；支付完成后可以退出手机 Claude，甚至删除 App。
7. 后续续费保持 App Store 有余额即可。电脑端继续使用本项目，不要因为手机订阅而改变电脑出口。

> 手机环境通常不如电脑干净，订阅完成后不要在手机上长期使用 Claude；手机只承担“登录 + 订阅”这一步。

### 方式二：Google Play（安卓 + 国际支付卡）

适合只有安卓设备、但有国内 Visa / 万事达等国际支付卡的情况。

1. 准备一个 Google 账号、可用的 Google Play 环境，以及一张可国际支付的银行卡（国内 Visa / 万事达通常可用）。
2. 在安卓设备安装 Google Play，再从 Play 安装 Claude。**下载阶段可能需要先挂普通梯子**：住宅 IP 通常不能直达 Google；需要时用“第一跳普通梯子出墙、第二跳住宅 IP”的链式代理。
3. 安装完成后，把手机代理切换为电脑同一条固定住宅 IP 的**全局代理**，再登录手机 Claude。
4. 检查手机 Claude 的登录地区和出口 IP 是否与电脑一致；不一致就重新检查代理，不要继续订阅。
5. 订阅前先在 Google Play 绑定一张银行卡。Google 支付风控较严，只有礼品卡余额通常更容易失败；绑定银行卡后成功率更高。
6. 确认地区 / IP 一致后，在手机 Claude 内订阅，调起 Google Play 支付。支付完成后可以退出手机 Claude。
7. 后续续费保持 Google Play 的付款方式可用即可。

### 方式三：网页 / 国外银行卡

如果你有国外银行卡，直接在电脑的 Claude 客户端或 claude.ai 网页订阅最省事；注意卡号所属地区可能与订阅地区相关，使用前确认卡片可用。没有国外卡时，再考虑上面的 App Store / Google Play 方式。

> 无论哪种方式，账号、商店地区、付款方式三者要一致；不要使用来源不明的代付、共享账号或盗刷卡。订阅资格、地区与价格由 Anthropic、Apple、Google 判定。

## 架构

![四层隔离架构](docs/images/architecture.svg)

| 层 | 实现 | 边界 |
| --- | --- | --- |
| 独立发行版 | 单独 WSL2 实例与文件系统 | 不是虚拟机/物理机级隔离 |
| 私有网络命名空间 | 应用侧无公网默认路由 | 不隐藏代理供应商可见的元数据 |
| 固定住宅出口 | 静态代理，Claude 与浏览器共用 | 不改变账号身份或平台判定 |
| 应用沙箱 | bwrap、非 root、只读根、tmpfs | 宿主机管理员仍可访问 WSL 文件与进程 |

出口确定后，系统按出口 IP 反查时区与城市级坐标（约 25 km），写入应用 `TZ` 和浏览器定位。中文输入法与剪贴板走本机输入桥，文件走工作空间。

**端口**：显示 `18776`、工作台 `19777`，默认都只绑定 `127.0.0.1`；本机快捷方式免密，默认不开放公网。需要远程访问时自行改绑定或做反向代理，并设置密码；工作台端口不要映射到公网。同一显示层只允许一个查看器。

## 快速开始

1. **准备代理**：购买静态住宅/ISP 代理，拿到 `IP:Port:User:Pass`。不要用免费、公共、机房 IP 或轮换住宅池。
2. **下载安装包**：打开 [Releases](https://github.com/shenzhuomin9-eng/Claude-Portable/releases/latest)，下载 `Claude-Portable-1.0.0.tar.part-00`、`Claude-Portable-1.0.0.tar.part-01` 和 `SHA256SUMS.txt`（单卷 1.9 GB，GitHub 单文件上限所致）。可选：`certutil -hashfile <文件> SHA256` 与 `SHA256SUMS.txt` 对比。
3. **合并并解压**：在下载目录打开命令提示符，执行：
   ```bat
   copy /b Claude-Portable-1.0.0.tar.part-00+Claude-Portable-1.0.0.tar.part-01 Claude-Portable-1.0.0.tar
   tar -xf Claude-Portable-1.0.0.tar
   ```
4. **安装**：进入解压出的 `Claude-Portable` 目录，双击 `一键安装向导.exe`。不弹 UAC；填写代理、安装目录与工作空间，等待 7 步完成。
5. **登录**：双击桌面「Claude 窗口」，等待首帧出现（首次冷启动约 1 分钟，主要耗时在安全网络核心），按 Anthropic 流程登录。

![安装向导](docs/images/installer-wizard.png)

*图：一键安装向导。示例代理值已打码；实际填写时也不要截图或上传真实凭证。*

![Claude 专用窗口](docs/images/claude-window.png)

*图：Claude 专用窗口，本机回环直连，无需密码。*

安装完成后桌面有三个快捷方式：**Claude 窗口**、**Claude 工作台**、**Claude 工作空间**。本机已有同名入口时，新入口自动加 ` - Claude-Portable` 后缀。

## 日常使用

- **工作台**：查看状态、启动/停止后台、启动 Claude 窗口、检查/更新 Claude、更新代理出口、打开专用浏览器、把 Windows 文本发送到浏览器剪贴板。
- **专用浏览器**：WSLg Firefox，独立 profile 保留登录；出口与 Claude 一致。停止后台会连同运行环境一起结束，重新启动后再点一次即可。
- **工作空间**：Windows 侧 `<安装目录>\workspace`（例如 `D:\Claude-Portable\workspace`），沙箱内 `/home/runner/workspace`；放代码、传文档、取导出文件都走这里。不要整体搬入 SSH 私钥、浏览器密码库或公司机密目录。
- **更新 Claude**：工作台「检查/更新 Claude」安装包内置的 `18.35363.2`；更新前先在 Claude 中保存并正常退出。

## 边界与声明

- 隔离的是运行环境，不是账号身份；**不保证账号不受平台限制**，也不绕过 Anthropic 的登录、订阅或平台规则。
- 默认只绑定本机回环，不开放公网；自行暴露端口的行为与风险由使用者承担。
- 仅支持 Windows 11 x64 + WSL2 + Edge；首次约 5 GB，建议预留 20 GB；常规内存约 3 GB。
- 本项目与 Anthropic 无隶属关系；Claude 是 Anthropic 的商标。
- 使用本项目即表示你同意自行遵守 Anthropic 消费者条款及所在地法律。

## 文档与许可

| 文档 | 内容 |
| --- | --- |
| [安装指南](docs/INSTALL.md) | 系统要求、代理、7 步安装、首次登录 |
| [常见问题](docs/FAQ.md) | 免管理员、端口、多开、更新、卸载 |
| [架构说明](docs/ARCHITECTURE.md) | 分层、显示与控制链路、沙箱、工作空间 |
| [故障排查](docs/TROUBLESHOOTING.md) | 代理、WSL、端口、首帧、浏览器 |
| [隐私说明](docs/PRIVACY.md) | 本地数据位置与遥测说明 |
| [安全政策](SECURITY.md) | 威胁模型与漏洞报告 |
| [贡献指南](CONTRIBUTING.md) | 开发、测试与提交规范 |

本项目自身代码与文档采用 [MIT License](LICENSE)。随仓库分发的 xpra-html5、noVNC、jQuery 等前端资源保留各自许可证（见 `display/www/` 下的 LICENSE 文件与 `licenses/`）；Claude Desktop 等第三方二进制不随仓库分发，使用与再分发需遵守其条款。详见 [NOTICE](NOTICE.md)。
