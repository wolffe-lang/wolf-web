/* layout-browser: every page the site writes, in a real browser, at a phone's
 * width and a desktop's.
 *
 *   CHROMIUM=google-chrome node scripts/check-layout-browser.mjs [DIST]
 *
 * Serves DIST (default dist/) under the production security headers read from
 * nginx/lupp.us.conf, as the std gate does, and loads each HTML page with
 * scripts off at 360 and 1280 CSS pixels: every page but the book's and
 * /docs/api/'s, which the site serves and does not write (mdBook's pages and
 * the compiler's wolf doc sample, each in its own stylesheet; the same two
 * trees scripts/site_chrome.py leaves alone). Holds two things:
 *
 *   - no sideways scroll: the document is no wider than the viewport;
 *   - a visible focus outline on the first link: one Tab key press from the
 *     top of the page focuses the page's first link, which then shows a solid
 *     outline at least 2 px wide, inside the viewport.
 *
 * The browser is driven over the DevTools protocol on a pipe, so nothing
 * listens on a port and no package is needed. Prints `FAIL layout-browser
 * <width> <path>: <why>` per finding and a summary; exit 1 on any finding,
 * 2 when the browser cannot be driven at all. */
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const dist = path.resolve(process.argv[2] ?? path.join(root, "dist"));
const WIDTHS = [360, 1280];
const NOT_OURS = ["book/", "docs/api/"];
const HEIGHT = 800;

const conf = fs.readFileSync(path.join(root, "nginx/lupp.us.conf"), "utf8");
const headers = {};
for (const match of conf.matchAll(/^\s*add_header (X-Content-Type-Options|Referrer-Policy|X-Frame-Options|Content-Security-Policy) (?:"([^"]+)"|([^; ]+)) always;/gm)) {
  const value = match[2] ?? match[3];
  if (headers[match[1]] && headers[match[1]] !== value) throw new Error("nginx header copies differ");
  headers[match[1]] = value;
}
if (Object.keys(headers).length !== 4) throw new Error("production security headers were not found");

function walk(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(full));
    else if (entry.name.endsWith(".html")) out.push(full);
  }
  return out;
}
const routes = walk(dist)
  .map(file => path.relative(dist, file).split(path.sep).join("/"))
  .filter(rel => !NOT_OURS.some(prefix => rel.startsWith(prefix)))
  .sort()
  .map(rel => rel === "index.html" ? "/" : rel.endsWith("/index.html") ? "/" + rel.slice(0, -"index.html".length) : "/" + rel);
if (routes.length === 0) { console.log(`FAIL layout-browser: no pages under ${dist}`); process.exit(2); }

const types = { ".html": "text/html", ".css": "text/css", ".js": "application/javascript", ".txt": "text/plain; charset=utf-8", ".json": "application/json", ".svg": "image/svg+xml", ".wasm": "application/wasm", ".pdf": "application/pdf" };
const server = http.createServer((req, res) => {
  const url = new URL(req.url, "http://localhost");
  const target = path.resolve(dist, "." + decodeURIComponent(url.pathname));
  const file = [target, path.join(target, "index.html")].find(p => {
    try { return (p === dist || p.startsWith(dist + path.sep)) && fs.statSync(p).isFile(); } catch { return false; }
  });
  if (!file) { res.writeHead(404, headers); res.end("Not found"); return; }
  res.writeHead(200, { ...headers, "Content-Type": types[path.extname(file)] ?? "application/octet-stream" });
  res.end(fs.readFileSync(file));
});
await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
const base = `http://127.0.0.1:${server.address().port}`;

const targetDir = path.join(root, "target");
fs.mkdirSync(targetDir, { recursive: true });
const profile = fs.mkdtempSync(path.join(targetDir, "layout-chromium-"));
const browser = process.env.CHROMIUM ?? "chromium";
const child = spawn(browser, [
  "--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
  "--disable-dev-shm-usage", "--disable-extensions", "--user-data-dir=" + profile,
  "--remote-debugging-pipe", "about:blank",
], { stdio: ["ignore", "ignore", "pipe", "pipe", "pipe"] });
console.log(`layout browser pid ${child.pid}: scripts off, production headers from nginx config, ${routes.length} pages at ${WIDTHS.join(" and ")} px`);
let stderr = "";
child.stderr.on("data", data => { stderr += data; });

/* The DevTools protocol on fds 3 and 4: one JSON message per NUL. */
let nextId = 0, buffer = "";
const pending = new Map(), waiters = [];
const toBrowser = child.stdio[3], fromBrowser = child.stdio[4];
fromBrowser.setEncoding("utf8");
fromBrowser.on("data", chunk => {
  buffer += chunk;
  let end;
  while ((end = buffer.indexOf("\0")) >= 0) {
    const message = JSON.parse(buffer.slice(0, end));
    buffer = buffer.slice(end + 1);
    if (message.id && pending.has(message.id)) {
      const { resolve, reject, method } = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) reject(new Error(`${method}: ${message.error.message}`)); else resolve(message.result);
    } else if (message.method) {
      for (const waiter of waiters.filter(w => w.method === message.method && w.sessionId === message.sessionId)) {
        waiters.splice(waiters.indexOf(waiter), 1);
        waiter.resolve(message.params);
      }
    }
  }
});
function send(method, params = {}, sessionId) {
  const id = ++nextId;
  toBrowser.write(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }) + "\0");
  return new Promise((resolve, reject) => pending.set(id, { resolve, reject, method }));
}
function next(method, sessionId, ms = 30000) {
  return new Promise((resolve, reject) => {
    const waiter = { method, sessionId, resolve: params => { clearTimeout(timer); resolve(params); } };
    const timer = setTimeout(() => { waiters.splice(waiters.indexOf(waiter), 1); reject(new Error(`${method}: no event in ${ms} ms`)); }, ms);
    waiters.push(waiter);
  });
}

/* Runs in the page, through the protocol; the page's own scripts are off. */
const PROBE = `(() => {
  const de = document.documentElement;
  const first = document.querySelector("a[href]");
  const active = document.activeElement;
  const name = e => e.tagName.toLowerCase() + (e.id ? "#" + e.id : "") + (e.classList.length ? "." + [...e.classList].join(".") : "") + (e.getAttribute("href") ? "[href=" + e.getAttribute("href") + "]" : "");
  const out = { scrollWidth: Math.max(de.scrollWidth, document.body ? document.body.scrollWidth : 0), clientWidth: de.clientWidth, first: first ? name(first) : "none" };
  if (out.scrollWidth > out.clientWidth) {
    out.wide = [...document.querySelectorAll("body *")]
      .filter(e => e.getBoundingClientRect().right > de.clientWidth + 0.5 && !(e.parentElement && e.parentElement.getBoundingClientRect().right > de.clientWidth + 0.5))
      .slice(0, 3).map(e => name(e) + " to " + Math.round(e.getBoundingClientRect().right) + " px");
  }
  if (active && active !== document.body) {
    const style = getComputedStyle(active);
    const box = active.getBoundingClientRect();
    out.focused = name(active);
    out.isFirst = active === first;
    out.outline = style.outlineStyle + " " + style.outlineWidth + " " + style.outlineColor;
    out.outlineOk = !["none", "hidden", "auto"].includes(style.outlineStyle) && parseFloat(style.outlineWidth) >= 2 && !/rgba\\([^)]*,\\s*0\\)$/.test(style.outlineColor) && style.outlineColor !== "transparent";
    out.inView = box.width > 0 && box.height > 0 && box.left >= 0 && box.top >= 0 && box.right <= innerWidth && box.bottom <= innerHeight;
  } else {
    out.focused = "nothing";
  }
  return out;
})()`;

const killer = setTimeout(() => { console.log("FAIL layout-browser: the run took longer than ten minutes"); child.kill("SIGKILL"); process.exit(2); }, 600000);
let findings = 0, loads = 0, code = 0;
const exited = new Promise((_, reject) => child.on("exit", status => reject(new Error(`browser exited (${status}): ${stderr.slice(-400)}`))));
exited.catch(() => {});
try {
  const ready = (async () => {
    const { targetId } = await send("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
    return sessionId;
  })();
  const sessionId = await Promise.race([ready, exited]);
  const page = (method, params) => Promise.race([send(method, params, sessionId), exited]);
  await page("Page.enable");
  await page("Emulation.setScriptExecutionDisabled", { value: true });
  await page("Emulation.setFocusEmulationEnabled", { enabled: true });
  for (const width of WIDTHS) {
    await page("Emulation.setDeviceMetricsOverride", { width, height: HEIGHT, deviceScaleFactor: 1, mobile: false });
    for (const route of routes) {
      const fail = why => { findings++; console.log(`FAIL layout-browser ${width} ${route}: ${why}`); };
      const loaded = next("Page.loadEventFired", sessionId);
      const nav = await page("Page.navigate", { url: base + route });
      if (nav.errorText) { fail(`did not load: ${nav.errorText}`); continue; }
      await Promise.race([loaded, exited]);
      loads++;
      for (const type of ["rawKeyDown", "keyUp"]) {
        await page("Input.dispatchKeyEvent", { type, key: "Tab", code: "Tab", windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9 });
      }
      const { result, exceptionDetails } = await page("Runtime.evaluate", { expression: PROBE, returnByValue: true });
      if (exceptionDetails) { fail(`the probe threw: ${exceptionDetails.text}`); continue; }
      const r = result.value;
      if (r.scrollWidth > r.clientWidth) fail(`scrolls sideways: ${r.scrollWidth} px of content in ${r.clientWidth} px${r.wide?.length ? " (" + r.wide.join("; ") + ")" : ""}`);
      if (!r.isFirst) fail(`Tab focused ${r.focused}, not the first link ${r.first}`);
      else if (!r.outlineOk) fail(`the first link ${r.first} shows outline ${r.outline}, not a solid one of 2 px or more`);
      else if (!r.inView) fail(`the first link ${r.first} is focused outside the viewport`);
    }
  }
  console.log(`layout-browser: ${loads} loads over ${routes.length} pages at ${WIDTHS.join(" and ")} px, ${findings} finding(s)`);
  code = findings ? 1 : 0;
} catch (error) {
  console.log(`FAIL layout-browser: the browser could not be driven: ${error.message}`);
  code = 2;
} finally {
  clearTimeout(killer);
  child.kill();
  await new Promise(resolve => child.exitCode !== null || child.signalCode !== null ? resolve() : child.once("exit", resolve));
  server.closeAllConnections?.();
  await new Promise(resolve => server.close(resolve));
  try { fs.rmSync(profile, { recursive: true, force: true }); } catch (error) { console.log(`note: profile ${profile} left behind: ${error.code}`); }
}
process.exit(code);
