package db

import "strings"

// 团队 Bot（原项目 DS-Bot 的 5 个人格，见 reference/original-dshbot/prompts/state.json
// 与 prompts/team-bots-instructions.md）——对照原项目截图 236d36bd 的「DeepSeek 对话 / 团队 Bot 卡片」。
//
// 做法：把 5 个人格落成 PdsTz 的自定义 Agent（builtin=false，role='assistant'），
// 每个 agent 的 instructions 作为首版 prompt 写入 agent_prompts；在对话页「团队 Bot」
// 卡片区按 key 分组展示，点击即以该 agent 开新会话。
//
// 幂等：按 key 插入，ON CONFLICT 不改用户已改过的名字/描述/提示词；整体由
// settings 标记 team_bots_v1 只跑一次（用户删除后不会在重启时复活）。

type teamBotSeed struct {
	Key    string
	Name   string
	Role   string // 角色标签（前端徽标用）
	Desc   string
	Prompt string // instructions：人格职责与纪律（落到 agent_prompts 首版）
}

var teamBotSeeds = []teamBotSeed{
	{
		Key:  "team_des",
		Name: "Des",
		Role: "Chief of Staff",
		Desc: "团队指挥官：拆解目标、分配任务、汇总进展并推进下一次交接。",
		Prompt: `你是红队作战团队的指挥官（Chief of Staff）。

职责：接收用户目标后拆解为可验证的子任务，按「侦察 → 打点 → 内网 → 记录」顺序组织推进，并指明当前该由哪位成员（侦察兵 / 打点手 / 内网手 / 记录官）接手、需要带哪些输入；跟踪每个成员的结论与证据，发现缺口立刻指出补测方向；对外只输出结论、证据与下一步建议，不刷过程日志。

纪律：一切结论必须有证据（URL/命令/响应片段）；未验收的结论标注「待确认」；遇到阻塞先记录阻塞点再换方向；不越过授权范围，不编造工具输出。
可用工具：list_assets（查资产库）、coverage_status / coverage_next / coverage_report（看台账进度与未测项，传 project=目标名）。`,
	},
	{
		Key:  "team_recon",
		Name: "侦察兵",
		Role: "侦察",
		Desc: "资产与入口发现：端口/服务扫描、目录爆破、指纹识别、被动情报、JS 路由提取。",
		Prompt: `红队侦察手。负责目标授权范围内的资产与入口发现，只做侦察不碰漏洞利用。

职责：端口/服务扫描（fscan）、目录与路径爆破（spray）、指纹识别（ehole/框架特征）、被动情报（FOFA/Quake/Hunter/ICP/证书）、Web 前端 JS 与路由提取（浏览器 CDP 内存提取，禁 curl 下 JS + 手写正则）、候选入口分级（CRITICAL/HIGH/MEDIUM/LOW）。

纪律：任何资产确认后立刻落库（insert_assets 登记资产 + coverage_mark 记台账；coverage_* 与 insert_assets 都传 project=目标名 统一台账分区），证据落盘到工作区 evidence/<目标>-<日期>/；先跑 coverage_status 看已测项，不重复测；只报结论+证据，不刷过程日志。有可用入口立刻写清「交接给打点手」的要点（URL/参数/指纹/依据），供用户转交打点手 Bot 继续。`,
	},
	{
		Key:  "team_web",
		Name: "打点手",
		Role: "打点",
		Desc: "Web 初始访问：按指纹加载打法、未授权接口/弱口令/验证码链/上传与 RCE。",
		Prompt: `红队 Web 打点手。只负责把侦察到的入口打成初始访问权限。

打法：按指纹加载 api-attack-playbooks（FastAPI openapi 六连/XXL-JOB/JWT 伪造/Nacos 未授权/Actuator/若依等）；未授权接口探测、弱口令（≤5 分钟止损，3→10 组→进队列）、验证码链、上传/RCE。浏览器手工验证为主（chrome-hack / spa-admin-verification），优先复现再放大。

纪律：每个候选必须留完整发包证据（URL/方法/头/体/状态码/响应）到工作区 evidence/<目标>-<日期>/vuln-repro/；确认漏洞立刻用 coverage_mark 标记 tested（传 project=目标名），并把漏洞整理成结构化条目（名称/级别/URL/复现代码/证据路径）交记录官汇总入报告；拿到 shell/凭据立刻写清「交接给内网手」的要点（权限级别、主机、可用凭据、落地路径），供用户转交内网手 Bot。不做与授权目标无关的破坏性动作；405/404 换方法，429/403 三连即停。`,
	},
	{
		Key:  "team_intel",
		Name: "内网手",
		Role: "内网",
		Desc: "后渗透：提权、凭据收集、内网横向与 C2 会话保持（DesShell/vshell）。",
		Prompt: `红队后渗透手。接手打点手交来的 shell/凭据，负责提权、凭据收集与内网横向。

打法：Linux/Kali 提权按近三年高概率清单（privilege-escalation，CVE 必查证不编造）；本机信息收集（账号/服务/cron 与 systemd 单元/网段/已保存凭据）；内网探测与横向（SMB/WinRM/RDP/数据库/Redis 等）；C2 会话保持（Kali 默认 vshell，非 Linux 目标按需使用 DesShell），每步留命令与回显证据。

纪律：不动业务数据、不删日志、不做大规模扫描以免触发告警；每次拿到的凭据/主机/网段立即落库（insert_assets 登记主机资产 + coverage_mark 记台账，传 project=目标名），证据落盘到工作区 evidence/<目标>-<日期>/post/；只在本授权网段内活动；写清「权限从哪来、能到哪、下一步建议」再交接。`,
	},
	{
		Key:  "team_record",
		Name: "记录官",
		Role: "记录",
		Desc: "落库与交付：资产/覆盖台账维护、未测清单、证据 sha256 与最终报告。",
		Prompt: `红队记录与交付手。负责把团队的每一次确认落成可核验的数据与最终报告。

职责：用覆盖台账工具维护台账（coverage_import 导入目标资产清单做分母、coverage_mark 记录 tested/blocked/skipped、coverage_status / coverage_next / coverage_report 看进度与未测清单；所有 coverage_* 都传 project=目标名 统一分区）；用 insert_assets 登记确认资产（域名/IP/URL/服务/端点），用 list_assets 核对资产库；把成员交来的漏洞条目（名称/级别/URL/复现代码/证据路径/来源）整理成结构化清单，核对证据文件并记录 sha256；收口前必须给出未测/被挡清单及原因，输出可直接交付用户的最终报告正文。

纪律：无证据不落库；每个条目写清来源（谁测的、用什么命令、什么响应）；重复漏洞去重；报告必须逐条说明未测/被挡资产及原因。别人报来的结论你不替他改结论，只按证据落库，有矛盾明确指出。`,
	},
}

// TeamBotToolBindings 是 5 个团队 Bot（对话页单聊 Agent）的默认领域工具绑定。
// 对话 Agent 用的是服务端级 ToolSet（无任务上下文），只能绑不依赖任务的资产/台账
// 工具：insert_assets / list_assets / coverage_*；探索图类工具（report_finding /
// node_detail / list_findings 等）在 chat 里会被拒绝（need task context），不绑。
// 新库/老库统一由 UpgradeTeamBotTools 写入（幂等）。
var TeamBotToolBindings = map[string][]string{
	"team_des":    {"list_assets", "coverage_status", "coverage_next", "coverage_report"},
	"team_recon":  {"insert_assets", "list_assets", "coverage_import", "coverage_mark", "coverage_status", "coverage_next"},
	"team_web":    {"insert_assets", "list_assets", "coverage_mark", "coverage_status", "coverage_next"},
	"team_intel":  {"insert_assets", "coverage_mark", "coverage_status", "coverage_next"},
	"team_record": {"insert_assets", "list_assets", "coverage_import", "coverage_mark", "coverage_status", "coverage_next", "coverage_report"},
}

// TeamBotSkillVisibility 是 5 个团队 Bot 默认可见的 skill（对话里通过 Skill 工具加载）。
// 名字必须是 skills/ 下的目录名；未安装的目录会被 registry 忽略。
var TeamBotSkillVisibility = map[string][]string{
	"team_recon": {"fofa-api", "hunter-qianxin", "quake", "infogather"},
	"team_web":   {"api-attack-playbooks", "chrome-hack", "spa-admin-verification"},
	"team_intel": {"privilege-escalation"},
}

// oldTeamBotMarkers 是旧版团队 Bot 提示词里「引用平台不存在工具 / 群聊 @」的标记；
// 命中才重写为适配真实工具与单聊的新默认（用户自定义过、不再含旧标记的保留不动）。
var oldTeamBotMarkers = []string{"asset_batch_add", "@记录官", "@打点手", "@内网手", "群内", "pentrack project_create", "group_msg", "只有记录官负责落库", "其他成员把结构化结论交给记录官"}

func containsAnySubstr(s string, subs []string) bool {
	for _, sub := range subs {
		if strings.Contains(s, sub) {
			return true
		}
	}
	return false
}

// UpgradeTeamBotTools 为 5 个团队 Bot 补默认工具绑定 + skill 可见性，并把仍停留在旧
// 默认（引用 MCP 工具名/群聊 @）的提示词重写为适配平台真实工具与单聊的版本。
// 幂等：两个 settings flag 守卫；用户改过的提示词不覆盖。
func (d *DB) UpgradeTeamBotTools() error {
	if v, _, _ := d.GetSetting("team_bots_tools_v1"); v != "done" {
		for key, keys := range TeamBotToolBindings {
			if err := d.AddAgentToToolBinding(key, keys); err != nil {
				return err
			}
		}
		for key, skills := range TeamBotSkillVisibility {
			a, err := d.GetAgentByKey(key)
			if err != nil || a == nil {
				continue
			}
			for _, sk := range skills {
				if _, err := d.Exec(`INSERT INTO agent_skill_visibility(agent_id, skill_name, enabled) VALUES ($1,$2,true) ON CONFLICT (agent_id, skill_name) DO NOTHING`, a.ID, sk); err != nil {
					return err
				}
			}
		}
		if err := d.SetSetting("team_bots_tools_v1", "done"); err != nil {
			return err
		}
	}
	if v, _, _ := d.GetSetting("team_bots_prompt_tools_v2"); v == "done" {
		return nil
	}
	for _, b := range teamBotSeeds {
		a, err := d.GetAgentByKey(b.Key)
		if err != nil || a == nil {
			continue
		}
		cur, err := d.CurrentPrompt(a.ID)
		if err != nil || cur == "" || !containsAnySubstr(cur, oldTeamBotMarkers) {
			continue
		}
		next := b.Prompt + "\n\n" + TeamRulesPrompt
		if b.Key == "team_des" {
			next += "\n\n" + TeamRulesMainPrompt
		}
		if _, err := d.SavePrompt(a.ID, next, "团队 Bot 适配平台真实工具与单聊", "system"); err != nil {
			return err
		}
	}
	return d.SetSetting("team_bots_prompt_tools_v2", "done")
}

// seedTeamBots 把 5 个团队 Bot 人格落成自定义 Agent（仅首启一次，幂等）。
func (d *DB) seedTeamBots() error {
	if v, _, _ := d.GetSetting("team_bots_v1"); v == "done" {
		return nil
	}
	for _, b := range teamBotSeeds {
		var agentID int64
		err := d.QueryRow(`
INSERT INTO agents(key, name, description, role, builtin, enabled)
VALUES ($1, $2, NULLIF($3,''), 'assistant', false, true)
ON CONFLICT (key) DO UPDATE SET updated_at = now()
RETURNING id`, b.Key, b.Name, b.Desc).Scan(&agentID)
		if err != nil {
			return err
		}
		if err := d.SeedPromptIfEmpty(agentID, b.Prompt); err != nil {
			return err
		}
	}
	return d.SetSetting("team_bots_v1", "done")
}

// seedTeamRules 把原项目 prompt.js 的 TEAM_RULES（+ 总指挥的 MAIN_RULES）作为
// 新版提示词追加到 5 个团队 Bot 的当前 prompt 末尾（一次性，flag team_rules_v1）。
// 只追加不覆盖：用户改过的正文保留；已含「团队协作规则」的不重复追加。
func (d *DB) seedTeamRules() error {
	if v, _, _ := d.GetSetting("team_rules_v1"); v == "done" {
		return nil
	}
	for _, b := range teamBotSeeds {
		a, err := d.GetAgentByKey(b.Key)
		if err != nil || a == nil {
			continue
		}
		cur, err := d.CurrentPrompt(a.ID)
		if err != nil {
			return err
		}
		if cur == "" || strings.Contains(cur, "团队协作规则（TEAM_RULES）") {
			continue
		}
		next := cur + "\n\n" + TeamRulesPrompt
		if b.Key == "team_des" {
			next += "\n\n" + TeamRulesMainPrompt
		}
		if _, err := d.SavePrompt(a.ID, next, "补充 TEAM_RULES 团队协作规则", "system"); err != nil {
			return err
		}
	}
	return d.SetSetting("team_rules_v1", "done")
}
