/* === MCP_AUTOWIRE (照内测包 ensureMcpPatch) === */

const AUTOGEN_NOTE = "# 由 DSH Desktop 在启动时按当前机器路径自动生成 —— 请勿手工编辑。";

function pentrackDir() {
  const packaged = join(process.resourcesPath, "pentrack");
  if (app.isPackaged && existsSync(join(packaged, "mcp_server.py"))) return packaged;
  const development = join(app.getAppPath(), "pentrack");
  if (existsSync(join(development, "mcp_server.py"))) return development;
  const legacy = join(app.getPath("home"), "pentrack");
  if (existsSync(join(legacy, "mcp_server.py"))) return legacy;
  return void 0;
}

function resolvePythonExe() {
  const envPy = (process.env.DSH_PYTHON ?? process.env.PYTHON ?? "").trim();
  if (envPy && existsSync(envPy)) return envPy;
  const home = app.getPath("home");
  const localApp = process.env.LOCALAPPDATA ?? "";
  const cands = [];
  for (const embedded of [
    join(process.resourcesPath, "python", "python.exe"),
    join(app.getAppPath(), "python", "python.exe")
  ]) {
    if (existsSync(embedded)) cands.unshift(embedded);
  }
  for (const base of [
    localApp ? join(localApp, "Programs", "Python") : "",
    join(home, "AppData", "Local", "Programs", "Python")
  ]) {
    if (!base || !existsSync(base)) continue;
    try {
      for (const d of readdirSync(base)) {
        cands.push(join(base, d, "python.exe"));
      }
    } catch {
    }
  }
  cands.push(
    "C:\\Python312\\python.exe",
    "C:\\Python311\\python.exe",
    "C:\\Python310\\python.exe",
    "C:\\Python39\\python.exe",
    join(home, ".local", "bin", "python3.exe")
  );
  for (const dir of (process.env.PATH ?? "").split(";")) {
    if (!dir) continue;
    for (const exe of ["python.exe", "python3.exe"]) {
      const p = join(dir, exe);
      try {
        if (existsSync(p)) cands.push(p);
      } catch {
      }
    }
  }
  const existing = cands.filter((c) => {
    try {
      return existsSync(c);
    } catch {
      return false;
    }
  });
  const PROBE_LIMIT = 6;
  for (const c of existing.slice(0, PROBE_LIMIT)) {
    if (pythonHasMcp(c)) {
      runtime?.note(`[mcp] Python 探测命中（可 import mcp）: ${c}`);
      return c;
    }
  }
  const firstExisting = existing[0];
  if (firstExisting !== void 0) {
    runtime?.note(
      `[mcp] ⚠️ 前 ${Math.min(existing.length, PROBE_LIMIT)} 个 Python 候选均无法 import mcp；退回第一个候选（MCP 可能起不来）: ${firstExisting}`
    );
    return firstExisting;
  }
  return "python";
}

function pythonHasMcp(exe) {
  try {
    execFileSync(exe, ["-c", "import mcp.server.fastmcp"], {
      timeout: 8e3,
      stdio: "ignore",
      windowsHide: true
    });
    return true;
  } catch {
    return false;
  }
}

function ensureMcpPatch() {
  try {
    const pk = pentrackDir();
    if (!pk) {
      runtime?.note("[mcp] 未找到 pentrack 目录 → 跳过 MCP 装配（该功能不可用）");
      return;
    }
    const mcpServer = join(pk, "mcp_server.py").replace(/\\/g, "/");
    const pkDbDir = join(app.getPath("userData"), "harness", "pentrack");
    try {
      mkdirSync(pkDbDir, { recursive: true });
    } catch (error) {
      runtime?.note(
        `[mcp] ⚠️ 无法创建 pentrack 数据目录（回退包内，升级可能覆盖数据）: ${error instanceof Error ? error.message : String(error)}`
      );
    }
    const pkDb = join(pkDbDir, "pentrack.db").replace(/\\/g, "/");
    const runtimeDb = drtWorkDirectory !== void 0 ? join(drtWorkDirectory, "data", "conversations.db") : join(app.getPath("userData"), "drt-runtime", "data", "conversations.db");
    const platDb = existsSync(runtimeDb) ? runtimeDb : join(process.resourcesPath, "drt-runtime", "data", "conversations.db");
    const pyExe = resolvePythonExe();
    runtime?.note(`[mcp] 使用 Python 解释器: ${pyExe}`);
    const marker = "# MANAGED-BY-DESKTOP";
    const body = [
      marker,
      AUTOGEN_NOTE,
      "# 需要自定义时删除本行标记，文件将不再被覆盖。",
      "",
      "- insert:",
      "    - id: mcp-pentrack",
      "      name: '@deepseek-ai/dsh-mcp-client'",
      "      config:",
      "        serverName: pentrack",
      "        transport: stdio",
      `        command: ${pyExe}`,
      "        args:",
      `          - "${mcpServer}"`,
      "        env:",
      `          PENTRACK_DB: "${pkDb}"`,
      // ── 平台双写凭据（2026-09-19 补）────────────────────────────────
      //
      // 为什么必须在这里注入：`packages/dsh-pentest-store` 之外，pentrack 的
      // 双写（desredteam_sync）靠 `.drt_config.json` **或** 这几个环境变量
      // 拿凭据。而 `.drt_config.json` 被 package.json 的 filter 排除
      // （它含明文口令，不该随包分发）⇒ 客户机上 pentrack 根本不知道平台在哪。
      //
      // 后果（实测）：`enabled()` 返回 False，所有 `sync_*` **静默 return**，
      // 表现是"落库了但平台/画板都看不到"，且没有任何报错。
      //
      // 平台是与 Desktop 同机拉起的本机服务，地址固定 127.0.0.1:8080；
      // 凭据用 DRT 默认 admin/admin123。客户改过密码时，用自己那份
      // `.drt_config.json` 覆盖即可。
      //
      // ⚠️ 变量名必须用 `DESREDTEAM_*` —— 这是**运行中那份**
      // `core/desredteam_sync.py` 读的名字。
      // 参考包里 `core/drt_sync.py` 用的是另一套 `PENTRACK_DRT_*`，
      // 两者**不通用**；按前者写才生效（写错的表现同样是"静默不同步"）。
      `          DESREDTEAM_BASE_URL: "http://127.0.0.1:8080"`,
      `          DESREDTEAM_SYNC: "1"`,
      `          DESREDTEAM_TOKEN: ""`,
      // 画板镜像开关（默认开；排障时设 0 可整体跳过）
      `          PENTRACK_CANVAS_SYNC: "1"`,
      "",
      "    - id: mcp-platform-vuln",
      "      name: '@deepseek-ai/dsh-mcp-client'",
      "      config:",
      "        serverName: platform-vuln",
      "        transport: stdio",
      `        command: ${pyExe}`,
      "        args:",
      `          - "${join(pk, "platform_vuln_mcp.py").replace(/\\/g, "/")}"`,
      "        env:",
      `          PLATFORM_DB: "${platDb.replace(/\\/g, "/")}"`
    ].join("\n");
    const profileDir2 = join(dirname(process.resourcesPath), "dsh-home", "profiles", "desktop");
    const patchPath = join(profileDir2, "cordis.patch.yml");
    mkdirSync(profileDir2, { recursive: true });
    if (existsSync(patchPath)) {
      const old = readFileSync(patchPath, "utf8");
      if (old === body) return;
      const stripped = old.split("\n").filter((line) => !line.trim().startsWith("#")).join("\n").trim();
      const isBlankTemplate = stripped === "" || stripped === "[]";
      const isManaged = old.includes(marker) || old.includes(AUTOGEN_NOTE);
      if (!isManaged && !isBlankTemplate) {
        runtime?.note("[mcp] cordis.patch.yml 被手工改过（无 MANAGED 标记）→ 不覆盖");
        return;
      }
      if (!isManaged && isBlankTemplate) {
        runtime?.note("[mcp] cordis.patch.yml 是空白板 → 写入 MCP 配置");
      }
      if (isManaged && !old.includes(marker)) {
        runtime?.note("[mcp] cordis.patch.yml 缺 MANAGED 标记但含自动生成说明 → 视为受管，重写");
      }
    }
    writeFileSync(patchPath, body, "utf8");
    runtime?.note(
      `[mcp] 已装配 pentrack MCP（随包）: ${mcpServer}；平台DB=${platDb}；已下线: workflow-pipeline / desshell-c2（内侧版）`
    );
  } catch (error) {
    runtime?.note(
      `[mcp] 装配失败: ${error instanceof Error ? error.message : String(error)}`
    );
  }
}

