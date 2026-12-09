"use strict";
const $ = id => document.getElementById(id);
let busy = false;
let toastTimer = null;
let currentConfig = null;
let statusError = null;
let versionCheckedAt = 0;
let claudeInfo = null;

async function api(path, options = {}) {
  const method = options.method || "GET";
  const init = { method, headers: {} };
  if (method === "POST") {
    init.headers["Content-Type"] = "application/json";
    init.headers["X-CP-Control"] = "1";
    init.body = JSON.stringify(options.body || {});
  }
  const response = await fetch(path, init);
  const text = await response.text();
  let data = {};
  try { data = text ? JSON.parse(text) : {}; } catch { data = { message: text }; }
  if (!response.ok) throw new Error(data.message || data.error || text || ("HTTP " + response.status));
  return data;
}

function toast(message, isError = false) {
  const element = $("toast");
  element.textContent = String(message || "");
  element.classList.toggle("error", !!isError);
  element.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => element.classList.add("hidden"), isError ? 7000 : 4000);
}

function setBusy(value, text) {
  busy = value;
  document.querySelectorAll("button").forEach(button => { button.disabled = value; });
  if (text) $("note").textContent = text;
}

function appText(status) {
  return ({ ready: "运行中", starting: "启动中", stopping: "停止中", stopped: "已停止", failed: "启动失败" })[status] || status || "未知";
}

function setPill(kind, text) {
  const pill = $("pill");
  pill.classList.remove("ok", "warn", "bad");
  if (kind) pill.classList.add(kind);
  $("stateText").textContent = text;
}

async function refreshConfig() {
  currentConfig = await api("/api/config");
  const address = "http://" + (currentConfig.bindHost === "0.0.0.0" ? currentConfig.lanAddress : "127.0.0.1") + ":" + currentConfig.displayPort + "/";
  $("address").value = address;
  $("autoState").textContent = currentConfig.autoStartApp ? "已开启" : "已关闭";
  $("browserCard").classList.toggle("hidden", !currentConfig.supportsBrowser);
  $("accessCard").classList.toggle("hidden", currentConfig.supportsAccessInfo === false);
  const editionLabel = "无密钥版";
  $("editionText").textContent = editionLabel + " · 后台启停与窗口入口";
}

async function refreshStatus() {
  const status = await api("/api/status");
  const ready = !!status.appReady;
  setPill(ready ? "ok" : (status.appState === "failed" ? "bad" : "warn"), ready ? "运行中" : appText(status.appState));
  $("backendState").textContent = status.displayRunning ? "运行中" : "未运行";
  $("appState").textContent = appText(status.appState);
  $("startApp").disabled = busy || ready;
  $("stopApp").disabled = busy || !ready;
  $("openWindow").disabled = busy;
  const browserReady = !!currentConfig && currentConfig.supportsBrowser !== false;
  $("openBrowser").disabled = busy || !browserReady;
  $("openBrowser").title = ready ? "" : "专用浏览器需要安全网络通道；启动失败时请先启动后台并检查代理";
  $("updateClaude").disabled = busy || !(claudeInfo && claudeInfo.supported);
  statusError = status.lastError || null;
  if (statusError) $("note").textContent = statusError;
}

async function refreshPassword() {
  if (currentConfig && currentConfig.supportsAccessInfo === false) {
    $("password").value = "";
    return;
  }
  const value = await api("/api/display-token");
  $("password").value = value.token || "";
}

async function refreshVersion(force = false) {
  const now = Date.now();
  if (!force && now - versionCheckedAt < 60000) return;
  versionCheckedAt = now;
  try {
    const value = await api("/api/claude/version");
    claudeInfo = value;
    const supported = !!value.supported;
    $("versionCard").classList.toggle("hidden", !supported);
    $("updateClaude").classList.toggle("hidden", !supported);
    const installed = value.installed || "未知";
    const candidate = value.candidate || "";
    $("claudeVersion").textContent = installed + (candidate && candidate !== installed ? " → " + candidate : "");
    $("updateClaude").disabled = busy || !supported;
    $("updateClaude").textContent = candidate && installed && candidate !== installed ? "更新 Claude 到 " + candidate : "检查/更新 Claude";
    $("updateClaude").title = supported ? "更新前请先在 Claude 中保存并正常退出" : "当前运行方式不支持此操作";
  } catch {
    claudeInfo = null;
    $("versionCard").classList.add("hidden");
    $("updateClaude").classList.add("hidden");
    $("updateClaude").disabled = true;
    $("updateClaude").textContent = "检查/更新 Claude";
    $("updateClaude").title = "重启后台后可用";
  }
}

async function refreshAll() {
  try {
    await refreshConfig();
    await Promise.all([refreshStatus(), refreshPassword(), refreshVersion()]);
    if (!busy) $("note").textContent = statusError || "开机后后台会自动启动；停止前请先在 Claude 中保存并正常退出。";
  } catch (error) {
    setPill("bad", "后台未响应");
    $("backendState").textContent = "未连接";
    $("note").textContent = error.message || String(error);
  }
}

async function act(text, fn) {
  if (busy) return;
  setBusy(true, text);
  let actionError = null;
  try {
    await fn();
  } catch (error) {
    actionError = error.message || String(error);
    toast(actionError, true);
  } finally {
    setBusy(false);
    await refreshAll().catch(() => {});
    if (actionError) $("note").textContent = actionError;
  }
}

$("startApp").addEventListener("click", () => act("正在启动后台，请稍候…", async () => {
  await api("/api/app/start", { method: "POST" });
  toast("后台已启动。");
}));

$("stopApp").addEventListener("click", () => act("正在停止后台…", async () => {
  await api("/api/app/stop", { method: "POST" });
  toast("后台已停止，工作台仍可继续使用。");
}));

$("openWindow").addEventListener("click", () => act("正在打开 Claude 窗口…", async () => {
  await api("/api/app/launch", { method: "POST" });
  toast("Claude 窗口已打开。");
}));

$("openBrowser").addEventListener("click", () => act("正在打开专用浏览器…", async () => {
  await api("/api/browser/launch", { method: "POST" });
  toast("专用浏览器已打开。");
}));

$("sendBrowserClipboard").addEventListener("click", () => act("正在同步剪贴板到专用浏览器…", async () => {
  const text = $("browserClipboard").value;
  if (!text) return toast("请先粘贴要发送的文本。", true);
  await api("/api/browser/clipboard", { method: "POST", body: { text } });
  $("browserClipboard").value = "";
  toast("已发送；请切到专用浏览器按 Ctrl+V。");
}));

$("updateProxy").addEventListener("click", async () => {
  const content = $("proxy").value.trim();
  if (!content) return toast("请先粘贴代理：IP:Port:User:Pass", true);
  if (!confirm("更新会重启安全网络通道并验证固定出口。当前 Claude 会短暂断开，继续？")) return;
  await act("正在更新代理出口并验证固定出口…", async () => {
    const result = await api("/api/proxy", { method: "POST", body: { content } });
    $("proxy").value = "";
    toast("代理出口已更新：" + (result.server || "") + ":" + (result.port || ""));
  });
});

$("updateClaude").addEventListener("click", async () => {
  const candidate = claudeInfo && claudeInfo.candidate ? " " + claudeInfo.candidate : "";
  if (!confirm("将离线安装内置 Claude" + candidate + "（需先在 Claude 中保存并正常退出），完成后需重新启动。继续？")) return;
  await act("正在更新 Claude，可能需要几分钟…", async () => {
    const result = await api("/api/claude/update", { method: "POST" });
    const version = result.version && result.version.installed ? result.version.installed : "最新版";
    await refreshVersion(true);
    toast("Claude 已更新到 " + version + "，请重新启动 Claude。");
  });
});

$("copyAddress").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("address").value);
    toast("显示地址已复制。");
  } catch {
    $("address").select();
    document.execCommand("copy");
    toast("显示地址已复制。");
  }
});

$("copyPassword").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("password").value);
    toast("访问密码已复制。");
  } catch {
    $("password").select();
    document.execCommand("copy");
    toast("访问密码已复制。");
  }
});

$("changePassword").addEventListener("click", async () => {
  const value = prompt("输入新的访问密码（6-64 位，不能包含空格）：", $("password").value);
  if (value === null) return;
  if (!/^\S{6,64}$/.test(value)) return toast("密码需要 6 到 64 个非空白字符。", true);
  await act("正在更新访问密码…", async () => {
    const result = await api("/api/password", { method: "POST", body: { password: value } });
    $("password").value = result.token || value;
    toast("访问密码已更新，其他设备需要重新登录。");
  });
});

refreshAll();
setInterval(() => { if (!busy) refreshAll(); }, 4000);
