package server

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"sort"
	"strings"
	"sync/atomic"
	"time"

	actool "github.com/Autumn-27/norma/tool"
	"github.com/langkebo/PdsTz1/agent"
	"github.com/langkebo/PdsTz1/db"
)

// 对话层「二开/团队协作」子代理分派工具（P2-13d，对应
// docs/DSBOT-TEAM-PRESETS.md §7 的二开协作团队与 docs/优化方案-2026-12-18.md 问题 14）。
//
// 背景：PdsTz 对话页的团队 Bot 是「单聊」的自定义 Agent，没有 DSH Bot 群那种
// message_bot / @Name 消息总线，而 spawn_task 是渗透任务工作流（绑定在 auto 上），
// 不能拿来做团队内分派。此前 team_dev_lead 的提示词写着「指派 team_dev_dsh /
// team_dev_app」，但运行时没有任何分派工具，模型只能回复「没有独立子代理进程可以
// 分派（工具里没有 spawn_task）」。
//
// 这里提供真实的子代理分派：绑定到 team_dev_lead 的 delegate_agent 工具，会用目标
// Agent 自己的提示词、技能/MCP 与工具绑定，在独立子会话里跑一轮，把过程步骤实时
// 写入父对话的活动流（worker=目标 agent key），并把最终结论返回给主控汇总。
//
// 约束：只允许一层分派（子代理不能再分派，避免递归/循环）；目标必须是非内置、已启用
// 且不是调用者自身的自定义 Agent；沿用父对话选择的 LLM profile，按目标 Agent 的
// max_turns/run_seconds 限额（并设上限），父对话停止/取消会一并中断子代理。

const (
	delegateAgentToolName  = "delegate_agent"
	delegateDefaultMaxTurn = 20
	delegateMaxTurnsCap    = 60
	delegateMaxDuration    = 10 * time.Minute
	delegateResultCap      = 16000
)

var delegateSeq atomic.Int64

type delegateParentKey struct{}
type delegateDepthKey struct{}

// delegateParent carries the parent chat conversation context into tool execution
// so delegated sub-agents can stream their steps into the same activity stream.
type delegateParent struct {
	convID    int64
	profileID *int64
	sessionID string
}

func withDelegateParent(ctx context.Context, p delegateParent) context.Context {
	return context.WithValue(ctx, delegateParentKey{}, p)
}

func delegateParentFrom(ctx context.Context) (delegateParent, bool) {
	p, ok := ctx.Value(delegateParentKey{}).(delegateParent)
	return p, ok
}

func withDelegateDepth(ctx context.Context, depth int) context.Context {
	return context.WithValue(ctx, delegateDepthKey{}, depth)
}

func delegateDepthFrom(ctx context.Context) int {
	if v, ok := ctx.Value(delegateDepthKey{}).(int); ok {
		return v
	}
	return 0
}

// delegateAgentTool returns the host tool that lets a team lead spawn a one-turn
// sub-agent from another configured custom agent and collect its final answer.
func (s *Server) delegateAgentTool() actool.CoreTool {
	return wrTool(delegateAgentToolName,
		"把一个子任务分派给团队内另一个自定义 Agent（子代理）：它在独立子会话里用目标 Agent 自己的提示词/工具执行一轮，把过程写入本对话活动流，并返回最终结论。用于二开/团队协作（如开发主控 team_dev_lead 分派给 team_dev_dsh=DSH 插件维护 或 team_dev_app=应用维护）。注意：这不是建渗透任务（不要用 spawn_task 的语义），子代理不能再继续分派；目标填 key 或名称，task 要写清目标/范围/约束/必跑校验/要回传结果。",
		objSchema(map[string]any{
			"agent":   strParam("目标子代理的 key 或名称，例如 team_dev_dsh（DSH 插件维护）、team_dev_app（应用维护）"),
			"task":    strParam("完整子任务说明：目标、涉及文件/目录、约束红线、必跑校验、需要回传的结果"),
			"context": strParam("可选：已查到的线索/相关文件/上游结论，供子代理参考"),
		}, "agent", "task"),
		func(ctx context.Context, in json.RawMessage) (actool.Result, error) {
			var a struct {
				Agent   string `json:"agent"`
				Task    string `json:"task"`
				Context string `json:"context"`
			}
			if err := json.Unmarshal(in, &a); err != nil {
				return actool.Errorf("参数无效: " + err.Error()), nil
			}
			task := strings.TrimSpace(a.Task)
			if task == "" {
				return actool.Errorf("task 为必填：请写清要子代理完成的具体任务、范围与验收/校验要求"), nil
			}
			if delegateDepthFrom(ctx) >= 1 {
				return actool.Errorf("子代理不能再继续分派（delegate_agent 只允许主控调用一层）"), nil
			}
			callerKey := agent.RunInfoFrom(ctx).AgentKey
			if callerKey == "" {
				return actool.Errorf("当前运行缺少调用者身份，无法分派子代理"), nil
			}
			target, reason := s.resolveDelegateTarget(callerKey, a.Agent)
			if target == nil {
				return actool.Errorf(reason), nil
			}
			parent, _ := delegateParentFrom(ctx)
			ca := s.resolveChatAgent(&db.Conversation{AgentKey: target.Key, LLMProfileID: parent.profileID})
			if ca == nil {
				return actool.Errorf(fmt.Sprintf("目标子代理 %s 没有可用 LLM 配置: %s", target.Key, s.chatUnavailableReason())), nil
			}
			maxTurns := s.agentMaxTurns(target.Key)
			if maxTurns <= 0 {
				maxTurns = delegateDefaultMaxTurn
			} else if maxTurns > delegateMaxTurnsCap {
				maxTurns = delegateMaxTurnsCap
			}
			maxDuration := time.Duration(s.agentRunSeconds(target.Key)) * time.Second
			if maxDuration <= 0 || maxDuration > delegateMaxDuration {
				maxDuration = delegateMaxDuration
			}
			sessionID := fmt.Sprintf("deleg-%d-%s-%d", parent.convID, target.Key, delegateSeq.Add(1))
			prompt := buildDelegatePrompt(callerKey, task, a.Context)
			emit := func(rec db.Activity) {
				if parent.convID <= 0 || s.m == nil || s.m.pg == nil {
					return
				}
				if rec.Worker == "" {
					rec.Worker = target.Key
				}
				if _, err := s.m.pg.AppendConvActivity(parent.convID, rec); err != nil {
					log.Printf("[delegate] append activity failed (conv %d): %v", parent.convID, err)
				}
			}
			subCtx := withDelegateDepth(ctx, delegateDepthFrom(ctx)+1)
			text, err := ca.Chat(subCtx, target.Key, sessionID, prompt, maxTurns, maxDuration, target.WebSearch, emit)
			if err != nil {
				return actool.Errorf(fmt.Sprintf("子代理 %s（%s）执行失败: %v", target.Name, target.Key, err)), nil
			}
			text = strings.TrimSpace(text)
			if text == "" {
				text = "（子代理未返回文本结论；可在活动流中查看它的执行步骤）"
			}
			if len(text) > delegateResultCap {
				text = text[:delegateResultCap] + "\n…（结论过长已截断）"
			}
			return actool.Text(fmt.Sprintf("子代理 %s（%s）已完成，返回结论（session=%s）：\n%s", target.Name, target.Key, sessionID, text)), nil
		})
}

func buildDelegatePrompt(callerKey, task, extra string) string {
	var b strings.Builder
	b.WriteString("你是被主控 Agent「")
	b.WriteString(callerKey)
	b.WriteString("」通过 delegate_agent 分派的子代理。请在本会话内独立完成下面的子任务，完成后用简洁中文回报：结论、改了哪些文件/跑了哪些校验及结果、遗留风险或待人工确认点。不要继续分派子代理。")
	b.WriteString("\n\n【子任务】\n")
	b.WriteString(task)
	if strings.TrimSpace(extra) != "" {
		b.WriteString("\n\n【补充上下文】\n")
		b.WriteString(strings.TrimSpace(extra))
	}
	return b.String()
}

func (s *Server) resolveDelegateTarget(callerKey, raw string) (*db.Agent, string) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return nil, "agent 为必填：填子代理 key 或名称（如 team_dev_dsh / team_dev_app）"
	}
	if s.m == nil || s.m.pg == nil {
		return nil, "数据库不可用，无法解析子代理"
	}
	agents, err := s.m.pg.ListAgents()
	if err != nil {
		return nil, "读取 Agent 列表失败: " + err.Error()
	}
	return matchDelegateTarget(agents, callerKey, raw)
}

// matchDelegateTarget resolves a sub-agent by exact key/name/role, then a small
// alias table (二开主控/DSH/Drt etc.), then a unique substring match.
func matchDelegateTarget(agents []*db.Agent, callerKey, raw string) (*db.Agent, string) {
	key := strings.ToLower(strings.TrimSpace(raw))
	var candidates []*db.Agent
	for _, a := range agents {
		if a == nil || !a.Enabled || a.Builtin || a.Key == callerKey {
			continue
		}
		candidates = append(candidates, a)
	}
	if len(candidates) == 0 {
		return nil, "没有可分派的自定义子代理（除调用者自身外没有启用的自定义 Agent）"
	}
	exact := func(match func(*db.Agent) bool) *db.Agent {
		var found *db.Agent
		for _, a := range candidates {
			if match(a) {
				if found != nil {
					return nil // ambiguous: fall through to error later
				}
				found = a
			}
		}
		return found
	}
	if a := exact(func(a *db.Agent) bool { return strings.ToLower(a.Key) == key }); a != nil {
		return a, ""
	}
	if a := exact(func(a *db.Agent) bool { return strings.ToLower(a.Name) == key }); a != nil {
		return a, ""
	}
	if a := exact(func(a *db.Agent) bool { return strings.ToLower(a.Role) == key }); a != nil {
		return a, ""
	}
	alias := ""
	switch {
	case delegateContainsAny(key, "dev_lead", "dev lead", "chief", "主控", "总控", "lead"):
		alias = "team_dev_lead"
	case delegateContainsAny(key, "dsbot", "dsh", "插件"):
		alias = "team_dev_dsh"
	case delegateContainsAny(key, "drt", "app", "应用", "后端", "前端"):
		alias = "team_dev_app"
	}
	if alias != "" {
		for _, a := range candidates {
			if a.Key == alias {
				return a, ""
			}
		}
	}
	var matches []*db.Agent
	for _, a := range candidates {
		hay := strings.ToLower(strings.Join([]string{a.Key, a.Name, a.Role, a.Description}, " "))
		if strings.Contains(hay, key) {
			matches = append(matches, a)
		}
	}
	if len(matches) == 1 {
		return matches[0], ""
	}
	if len(matches) > 1 {
		return nil, "匹配到多个子代理：" + delegateTargetList(matches) + "；请填精确 key"
	}
	return nil, "未找到可用的自定义子代理 " + raw + "；可用：" + delegateTargetList(candidates)
}

func delegateContainsAny(s string, subs ...string) bool {
	for _, sub := range subs {
		if strings.Contains(s, sub) {
			return true
		}
	}
	return false
}

func delegateTargetList(agents []*db.Agent) string {
	items := make([]string, 0, len(agents))
	for _, a := range agents {
		label := a.Key
		if a.Name != "" {
			label += "（" + a.Name
			if a.Role != "" {
				label += "/" + a.Role
			}
			label += "）"
		}
		items = append(items, label)
	}
	sort.Strings(items)
	return strings.Join(items, "、")
}
