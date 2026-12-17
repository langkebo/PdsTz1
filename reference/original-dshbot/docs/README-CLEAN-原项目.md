# DSH + DS-Bot 精简交付版（2026-11-19）

本包只含 **DeepSeek Harness（DSH）桌面端 + DS-Bot 插件 + 本群二开产出的插件**。
**不含 DRT 平台**（Go 服务、drt-lite.exe、DesShell C2、渗透工作流工具）以及任何会话记录与凭据。

## 一、启动

双击 `start-dsh.bat`（**不要**直接双击 `DesRedTeam.exe`）。

启动器做了三件事，缺一不可：
1. 把 `DSH_HOME` 钉到本包的 `dsh-home\`，与机器上其他 dsh 实例完全隔离；
2. 清空 `ELECTRON_RUN_AS_NODE`（否则 Electron 会当纯 Node 跑，静默退出不弹窗）；
3. 以 `DSH_HOME` 为根启动 Electron 壳。

首次启动后需要在界面里配置自己的模型 API Key（本包**不含任何凭据**）。

## 二、已装插件清单

| 插件 | 职责 |
|---|---|
| `ds-bot` | DS-Bot 本体：Bot 团队、私聊/群聊、Bot 间消息、长会话 parts（checkpoint/handoff） |
| `dsh-synapse` | DRT Mode 画板（`/synapse/`），攻击链路视图与会话同步 |
| `@desredteam/dsh-pentest` | 渗透预设（agent preset + 工具集） |
| `@desredteam/dsh-drt-lite-desktop` | 侧栏品牌 logo（v2 判据：只碰品牌座，不碰员工卡） |
| `dsh-drt-console` | DRT 控制台面板（`/drt-console/`）：资产覆盖 / 围栏规则 / 代理池三页签 |
| `dsh-drt-coverage` | 资产覆盖台账（`coverage/projects.json`）与工具 |
| `dsh-drt-proxy` | 代理池状态页（`/drt-proxy/`） |
| `dsh-drt-proxy-ctl` | 代理池控制面透传路由（`/drt-proxy/api/ctl/*`） |
| `dsh-drt-proxy-tools` | 代理池工具（`proxy_upstreams` / `proxy_health` / `proxy_events`） |
| `dsh-drt-runtimestats` | 运行时采样（堆用量、事件循环延迟） |
| `dsh-drt-fpguard3` | 出站指纹闸：阻止出站内容携带平台标识 |

`dsh-drt-fence` **未安装**（只取回了源码，见源码包）。它带命令拦截与路径闸，会锁工具链；
其中真正需要的「指纹闸」已拆成上面的 `fpguard3` 单独提供。

## 三、被剔除的内容（以及为什么）

| 剔除项 | 原体积 | 原因 |
|---|---|---|
| `c2\` | 50.8 MB | DesShell C2 服务端，属于 DRT 平台能力 |
| `resources\drt-runtime\` | 64.5 MB | DRT 平台运行时（含 `drt-lite.exe`） |
| `resources\workflow\` | 39.4 MB | DRT 渗透工作流工具 |
| `resources\desshell\`、`resources\pentrack\` | 1 MB | DRT 工具与知识库 |
| `dsh-home\sessions\` | 1,007 MB | **会话历史（隐私）** |
| `dsh-home\bot\`、`attachments\`、`storages\` | 37 MB | Bot 工作区与会话库（隐私） |
| `dsh-home\vault-assets\` | 7.2 MB | 凭据/资产保险库 |
| `dsh-home\.credentials.yaml` | — | **模型 API Key（凭据）** |
| `dsh-home\logs\` | 1.3 MB | 运行日志 |

## 四、体积与结构

约 1.5 GB / 23,555 个文件：

```
DesRedTeam.exe          234.9 MB   Electron 壳（DSH 桌面端）
resources\              775.3 MB   app.asar(DSH 本体) + runtime
locales\                 48.3 MB
dsh-home\               354.6 MB   profiles(插件) + dsh-runtimes(node/python) + vendor
```

## 五、注意

- 本包**不能**直接连 DRT 平台：`/drt-console/` 里的「代理池」页签需要本机另起一个代理池引擎
  （POC 引擎与验收脚本在源码包的 `08-plugin-work\poc\`）。
- 资产覆盖台账里会带少量历史数据（`dsh-home\coverage`、`fence`），是演示用样本，可自行清空。
- 需要重装或回滚插件：`dsh-home\profiles\desktop\cordis.patch.yml` 是唯一的插件注册表，
  同目录留有多个 `.bak-*` 备份。

