/* ===== PDSTZ_NOAUTH_STRIPPED (pdstz 无授权 / 无加密直通块, 2026-12-15) =====
 *
 * 整段替换原 VAULT_ADMISSION_V1 授权验证子系统：
 *   · 不请求任何授权/准入/心跳网络接口（零网络请求）
 *   · 不做 RSA 验签、机器指纹采集、凭据缓存、弹窗、等待/撤销循环
 *   · 不注入任何内置密钥，不设置任何加密资产环境变量，不引用随包密文资产
 *   · 技能仅由 DSH skill-filesystem 从 dsh-home/skills 明文目录发现（79 个）
 * 保留：MCP_AUTOWIRE / ensureMcpPatch（pentrack + platform-vuln）原样保留。
 */
const vaultRuntime = {
  note(msg) {
    try {
      console.log(String(msg));
    } catch {
    }
  }
};
const runtime = vaultRuntime;
const execFileSync = _vaultExecFileSync;
let drtWorkDirectory;

/** 授权准入闸已去除：不探测、不取密钥、不弹窗、不联网，返回 undefined。 */
async function applyVaultAdmissionGate(_backendUrl) {
  return void 0;
}

/** 主进程密钥缓冲已去除：始终返回 undefined，绝不向 harness 子进程注入任何密钥。 */
function mainProcessSeedHex() {
  return void 0;
}

/** 启动闸状态：无授权，恒为已放行。 */
const activation = "activated";
