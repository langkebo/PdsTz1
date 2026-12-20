//#region lib/types/drt-launch.js
/**
* DRT 后端（drt-lite.exe）生命周期管理 —— 供主进程在启动时拉起并接管主窗口 UI。
*
* 设计约束（来自实测与老版本 BUILD-AND-DEPLOY 文档）：
* 1. drt-lite 的工作目录必须是可写的（它要在 <cwd>/data 建 conversations.db / 证书），
*    而 resources/ 是只读的 ⇒ 复制一份到 userData。
* 2. drt-lite 没有端口 CLI 参数，端口只在 config.yaml 的 server.port ⇒ 生成 config.port.yaml。
* 3. 用户机器上常见已有 DRT 占着 8080 ⇒ 必须自己分配空闲端口，不能硬编码。
* 4. 就绪判定必须探自己的端口 + 校验响应，不能把别人的 8080 当成自己起来了。
*/
const READY_TIMEOUT_MS = 3e4;
const READY_POLL_MS = 500;
let child;
let resolvedUrl;
let starting;
/** 源目录：随包的只读 drt 运行时（electron-builder 的 extraResources 落到 resources/drt-runtime）。 */
function packagedRuntimeDir() {
	return join(process.resourcesPath, "drt-runtime");
}
/** 工作副本：userData 下可写，drt 在这里建 data/。 */
function workRuntimeDir() {
	return join(app.getPath("userData"), "drt-runtime");
}
function findFreePort() {
	return new Promise((resolve, reject) => {
		const server = createServer();
		server.once("error", reject);
		server.listen(0, "127.0.0.1", () => {
			const address = server.address();
			const port = typeof address === "object" && address !== null ? address.port : 0;
			server.close(() => {
				port > 0 ? resolve(port) : reject(/* @__PURE__ */ new Error("drt: no free port"));
			});
		});
	});
}
/** 优先使用约定的固定端口 8080（用户与浏览器书签依赖它），被占用时才回退到空闲端口。 */
async function findPreferredPort() {
	const preferred = 8080;
	if (await new Promise((resolve) => {
		const server = createServer();
		server.once("error", () => {
			resolve(false);
		});
		server.listen(preferred, "127.0.0.1", () => {
			server.close(() => {
				resolve(true);
			});
		});
	})) return preferred;
	return findFreePort();
}
/**
* 把 DSH 的带 token 地址写入 DRT 的 dsh-port.json 桥文件。
*
* DRT 前端的 dsh-bridge.js 靠 /static/dsh-port.json 找内嵌 DSH，
* 缺这个文件 dsh-frame 的 src 会一直是空 → 白屏。
* 三个必须同时满足：带 token / 写到 <work>/web/static / harness ready 之后再写。
*/
function publishHarnessPort(harnessUrl) {
	try {
		const port = new URL(harnessUrl).port;
		const payload = JSON.stringify({
			port,
			src: "desktop-runtime",
			ts: Date.now(),
			url: harnessUrl
		});
		// 8080 的 /static 由 drt-lite.exe 从其运行目录提供；start-pdstz.bat 用
		// cwd=<root>/resources/drt-runtime 启动它，所以权威 static 目录是
		// <resourcesPath>/drt-runtime/web/static。userData 工作副本也一并写，兼容
		// 上游 launch() 自启 DRT 的路径（两套形态都覆盖）。
		const candidates = [
			join(process.resourcesPath, "drt-runtime", "web", "static"),
			join(workRuntimeDir(), "web", "static")
		];
		for (const staticDir of candidates) {
			try {
				if (!existsSync(staticDir)) mkdirSync(staticDir, { recursive: true });
				writeFileSync(join(staticDir, "dsh-port.json"), payload);
				console.log(`[pdstz-hook] dsh-port.json -> ${join(staticDir, "dsh-port.json")}`);
			} catch (e) {
				console.log(`[pdstz-hook] dsh-port.json 写入失败 ${staticDir}: ${e instanceof Error ? e.message : String(e)}`);
			}
		}
	} catch (e) {
		console.log(`[pdstz-hook] publishHarnessPort 异常: ${e instanceof Error ? e.message : String(e)}`);
	}
}
function sleep(ms) {
	return new Promise((resolve) => {
		setTimeout(resolve, ms);
	});
}
/** 把一个只读运行时目录同步到可写工作目录（保留已存在的 data/）。 */
function prepareWorkCopy() {
	const work = workRuntimeDir();
	if (!existsSync(work)) mkdirSync(work, { recursive: true });
	const source = packagedRuntimeDir();
	const marker = join(work, ".drt-source-stamp");
	const sourceExe = join(source, "drt-lite.exe");
	const sourceStat = existsSync(sourceExe) ? statSync(sourceExe) : void 0;
	const stamp = sourceStat === void 0 ? "" : `${String(sourceStat.size)}-${String(sourceStat.mtimeMs)}`;
	if ((existsSync(marker) ? readFileSync(marker, "utf8") : "") !== stamp) {
		for (const name of [
			"drt-lite.exe",
			"drt-lite.ico",
			"config.yaml",
			"web",
			"knowledge_base",
			"agents"
		]) {
			const from = join(source, name);
			if (!existsSync(from)) continue;
			const to = join(work, name);
			try {
				cpSync(from, to, {
					recursive: true,
					force: true
				});
			} catch {}
		}
		const authSource = join(source, "data", "auth_server.txt");
		if (existsSync(authSource)) {
			const authTarget = join(work, "data", "auth_server.txt");
			mkdirSync(join(work, "data"), { recursive: true });
			copyFileSync(authSource, authTarget);
		}
		writeFileSync(marker, stamp);
	}
		/* WORKCOPY_SEED_DB: 首次运行/缺库时把随包模板库(含 admin)复制过去, 否则客户机平台无法登录 */
	try {
		const seedDb = join(source, "data", "conversations.db");
		const targetDb = join(work, "data", "conversations.db");
		if (existsSync(seedDb) && !existsSync(targetDb)) {
			mkdirSync(join(work, "data"), { recursive: true });
			copyFileSync(seedDb, targetDb);
			runtime?.note("[drt] WORKCOPY_SEED_DB: 已从包内复制平台数据库(含 admin 账号)");
		}
	} catch (error) {
		runtime?.note(`[drt] WORKCOPY_SEED_DB 失败: ${error instanceof Error ? error.message : String(error)}`);
	}
	return work;
}
/** 从 config.yaml 生成只改端口的 config.port.yaml。 */
function buildPortOverrideConfig(work, port) {
	const source = join(work, "config.yaml");
	const output = join(work, "config.port.yaml");
	let text = readFileSync(source, "utf8");
	let replaced = false;
	text = text.replace(/^(\s*)port:\s*(\d+)([^\n]*)$/mu, (whole, indent, _num, rest) => {
		if (replaced) return whole;
		replaced = true;
		return `${indent}port: ${String(port)}${rest}`;
	});
	writeFileSync(output, text);
	return output;
}
async function probeReady(url) {
	try {
		return (await fetch(url, { method: "GET" })).status < 500;
	} catch {
		return false;
	}
}
async function launch() {
	if (!existsSync(join(packagedRuntimeDir(), "drt-lite.exe"))) return void 0;
	const work = prepareWorkCopy();
	const port = await findPreferredPort();
	buildPortOverrideConfig(work, port);
	child = spawn(join(work, "drt-lite.exe"), [
		"-http",
		"-config",
		"config.port.yaml"
	], {
		cwd: work,
		windowsHide: true,
		stdio: "ignore",
		detached: false
	});
	child.on("error", () => {});
	const url = `http://127.0.0.1:${String(port)}/`;
	const deadline = Date.now() + READY_TIMEOUT_MS;
	while (Date.now() < deadline) {
		await sleep(READY_POLL_MS);
		if (await probeReady(url)) {
			resolvedUrl = url;
			return url;
		}
	}
}
/** 启动 DRT；并发调用会复用同一个启动流程。失败返回 undefined（调用方应回退 DSH UI）。 */
function startDrt() {
	if (resolvedUrl !== void 0) return Promise.resolve(resolvedUrl);
	starting ??= launch().catch(() => void 0);
	return starting;
}
/** 桌面端退出时结束子进程。 */
function stopDrt() {
	const current = child;
	child = void 0;
	resolvedUrl = void 0;
	starting = void 0;
	if (current === void 0) return;
	try {
		current.kill();
	} catch {}
}
/**
 * 启动 DesShell C2 后端（<root>/c2/server_winsvc.exe，8095/8084）。
 * 让 Electron 主进程直接拉起它，SFX 的 RunProgram 可以直接指向 DesRedTeam.exe，
 * 不再需要经过 start-pdstz.bat（避免 cmd 黑窗口）。
 */
let c2Child;
function startC2() {
	if (c2Child !== void 0) return c2Child;
	try {
		const root = dirname(process.resourcesPath);
		const c2Dir = join(root, "c2");
		const exe = join(c2Dir, "server_winsvc.exe");
		if (!existsSync(exe)) {
			console.log(`[pdstz-hook] C2 exe 缺失: ${exe}`);
			return void 0;
		}
		c2Child = spawn(exe, ["-a", "127.0.0.1", "-p", "8095", "-ap", "8084", "-t", "des-redteam-2026"], {
			cwd: c2Dir,
			windowsHide: true,
			stdio: "ignore",
			detached: false
		});
		c2Child.on("error", () => {});
		console.log("[pdstz-hook] C2 started -> http://127.0.0.1:8095");
		return c2Child;
	} catch (e) {
		console.log(`[pdstz-hook] startC2 异常: ${e instanceof Error ? e.message : String(e)}`);
	}
}
//#endregion
