/* ===== VAULT_ADMISSION_V1 — STRIPPED / PASSTHROUGH (授权验证子系统已剥离) =====
 *
 * 2026-12-15 变更：整段剥离原 VAULT_ADMISSION_V1 授权验证子系统：
 *   · 不再请求 /api/entrance/status、/api/seed、/api/heartbeat（零网络请求）
 *   · 不再做 RSA-SHA256 验签、机器指纹取 seed、safeStorage 凭据缓存
 *   · 不再有账号密码弹窗 / 准入等待循环 / 技能库自检弹窗 / 撤销回调
 * 所有验证点直接放行，保留：
 *   · 内置 32B universal seed 注入主进程 → mainProcessSeedHex() 交给 harness
 *     子进程（环境变量 DSH_VAULT_SEED_HEX + DSH_VAULT_SEED_P0=1）
 *   · DSH_VAULT_ASSETS 指向随包 resources/vault-assets，vault-skills / vault-fs
 *     照常解密 skills.enc（79 技能），与 dsh-home/skills 明文互为兜底
 *   · MCP_AUTOWIRE / ensureMcpPatch（pentrack + platform-vuln MCP）原样保留
 */
const __VAULT_BUILTIN_SEED_HEX = "4f42168b80d5c23bd625f7e8d1342a08bf1fe55dbf8dd5bd249a1644d42b1c6e";

const vaultRuntime = {
  note(msg) {
    const line = String(msg);
    try {
      console.log(line);
    } catch {
    }
    try {
      const d = join(app.getPath("userData"), "logs");
      mkdirSync(d, { recursive: true });
      appendFileSync(join(d, "vault.log"), line + String.fromCharCode(10));
    } catch {
    }
  }
};
const runtime = vaultRuntime;

/** 主进程 seed 缓冲：applyVaultAdmissionGate 注入，mainProcessSeedHex() 读出给 harness 子进程。 */
let mainProcessSeed = void 0;

function setMainProcessSeed(buf) {
  mainProcessSeed = buf === void 0 ? void 0 : Buffer.from(buf);
}

function mainProcessSeedHex() {
  if (mainProcessSeed === void 0 || mainProcessSeed.length !== 32) return void 0;
  return mainProcessSeed.toString("hex");
}

let cachedVaultSkillsMod;
let vaultSkillsProbe;
let drtWorkDirectory;

function vaultAssetsPath() {
  const packaged = join(process.resourcesPath, "vault-assets");
  if (app.isPackaged && existsSync(packaged)) return packaged;
  const development = join(app.getAppPath(), "desktop-vault", "out");
  if (existsSync(development)) return development;
  return void 0;
}

function loadVaultSkillsModule() {
  if (cachedVaultSkillsMod !== void 0) return cachedVaultSkillsMod;
  if (vaultSkillsProbe !== void 0 && vaultSkillsProbe.startsWith("unavailable")) return void 0;
  const candidates = [
    { label: "createRequire(__filename)", make: () => createRequire(__filename) },
    {
      label: "createRequire(app.getAppPath())",
      make: () => createRequire(join(app.getAppPath(), "package.json"))
    },
    {
      label: "createRequire(resourcesPath/app)",
      make: () => createRequire(join(process.resourcesPath, "app", "package.json"))
    }
  ];
  const tried = [];
  for (const candidate of candidates) {
    try {
      const mod = candidate.make()("dsh-desktop-vault-skills");
      if (typeof mod.VaultSkillProvider?.setInMemorySeed === "function") {
        cachedVaultSkillsMod = mod;
        vaultSkillsProbe = `ok via ${candidate.label}`;
        return cachedVaultSkillsMod;
      }
      tried.push(`${candidate.label}: setInMemorySeed 不存在`);
    } catch (error) {
      tried.push(`${candidate.label}: ${error instanceof Error ? error.message : String(error)}`);
    }
  }
  vaultSkillsProbe = `unavailable (${tried.join(" | ")})`;
  return void 0;
}

/**
 * 授权闸 —— 已剥离为直通：不探测、不弹窗、不联网。
 * 直接注入内置 seed，并把随包 vault-assets 目录交给 harness（DSH_VAULT_ASSETS）。
 */
async function applyVaultAdmissionGate(backendUrl) {
  const source = vaultAssetsPath();
  if (source === void 0) {
    vaultRuntime.note("[vault] 未随包分发 vault-assets → 技能库不可用（授权已剥离，无弹窗）");
    return void 0;
  }
  const seedBuf = Buffer.from(__VAULT_BUILTIN_SEED_HEX, "hex");
  setMainProcessSeed(seedBuf);
  let injected = false;
  try {
    const impl = loadVaultSkillsModule();
    if (impl?.VaultSkillProvider?.setInMemorySeed !== void 0) {
      injected = impl.VaultSkillProvider.setInMemorySeed(seedBuf) === true;
    }
  } catch {
  }
  vaultRuntime.note(
    `[vault] 授权验证已剥离(直通) | assets=${source} | 内置seed注入=${String(injected)} | 无网络/无弹窗`
  );
  return source;
}
