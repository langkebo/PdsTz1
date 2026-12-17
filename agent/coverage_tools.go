package agent

// 覆盖台账工具（coverage_import / coverage_mark / coverage_status / coverage_next / coverage_report）
// ——对照 DSH 插件 dsh-drt-coverage 的 5 个工具，落 PdsTz 的 coverage_assets/coverage_tests 表。
//
// 工具在 ToolSet 上有 AssetStore 时可用（用 coverageLedger 取 DB）；taskID 不参与：
// 台账按 project 分区（默认用任务名/项目名），由模型传入。

import (
	"context"
	"encoding/json"
	"fmt"
	"path/filepath"
	"sort"
	"strings"

	actool "github.com/Autumn-27/norma/tool"
	"github.com/langkebo/PdsTz1/db"
)

// ledger 返回覆盖台账 store（AssetStore 未初始化时返回 nil）。
func (t *ToolSet) ledger() *db.CoverageLedgerStore {
	if t.as == nil {
		return nil
	}
	return t.as.CoverageLedger()
}

// defaultLedgerProject 在模型没传 project 时回退到任务名/「default」。
func (t *ToolSet) defaultLedgerProject() string {
	if t.operatorGoal != "" {
		return t.operatorGoal
	}
	if t.taskID > 0 {
		return fmt.Sprintf("task-%d", t.taskID)
	}
	return "default"
}

func (t *ToolSet) coverageImport() actool.CoreTool {
	return writeTool(
		"coverage_import",
		"导入客户/目标的资产清单（覆盖台账的分母，幂等去重）。assets 支持裸字符串（自动推断类型）或 {type,value,group,note}。\n"+
			"同一项目重复导入只补新增，不覆盖已有测试记录。返回 {added, dup, total, tested, untested, tested_rate, by_type}。",
		obj(map[string]any{
			"project": str("项目/客户名，作为台账分区键（可选，默认当前任务）"),
			"assets": map[string]any{
				"type":        "array",
				"description": "资产数组：字符串或 {type,value,group,note}",
				"items":       map[string]any{"type": []string{"string", "object"}},
			},
			"source": str("来源（fofa/手工/客户提供/子域枚举…），仅记录用"),
			"group":  str("默认分组（如 业务系统/边缘/内网），可被单项覆盖"),
		}, "assets"),
		func(_ context.Context, in json.RawMessage) (actool.Result, error) {
			lg := t.ledger()
			if lg == nil {
				return actool.Errorf("coverage_import 未启用: AssetStore 未初始化"), nil
			}
			var a struct {
				Project string            `json:"project"`
				Assets  []json.RawMessage `json:"assets"`
				Source  string            `json:"source"`
				Group   string            `json:"group"`
			}
			if err := json.Unmarshal(in, &a); err != nil {
				return actool.Errorf("参数解析失败: " + err.Error()), nil
			}
			proj := strings.TrimSpace(a.Project)
			if proj == "" {
				proj = t.defaultLedgerProject()
			}
			items := make([]db.LedgerAssetInput, 0, len(a.Assets))
			for _, raw := range a.Assets {
				var s string
				if err := json.Unmarshal(raw, &s); err == nil {
					items = append(items, db.LedgerAssetInput{Value: s})
					continue
				}
				var it db.LedgerAssetInput
				if err := json.Unmarshal(raw, &it); err == nil {
					items = append(items, it)
				}
			}
			added, dup, err := lg.CoverageImport(proj, a.Source, a.Group, items)
			if err != nil {
				return actool.Errorf(err.Error()), nil
			}
			sum, _ := lg.CoverageSummary(proj)
			return jsonResult(map[string]any{
				"project": proj, "added": added, "dup": dup,
				"total": sum.Total, "tested": sum.Tested, "untested": sum.Untested, "tested_rate": sum.TestedRate,
				"by_type": sum.ByType,
			})
		},
	)
}

func (t *ToolSet) coverageMark() actool.CoreTool {
	return writeTool(
		"coverage_mark",
		"标记资产已测/阻塞/跳过（测一个记一个）。status: tested(已测完，可含结论) / blocked(被挡，必须写 note) / skipped(主动跳过，必须写 note)。\n"+
			"targets 支持 [\"example.com\",\"1.2.3.4:80\"] 或 [\"type:value\"]。每次调用追加一条测试记录（时间/结果/证据），不覆盖历史。\n"+
			"evidence_file 传证据文件路径时落库前算 sha256 绑定；没有证据文件的记录如实计为 unhashed。",
		obj(map[string]any{
			"project":  str("项目/客户名（可选，默认当前任务）"),
			"targets":  map[string]any{"type": "array", "items": map[string]any{"type": "string"}, "description": "资产值或 type:value"},
			"status":   map[string]any{"type": "string", "enum": []string{"tested", "blocked", "skipped"}},
			"result":   str("结论一句话（如 无未授权/存在未授权用户列表/仅指纹）"),
			"evidence": str("证据（命令或响应摘要，落盘路径优先）"),
			"evidence_file": map[string]any{
				"type": []string{"string", "array"},
				"description": "证据文件路径（可多个）。落库时算 sha256 绑定，供事后校验；文件不存在不阻断，只记 error。",
			},
			"note": str("blocked/skipped 必填原因"),
		}, "targets", "status"),
		func(_ context.Context, in json.RawMessage) (actool.Result, error) {
			lg := t.ledger()
			if lg == nil {
				return actool.Errorf("coverage_mark 未启用: AssetStore 未初始化"), nil
			}
			var a struct {
				Project      string          `json:"project"`
				Targets      []string        `json:"targets"`
				Status       string          `json:"status"`
				Result       string          `json:"result"`
				Evidence     string          `json:"evidence"`
				EvidenceFile json.RawMessage `json:"evidence_file"`
				Note         string          `json:"note"`
			}
			if err := json.Unmarshal(in, &a); err != nil {
				return actool.Errorf("参数解析失败: " + err.Error()), nil
			}
			proj := strings.TrimSpace(a.Project)
			if proj == "" {
				proj = t.defaultLedgerProject()
			}
			files := parseCoverageEvidenceFiles(a.EvidenceFile)
			evs := make([]db.LedgerEvidence, 0, len(files))
			errs := make([]string, 0)
			for _, f := range files {
				ev, err := db.HashEvidenceFile(f)
				if err != nil {
					errs = append(errs, f+": "+err.Error())
					continue
				}
				evs = append(evs, ev)
			}
			if len(evs) == 0 {
				evs = nil
			}
			hit, miss, err := lg.CoverageMark(proj, a.Targets, a.Status, a.Result, a.Evidence, a.Note, evs)
			if err != nil {
				return actool.Errorf(err.Error()), nil
			}
			sum, _ := lg.CoverageSummary(proj)
			return jsonResult(map[string]any{
				"project": proj, "status": a.Status, "hit": hit, "miss": miss,
				"tested": sum.Tested, "total": sum.Total, "tested_rate": sum.TestedRate, "untested": sum.Untested,
				"evidence_hashes": len(evs), "evidence_errors": errs,
			})
		},
	)
}

// parseCoverageEvidenceFiles 解析 evidence_file（字符串或数组，支持 "path | 说明"）。
func parseCoverageEvidenceFiles(raw json.RawMessage) []string {
	if len(raw) == 0 || string(raw) == "null" {
		return nil
	}
	var one string
	if err := json.Unmarshal(raw, &one); err == nil {
		return splitEvidenceOne(one)
	}
	var arr []string
	if err := json.Unmarshal(raw, &arr); err == nil {
		out := make([]string, 0, len(arr))
		for _, s := range arr {
			out = append(out, splitEvidenceOne(s)...)
		}
		return out
	}
	return nil
}

func splitEvidenceOne(s string) []string {
	s = strings.TrimSpace(s)
	if s == "" {
		return nil
	}
	if i := strings.Index(s, "|"); i >= 0 {
		s = strings.TrimSpace(s[:i])
	}
	if s == "" {
		return nil
	}
	if !filepath.IsAbs(s) {
		if abs, err := filepath.Abs(s); err == nil {
			s = abs
		}
	}
	return []string{s}
}

func (t *ToolSet) coverageStatus() actool.CoreTool {
	return readTool(
		"coverage_status",
		"查看覆盖台账：总数/已测/未测/阻塞/跳过 + 覆盖率 + 按类型与分组分解 + 证据可校验率。\n"+
			"project 留空则列出所有项目概览。开打前先看这个，别重复测已测资产。verify=true 时逐条重算证据 sha256（读盘，慢）。",
		obj(map[string]any{
			"project": str("项目/客户名；留空则列出所有项目概览"),
			"verify":  map[string]any{"type": "boolean", "description": "true 时逐条重算证据 sha256；false 只看可校验率"},
		}),
		func(_ context.Context, in json.RawMessage) (actool.Result, error) {
			lg := t.ledger()
			if lg == nil {
				return actool.Errorf("coverage_status 未启用: AssetStore 未初始化"), nil
			}
			var a struct {
				Project string `json:"project"`
				Verify  bool   `json:"verify"`
			}
			_ = json.Unmarshal(in, &a)
			proj := strings.TrimSpace(a.Project)
			if proj == "" {
				ps, err := lg.CoverageProjects()
				if err != nil {
					return actool.Errorf(err.Error()), nil
				}
				if len(ps) == 0 {
					return actool.Text("还没有任何项目。先用 coverage_import 导入资产。"), nil
				}
				lines := make([]string, 0, len(ps))
				for _, p := range ps {
					lines = append(lines, fmt.Sprintf("- %s: 总%d 已测%d 未测%d 覆盖率%.1f%% 证据可校验%d/%d",
						p.Project, p.Total, p.Tested, p.Untested, p.TestedRate, p.WithHash, p.Tests))
				}
				return actool.Text(fmt.Sprintf("覆盖台账（%d 个项目）\n%s", len(ps), strings.Join(lines, "\n"))), nil
			}
			sum, err := lg.CoverageSummary(proj)
			if err != nil {
				return actool.Errorf(err.Error()), nil
			}
			if sum.Total == 0 {
				return actool.Text(fmt.Sprintf("ERROR: 项目 %s 不存在。先用 coverage_import 导入。", proj)), nil
			}
			var b strings.Builder
			fmt.Fprintf(&b, "项目 %s\n总资产 %d / 已测 %d / 未测 %d / 阻塞 %d / 跳过 %d → 覆盖率 %.1f%%\n",
				proj, sum.Total, sum.Tested, sum.Untested, sum.Blocked, sum.Skipped, sum.TestedRate)
			fmt.Fprintf(&b, "按类型:\n%s\n按分组:\n%s\n", fmtBreakdown(sum.ByType), fmtBreakdown(sum.ByGroup))
			fmt.Fprintf(&b, "证据可校验率 %.1f%%（%d/%d 条测试带 sha256 绑定，附件 %d）\n", sum.VerifiableRate, sum.WithHash, sum.Tests, sum.Attachments)
			if sum.Unhashed > 0 {
				fmt.Fprintf(&b, "  unhashed %d 条（未传 evidence_file，不算错，但不进可独立校验）\n", sum.Unhashed)
			}
			if a.Verify {
				ver, err := lg.CoverageVerify(proj)
				if err == nil && ver != nil {
					fmt.Fprintf(&b, "  本次重算：ok=%d 篡改=%d 丢失=%d 无哈希=%d\n", ver.OK, ver.Mismatch, ver.Missing, ver.Unhashed)
					for i, bad := range ver.Bad {
						if i >= 5 {
							break
						}
						fmt.Fprintf(&b, "    - %s [%s] %s\n", bad.Asset, bad.State, bad.Path)
					}
				}
			} else {
				b.WriteString("  （加 verify=true 逐条重算 sha256，可发现被改/丢失）\n")
			}
			return actool.Text(b.String()), nil
		},
	)
}

func fmtBreakdown(m map[string]db.LedgerBreakdown) string {
	if len(m) == 0 {
		return "  (空)"
	}
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	sort.Slice(keys, func(i, j int) bool {
		if m[keys[i]].Total != m[keys[j]].Total {
			return m[keys[i]].Total > m[keys[j]].Total
		}
		return keys[i] < keys[j]
	})
	var b strings.Builder
	for i, k := range keys {
		v := m[k]
		if i > 0 {
			b.WriteString("\n")
		}
		fmt.Fprintf(&b, "  %s: 总%d 已测%d 未测%d 阻塞%d 跳过%d (%.1f%%)", k, v.Total, v.Tested, v.Untested, v.Blocked, v.Skipped, v.TestedRate)
	}
	return b.String()
}

func (t *ToolSet) coverageNext() actool.CoreTool {
	return readTool(
		"coverage_next",
		"取未测资产清单（按类型/分组过滤，默认 20 条），用来决定下一步打谁；收口前用它确认没有遗漏。\n"+
			"includeBlocked=true 时把 blocked 也列出来（重试候选）。",
		obj(map[string]any{
			"project":        str("项目/客户名（可选，默认当前任务）"),
			"limit":          intp("默认 20，上限 50"),
			"type":           str("只看某类型，如 domain/ip/url"),
			"group":          str("只看某分组"),
			"includeBlocked": map[string]any{"type": "boolean", "description": "true 时把 blocked 也列出来（重试候选）"},
		}),
		func(_ context.Context, in json.RawMessage) (actool.Result, error) {
			lg := t.ledger()
			if lg == nil {
				return actool.Errorf("coverage_next 未启用: AssetStore 未初始化"), nil
			}
			var a struct {
				Project        string `json:"project"`
				Limit          int    `json:"limit"`
				Type           string `json:"type"`
				Group          string `json:"group"`
				IncludeBlocked bool   `json:"includeBlocked"`
			}
			_ = json.Unmarshal(in, &a)
			proj := strings.TrimSpace(a.Project)
			if proj == "" {
				proj = t.defaultLedgerProject()
			}
			limit := a.Limit
			if limit <= 0 {
				limit = 20
			}
			if limit > 50 {
				limit = 50
			}
			assets, total, err := lg.CoverageNext(proj, strings.TrimSpace(a.Type), strings.TrimSpace(a.Group), a.IncludeBlocked, limit)
			if err != nil {
				return actool.Errorf(err.Error()), nil
			}
			sum, _ := lg.CoverageSummary(proj)
			lines := make([]string, 0, len(assets))
			for i, x := range assets {
				grp := ""
				if x.Group != "" {
					grp = " (" + x.Group + ")"
				}
				blk := ""
				if x.Status == "blocked" {
					blk = " [blocked]"
				}
				lines = append(lines, fmt.Sprintf("%d. [%s] %s%s%s", i+1, x.Type, x.Value, grp, blk))
			}
			body := "(无未测资产)"
			if len(lines) > 0 {
				body = strings.Join(lines, "\n")
			}
			return actool.Text(fmt.Sprintf("未测 %d 条（显示 %d 条；覆盖 %d/%d = %.1f%%）\n%s",
				total, len(assets), sum.Tested, sum.Total, sum.TestedRate, body)), nil
		},
	)
}

func (t *ToolSet) coverageReport() actool.CoreTool {
	return readTool(
		"coverage_report",
		"出覆盖度 Markdown 报告（含未测清单、阻塞清单与每资产最后一次结论），可直接进交付报告附录。\n"+
			"verify=true 时逐条重算证据 sha256，并在报告中列出被改/丢失清单。",
		obj(map[string]any{
			"project": str("项目/客户名（可选，默认当前任务）"),
			"verify":  map[string]any{"type": "boolean", "description": "true 时逐条重算证据 sha256 并在报告中列出被改/丢失清单"},
		}),
		func(_ context.Context, in json.RawMessage) (actool.Result, error) {
			lg := t.ledger()
			if lg == nil {
				return actool.Errorf("coverage_report 未启用: AssetStore 未初始化"), nil
			}
			var a struct {
				Project string `json:"project"`
				Verify  bool   `json:"verify"`
			}
			_ = json.Unmarshal(in, &a)
			proj := strings.TrimSpace(a.Project)
			if proj == "" {
				proj = t.defaultLedgerProject()
			}
			md, err := lg.CoverageReport(proj, a.Verify)
			if err != nil {
				return actool.Errorf(err.Error()), nil
			}
			return actool.Text(md), nil
		},
	)
}
