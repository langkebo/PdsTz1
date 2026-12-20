/* === MCP_PASSTHROUGH_PDSTZ (无授权 / 随包 cordis 配置直通) === */
/**
 * pdstz 不使用上游/内测版 ensureMcpPatch 的自动改写逻辑：
 *   - 随包 dsh-home/profiles/desktop/cordis.patch.yml 已由 strip-vault-stage.mjs
 *     装配好 pentrack / platform-vuln / workflow / desshell 七个 MCP 条目；
 *   - 那段逻辑会整体重写该文件并丢掉 mcp-workflow；
   *   - 路径全部由宿主子进程的 DSH_* 环境变量提供，见 start() 的 env 注入。
 * 这里只做存在性检查与日志，绝不联网、不改文件。
 */
function ensureMcpPatch() {
  try {
    const patchPath = join(dirname(process.resourcesPath), "dsh-home", "profiles", "desktop", "cordis.patch.yml");
    if (!existsSync(patchPath)) {
      runtime?.note("[mcp] 随包 cordis.patch.yml 缺失（pdstz 不自动下载配置）");
      return;
    }
    const text = readFileSync(patchPath, "utf8");
    if (!text.includes("mcp-workflow")) {
      runtime?.note("[mcp] 随包 cordis.patch.yml 缺少 mcp-workflow 条目");
      return;
    }
    runtime?.note("[mcp] 使用随包 cordis.patch.yml（含 mcp-workflow），跳过自动装配");
  } catch (error) {
    runtime?.note(`[mcp] 检查失败(不阻断): ${error instanceof Error ? error.message : String(error)}`);
  }
}
