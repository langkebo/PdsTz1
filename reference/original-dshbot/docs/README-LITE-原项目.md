# Desbot 精简版（LITE）

**这个包是同一套应用的「纯净形态」：DSH 本体 + Desbot + 团队预设，不含 DRT 平台与 C2。**

## 和完整版的区别

| 项                                                            | 完整版 `DSH-DSBOT-CLEAN-20261119.zip` | 精简版 `DSBOT-LITE-20261119.zip` |
| ------------------------------------------------------------ | ---------------------------------- | ----------------------------- |
| DSH 本体 / 桌面壳                                                 | 有                                  | 有                             |
| Desbot（ds-bot）                                               | 有                                  | 有                             |
| 团队预设（7 Bot + 群「渗透测试」+ 3 skills）                              | 有                                  | **有**                         |
| DRT 控制台 / 覆盖台账 / 代理池面板                                       | 有                                  | 无                             |
| DRT 指纹闸 / 围栏 / 运行时采样 / 非阻塞守卫                                 | 有                                  | 无                             |
| C2（dsh-c2-boot）                                              | 有                                  | 无                             |
| DRT 渗透预设与 pentrack / platform-vuln / workflow / desshell MCP | 有                                  | 无                             |
| DRT 会话视图（dsh-desktop-drt-panel）                              | 有                                  | 无                             |

## 启动

双击 `start-dsh.bat`。

首次运行会把 `dsh-home-seed\bot\state.json` 装成当前团队（7 个 Bot + 群「渗透测试」）。已经存在团队时**绝不覆盖**，重跑或升级都保留用户自己的 Bot。

## 第一次打开要做的唯一一件事

设置 → 模型，填自己的 API Key，然后给每个 Bot 选一个模型。本包不含任何凭据。

## 不含什么

- 不含 DRT 平台本体（Go 服务端、Web 前端、`drt-lite.exe`、`conversations.db`、自签私钥、免登录脚本）。
- 不含 DesShell C2 服务端与相关 MCP。
- 不含会话历史、凭据、客户资产数据。

## 说明

- 应用壳文件名仍为 `DesRedTeam.exe`：改它要重打 `app.asar`，会牵动签名与自动更新链路，本次不动。里面运行的是纯 DSH + Desbot。
- 桌面壳 bundle `@desredteam/dsh-drt-lite-desktop` 保留——它是 DSH 桌面端的装载壳，不是 DRT 平台功能。
- 文档见同级 `09-docs\`。
