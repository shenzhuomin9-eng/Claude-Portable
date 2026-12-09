# NOTICE

## 1. 本项目代码

Copyright (c) 2026 Claude-Portable contributors

本项目自身编写的源代码、脚本与文档采用 **MIT License**，完整文本见 [LICENSE](LICENSE)。

## 2. 第三方组件

本仓库**不随仓库分发**下列第三方组件的二进制、安装包或系统镜像。它们由用户在安装包或运行环境中另行获取和使用，版权与许可证归各自作者所有。若某组件以源码、网页资源或许可证文本形式出现在仓库中，其版权仍归原作者，并保留对应许可证文本。

| 组件 | 用途 | 许可证 / 条款（以随附文件为准） |
| --- | --- | --- |
| Claude Desktop | Anthropic 提供的桌面客户端 | 闭源商业软件，受 Anthropic 消费者服务条款约束 |
| Xpra / xpra-html5 | 远程显示服务端与网页客户端 | Xpra：GPL-2.0-or-later；xpra-html5：MPL-2.0 |
| FlClash / Sing-box | 代理客户端与代理内核 | GPL-3.0 |
| Node.js | 本地显示桥运行时 | MIT |
| Mozilla Firefox | 专用浏览器 | MPL-2.0 |
| Microsoft Edge / Windows / WSL | 显示窗口与 Windows 子系统 | 微软专有软件，受 Microsoft 许可条款约束 |
| Ubuntu | 运行环境基础发行版 | 由多种开源许可证组成的发行版 |

上述列表仅供参考，不构成法律意见。实际许可证以各组件随附的 `LICENSE`、`COPYING` 或 `NOTICE` 文件为准。

**再分发要求**：任何再分发安装包或镜像的行为，都必须保留第三方组件原有的版权声明与许可证文本，并遵守对应条款。本仓库的 MIT 许可证不适用于这些第三方组件。

本仓库的 `.gitignore` 默认排除 `artifacts/`、`dist/`、`*.vhdx` 等大体积或含第三方二进制的路径，避免误将安装包提交到 Git。若发布物包含第三方二进制，发布者有责任随附相应许可证与声明。

## 3. 商标与隶属关系

**Claude** 与 **Anthropic** 是 Anthropic PBC 的商标。**Claude-Portable** 是独立的第三方项目，与 Anthropic **不存在隶属、认可、赞助或官方合作关系**。项目名称仅用于说明兼容的运行对象。

Microsoft、Windows、Microsoft Edge 是 Microsoft Corporation 的商标。其他名称可能是其各自所有者的商标。

本项目不提供、不转售 Anthropic 账号、订阅、API 配额或任何 Anthropic 服务。

## 4. 开源说明

本项目以单一开源版发布，不包含项目账号系统或后端服务。使用本项目仍需自行准备 Anthropic 账号，并遵守 Anthropic 的消费者服务条款。

项目与 Anthropic 不存在隶属、认可或合作关系，不保证账号不受平台限制，也不提供规避地区或支付限制的功能。Claude 的登录资格、订阅状态与账号处置均由 Anthropic 判定。
