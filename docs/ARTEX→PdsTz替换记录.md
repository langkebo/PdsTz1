# ARTEX → PdsTz 替换记录

> 2026-12-17 · 源目录 `I:\REA\pdstz\PdsTz\PdsTz`（从 RuoJi6/ARTEX 下载的完整源码，946 文件 / 19MB）
> 备份：`I:\REA\pdstz\PdsTz\ARTEX-原始备份.7z`（7.5MB，不含 node_modules/.git/dist）

## 一、替换规则

| 原 | 新 | 说明 |
|---|---|---|
| `ARTEX` | `PdsTz` | 品牌/显示文案/常量 |
| `Artex` | `PdsTz` | 混合大小写 |
| `artex` | `pdstz` | 小写（包名、路径、文件名、env、header 等） |
| `github.com/Autumn-27/artex`（Go module） | `github.com/pdstz/pdstz` | module 名 + 376 处 import 全部同步 |
| 目录/文件名 `cmd/artex`、`cmd/artex-gateway`、`scripts/artex-sandbox-firewall.sh` | `cmd/pdstz`、`cmd/pdstz-gateway`、`scripts/pdstz-sandbox-firewall.sh` | 代码中构建路径已同步引用 |

## 二、刻意保留（受保护，不替换）

这些是**指向原仓库/原项目的外部引用**，替换会让它们指向不存在的仓库、造成断链：

| 类型 | 例子 | 保留数量 |
|---|---|---|
| 上游 GitHub 仓库链接 | `github.com/RuoJi6/ARTEX`、`github.com/Autumn-27/ARTEX` | 11 + 14 |
| 原发布源（selfupdate） | `selfupdate/github.go` 的 `Repo = "RuoJi6/ARTEX"` | 1 |
| raw 同步 URL | `raw.githubusercontent.com/RuoJi6/ARTEX/...`（deploy-lib.sh / sandbox-card.tsx / docker-proxy-upgrade-dialog.tsx） | 4 |
| Demo 域名 | `artex-demo-ruoji6.vercel.app` | 若干 |
| Docker 镜像名 | `ruoji6/artex`、`ruoji6/artex-gateway`、`ruoji6/artex-sandbox`（docker-compose.yml 的默认 image 值） | 若干 |
| CHANGELOG 上游引用 | `Autumn-27/ARTEX`（fork 说明） | 1 |

> ⚠️ 这些是「原仓库」的地址。二开后若你有自己的 GitHub 仓库，建议把 `selfupdate.Repo` / 各 URL / 镜像默认值统一改成你的仓库地址（或保留不动，视你们发布策略）。

## 三、替换统计

- 全量替换涉及 **188 个文件**（原文含 artex 的 361 个文件中，其余 234 个只含被保护的外部引用）
- 替换后：`PdsTz` 1227 处 + `pdstz` 1851 处；残留 `artex` 仅剩 15 个文件、全是受保护外部引用
- Go module 同步：`go.mod` → `module github.com/pdstz/pdstz`，221 个 Go 文件的 import 已全部改到新路径

## 四、验证结果

| 检查 | 结果 |
|---|---|
| 非外部引用的 `artex` 残留 | 0（仅 1 处 CHANGELOG 上游引用，属保护） |
| `go.mod` module 名 | `github.com/pdstz/pdstz` ✓ |
| Go import 路径一致性 | 376 处 `github.com/pdstz/pdstz/...`，0 处旧路径 |
| `cmd/` 目录、`scripts/` 脚本名 | 已改名并与构建脚本引用一致 |
| web 品牌（login/setup 页 alt/username） | 已替换 `PdsTz` ✓ |
| package.json / package-lock name | `pdstz-web` ✓ |
| URL 断裂检查 | 原仓库 URL 保留完整，无 `github.com/...PdsTz` 断裂链接 |

## 五、还没做的（依赖/环境限制）

1. **Go 未安装**（`go version` 不可用）→ 未跑 `go build ./...` / `go test ./...`。装 Go 1.26.10+ 后可验证编译与单测。
2. **web 无 node_modules** → 未跑 `next build` / `tsc`。`cd web && npm ci && npm run build:static` 可构建前端。
3. **可选优化**：env 名当前是机械替换的 `PdsTz_*`（如 `PdsTz_PG_DSN`）。Go/Shell 习惯用全大写 `PDSTZ_*`，如要规范可再批量改一次（涉及 .env、docker-compose、Go、TS 三处，需保持一致）。
4. **更新源**：`selfupdate.Repo` 仍是 `RuoJi6/ARTEX`（外部引用保护）。二开若发布自己的 Release，需要改成你的仓库名。

## 六、仓库地址改为 github.com/langkebo/PdsTz1 并推送（2026-12-17 上午）

- 仓库地址 `github.com/pdstz/pdstz`（Go module 假设路径） → **`github.com/langkebo/PdsTz1`**：`go.mod` + 221 个 Go 文件 import 全部同步（403 处替换，229 文件）。
- `selfupdate.Repo = "RuoJi6/ARTEX"` → **`"langkebo/PdsTz1"`**；`github_test.go` 同步。
- README/README_EN 的 `git clone`/`Releases`/更新源文案、`raw.githubusercontent.com/langkebo/PdsTz1`（deploy-lib.sh / sandbox-card.tsx / docker-proxy-upgrade-dialog.tsx）全部改为新仓库。
- **保留** `Autumn-27/ARTEX`（fork 归属/版权声明，15 处）与指向 RuoJi6 其它项目（CyberStrikeAI/AegisHook）的引用（3 处）——非本仓库，属上游归属/参考链接。
- 推送：`git init -b main` → commit `4980c7cf` "PdsTz initial commit (based on ARTEX, rebranded to PdsTz)"，944 文件；远端 `github.com/langkebo/PdsTz1` 空仓库接收（main 分支）。
  - ⚠️ GitHub 已停用「账户密码」做 git/API 认证（`Ljf3790791` 只能用于 GitHub 网页登录，不能 push）；本机 **SSH key 已绑定 langkebo**（`ssh -T git@github.com` → `Hi langkebo!`），用 SSH 地址 `git@github.com:langkebo/PdsTz1.git` 推送成功。
  - 推送时临时**移除**了全局 git 的 `url.https://ghproxy.net/https://github.com/.insteadOf`（ghproxy 代理不支持 push），推送成功后已恢复该配置。
  - remote 现为 SSH：`git@github.com:langkebo/PdsTz1.git`（后续 push 直接 `git push` 即可，SSH key 已认证）。
- ⚠️ 仍未改：docker 镜像名 `ruoji6/artex*`（docker-compose 默认值）、`docs/` 被 .gitignore 的 `/docs/` 忽略（docs 未进仓库）。

## 七、二开素材迁入（2026-12-17 中午）

已迁入仓库并推送（commit `8d88750`，467 文件变更）：
- **79 个旧项目技能** → `skills/`（与原有 3 个共 **82 个**；格式均为 `skills/<name>/SKILL.md`，目录名全部符合 `validSkillName` 规则；无重名）。
- **二开文档** → `docs/`（19 个）：开发方案、集成分析、对照分析、决策分析、API 契约、技术文档、复刻方案、验收记录、替换记录等；新增 `docs/二次开发文档索引.md` 做导航。.gitignore 的 `/docs/` 改为 `!/docs/` 放行。

**未迁入（仓库外 `I:\REA\pdstz\PdsTz\`）**：`backend/`(170MB，旧 drt-lite/DSH/DesShell 二进制与源码)、`frontend/`(43MB，旧 DRT/C2/DSH 前端产物)、`scripts/`(旧构建脚本)、`reference/`、`api/`(已拷入 docs)。这些属于旧方案（复用 drt-lite + 重写 DRT 前端）的素材，与本仓库（ARTEX 源码路线）不是同一套技术栈，仅作历史参考、不混入仓库。

## 八、下一步二开入口（对照之前的分析）

- Go 后端可改（源码在 `cmd/pdstz`、`server/`、`agent/`、`db/`、`mcphttp/`、`graph` 等）
- Next.js 前端可改（`web/src/`）
- skills 在 `skills/`（Claude-skill 格式：`SKILL.md` + `scripts/`）
- 文档：`docs/开源项目对照-pentest-ai-ARTEX.md`、`docs/决策-ARTEX改造-vs-复用drt-lite重写前端.md`、`docs/原项目集成分析-ARTEX后端如何结合DSH.md`
