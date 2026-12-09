<div align="center">

# Claude Portable

**A quiet room for Claude: one fixed exit, one isolated environment, one shared folder.**

<img src="docs/images/logo.svg" alt="Claude Portable logo" width="110" />

About US$24/month for a stable Claude Desktop on Windows 11: no-admin install, fixed residential exit, one-click deployment.

[![Platform](https://img.shields.io/badge/platform-Windows%2011%20x64-0078D4)](#)
[![Runtime](https://img.shields.io/badge/runtime-WSL2-4E9A06)](#)
[![Claude](https://img.shields.io/badge/Claude%20Desktop-18.35363.2-D97757)](#)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Release](https://img.shields.io/badge/release-v1.0.0-orange)](#)

**[Download](https://github.com/shenzhuomin9-eng/Claude-Portable/releases) · [Install guide](docs/INSTALL.md) · [FAQ](docs/FAQ.md) · [Architecture](docs/ARCHITECTURE.md) · [Security](SECURITY.md)**

[简体中文](README.md) · [English](README.en.md)

</div>

Claude Portable is a **Claude Desktop isolation runtime + one-click installer** for Windows 11 x64. Claude runs inside a dedicated WSL2 distribution, a private network namespace and a bwrap sandbox, and reaches Anthropic through one fixed residential exit. You use it through a loopback window; files cross only through a shared workspace.

It is not an official Anthropic client and does not change Anthropic's account, subscription or platform rules. Bring your own Claude account and subscription.

## Why

- Your exit IP changes when you travel or switch VPNs, and the timezone no longer matches;
- System proxy, browser extensions and VPNs compete, and it is unclear which path Claude takes;
- Browser cookies, sign-ins and Claude share one environment, making problems hard to isolate;
- You cannot tell which host files the app can see;
- Every reinstall means rebuilding the environment again.

The fix is simple: **put Claude in its own environment, with one fixed exit, one workspace, and one controlled display/input path.** It makes the runtime, network exit and file boundary stable and explainable, reducing environment drift; account and platform decisions remain with Anthropic.

## What it does

| Capability | Detail |
| --- | --- |
| Dedicated runtime | A separate WSL2 distribution with no C:/D: automount; uninstalling removes the runtime and keeps the workspace |
| Fixed residential exit | Claude and the dedicated browser share one static `IP:Port:User:Pass` proxy; the observed exit IP is checked before launch |
| No direct fallback | The private network namespace has no public default route; DNS and traffic can only go through the fixed exit |
| Application sandbox | bwrap as non-root UID 1000, read-only root, tmpfs over `/mnt` and HOME, with only the workspace and a few config directories mounted |
| Lossless local display | Loopback `rgb24` frames, about 20 Hz, 1280×720; no public-network compression |
| Dedicated browser | WSLg Firefox with its own profile and the same proxy; it does not consume the Claude display port |
| Shared workspace | `<install dir>\workspace` ↔ `/home/runner/workspace`, read-write in both directions |
| Bundled Claude | Desktop `18.35363.2` ships with the installer and can be reinstalled offline |
| Logon autostart | A Task Scheduler entry starts the backend supervisor after sign-in |

![Claude Portable workbench](docs/images/workbench.png)

*The workbench: state, start/stop, dedicated browser, Claude update and proxy exit.*

## Cost: about US$24 per month

No cloud host and no second Windows license. The recurring cost is a Claude subscription plus one static residential IP.

![Cost breakdown](docs/images/cost.svg)

| Component | Reference price | Notes |
| --- | --- | --- |
| Claude Pro | ~US$20/month | Anthropic pricing; check the official site |
| Static ISP residential IP | ~US$4/30 days | One dedicated proxy; region and currency may vary |
| **Total** | **~US$24/month** | Excludes hardware, electricity and overage |

Reference prices as of December 2026; check the provider's checkout page.

**Buy a static residential IP:** open <https://iproyal.cn/?r=1720209>, choose **ISP / Static Residential** (not rotating residential), select **30 Days** and one proxy, and pick a region close to where your account normally operates. You receive `IP:Port:User:Pass`; put it only in the installer, never in a repository, issue, chat or screenshot. Any provider works if it offers a stable `IP:Port:User:Pass` proxy.

![IPRoyal static ISP order](docs/images/iproyal-order.png)

*30 days, one dedicated proxy, US$4.00 at the time of the screenshot (December 2026).*

## Subscription and account

Claude accounts and payments are handled by Anthropic and its app stores. The Chinese README (`订阅与账号`) has the full phone walkthrough for Apple App Store and Google Play; the short version:

- Use the same email for the Apple ID, Google account and Claude sign-in.
- Phone and PC should use the same residential exit (global proxy on the phone) while signing in and subscribing.
- Check Settings → Account on the phone: the device region and exit IP must match the PC before you subscribe.
- Apple: a US App Store account with balance or a supported payment method. Google Play: an Android device with an international card bound before subscribing.
- Use the same account, store region and payment method; do not use unknown top-up services, gift cards or shared accounts.

Store-region switching and proxy alignment may violate Anthropic, Apple or Google terms and can lead to payment checks or account action; no guarantee. Eligibility, regions and prices are decided by Anthropic, Apple and Google.

## Architecture

![Four-layer isolation](docs/images/architecture.svg)

| Layer | Implementation | Boundary |
| --- | --- | --- |
| Dedicated distribution | Separate WSL2 instance and filesystem | Not a VM or hardware boundary |
| Private network namespace | No public default route for the app | Does not hide metadata visible to the proxy provider |
| Fixed residential exit | Static proxy shared by Claude and the browser | Does not change account identity or platform decisions |
| Application sandbox | bwrap, non-root, read-only root, tmpfs | A host administrator can still access WSL files and processes |

Once the exit is known, the system derives the timezone and city-level coordinates (about 25 km) and writes them into the app and browser. Chinese input and clipboard use the local input bridge; files use the workspace.

**Ports:** display `18776` and workbench `19777` bind to `127.0.0.1` only. Local shortcuts use a password-free loopback token; public access is not exposed by default. If you choose remote access, change the bind address or add a reverse proxy, set a password, and accept the risk; never expose the workbench port. Only one viewer may attach to a display at a time.

## Quick start

1. **Get a proxy:** buy a static residential/ISP proxy and note `IP:Port:User:Pass`. Avoid free, public, data-center or rotating residential proxies.
2. **Download:** from [Releases](https://github.com/shenzhuomin9-eng/Claude-Portable/releases/latest), get `Claude-Portable-1.0.0.tar.part-00`, `.part-01` and `SHA256SUMS.txt` (each volume is under GitHub's 2 GB per-file limit). Optionally check each part with `certutil -hashfile <file> SHA256`.
3. **Join and extract** in the download folder:
   ```bat
   copy /b Claude-Portable-1.0.0.tar.part-00+Claude-Portable-1.0.0.tar.part-01 Claude-Portable-1.0.0.tar
   tar -xf Claude-Portable-1.0.0.tar
   ```
4. **Install:** open the extracted `Claude-Portable` folder and run `一键安装向导.exe`. There is no UAC prompt; enter the proxy, install directory and workspace, then wait for the 7 steps.
5. **Sign in:** open **Claude window** from the desktop. The first frame may take a few seconds; a cold start is typically around one minute because the network core starts first. Sign in through Anthropic's normal flow.

![Installer wizard](docs/images/installer-wizard.png)

*The one-click wizard. The example proxy value is redacted; do not upload real credentials either.*

![Claude window](docs/images/claude-window.png)

*The Claude window on loopback, with no address bar and no password on this machine.*

The installer creates three shortcuts: **Claude window**, **Claude workbench** and **Claude workspace**. If an existing install uses the same names, the new entries get a ` - Claude-Portable` suffix.

## Daily use

- **Workbench:** state, start/stop, open the Claude window, check/update Claude, update the proxy exit, open the dedicated browser, and send Windows text to its clipboard.
- **Dedicated browser:** WSLg Firefox with a persistent profile and the same exit. Stopping the backend ends the runtime and the browser; start the backend and open it again.
- **Workspace:** `<install dir>\workspace` on Windows (for example `D:\Claude-Portable\workspace`) and `/home/runner/workspace` in the sandbox; use it for code, documents and exports. Do not put SSH keys, browser password stores or whole confidential directories in it.
- **Update Claude:** the workbench compares the installed version with the bundled `18.35363.2` and can reinstall it offline. Save and quit Claude normally first.

## Boundaries

- This isolates the runtime, not the account: **it does not guarantee that an account avoids platform enforcement**, and it does not bypass Anthropic's sign-in, subscription or platform rules.
- Both ports bind to loopback by default. Exposing them is your choice and your risk.
- Windows 11 x64 + WSL2 + Edge only; about 5 GB for the first install (reserve 20 GB); roughly 3 GB of RAM while running.
- Not affiliated with Anthropic. Claude is a trademark of Anthropic PBC.
- Using this project means you agree to comply with Anthropic's Consumer Terms and your local laws.

## Docs & license

| Document | Contents |
| --- | --- |
| [Install guide](docs/INSTALL.md) | Requirements, proxy, 7-step install, first sign-in |
| [FAQ](docs/FAQ.md) | No-admin install, ports, multiple instances, updates, uninstall |
| [Architecture](docs/ARCHITECTURE.md) | Layers, display and control paths, sandbox, workspace |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Proxy, WSL, ports, first frame, browser |
| [Privacy](docs/PRIVACY.md) | Local data locations and telemetry |
| [Security](SECURITY.md) | Threat model and vulnerability reports |
| [Contributing](CONTRIBUTING.md) | Development, tests and submission rules |

The project's own code and documentation are MIT licensed; see [LICENSE](LICENSE). The vendored xpra-html5, noVNC and jQuery front-end assets keep their own licenses (see the LICENSE files under `display/www/` and `licenses/`). Claude Desktop and other third-party binaries are not distributed in this repository; their terms apply. See [NOTICE](NOTICE.md).
