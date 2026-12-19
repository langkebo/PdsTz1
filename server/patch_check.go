package server

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"
)

// ============================================================================
// 补丁自动化接线（P1-7）
//
// 背景（docs/优化方案-2026-12-18.md 问题 7）：0.3.0 的三类兼容修补只在
// `scripts/patch-*.mjs` 里，profile 重装/重建后不会自动重打；且问题 2 让
// 重装根本跑不了。启动时自动跑一遍 `--check`，缺失则告警（不阻塞服务）。
//
// 注意：这里只做「检测 + 告警」，不自动改 app.asar（运行中的文件被占用，改会失败，
// 且改 asar 有风险——应由人工/构建流程执行 patch 脚本再重启）。
// ============================================================================

// patchCheckResult 是单个补丁脚本的检查结果。
type patchCheckResult struct {
	Script string `json:"script"`
	OK     bool   `json:"ok"`
	Detail string `json:"detail,omitempty"`
}

// patchCheckAll 依次运行三个补丁脚本的 --check，返回结果列表。
// root 为 pdstz 根目录（config.BaseDir()）；node 为 Node 解释器路径（可空，空则走 PATH）。
func patchCheckAll(root, node string) []patchCheckResult {
	scripts := []struct {
		name   string
		args   []string
		label  string
	}{
		{"patch-app-asar.mjs", []string{"--check"}, "patch-app-asar"},
		{"patch-dsbot-dsh030.mjs", []string{"--check"}, "patch-dsbot-dsh030"},
		{"patch-dsh-pentest-dsh030.mjs", []string{"--check"}, "patch-dsh-pentest-dsh030"},
	}
	out := make([]patchCheckResult, 0, len(scripts))
	for _, sc := range scripts {
		scriptPath := filepath.Join(root, "scripts", sc.name)
		res := patchCheckResult{Script: sc.name}
		if !fileExists(scriptPath) {
			res.Detail = "脚本不存在: " + scriptPath
			out = append(out, res)
			continue
		}
		exe := node
		if exe == "" {
			exe = "node"
		}
		ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
		cmd := exec.CommandContext(ctx, exe, append([]string{scriptPath}, sc.args...)...)
		cmd.Dir = root
		combined, err := cmd.CombinedOutput()
		cancel()
		if err != nil {
			// 退出码非 0（--check 有 MISS）→ 缺失/失败；保留 stderr 末尾便于排障
			msg := strings.TrimSpace(string(combined))
			if len(msg) > 600 {
				msg = msg[len(msg)-600:]
			}
			res.OK = false
			res.Detail = fmt.Sprintf("%s: %v | %s", sc.label, err, msg)
		} else {
			res.OK = true
			res.Detail = "ok"
		}
		out = append(out, res)
	}
	return out
}

// patchCheckNodePath 找随包 node（<root>/resources/runtime/primary-runtime/dependencies/node/bin/node.exe）；
// 找不到返回空（调用方回退 PATH 的 node）。
func patchCheckNodePath(root string) string {
	// 随包 node 是 Windows PE（node.exe），Linux 上 exec 会报 exec format error；
	// 非 Windows 直接返回空，让 patchCheckAll 走 PATH 里的系统 node。
	if runtime.GOOS != "windows" {
		return ""
	}
	p := filepath.Join(root, "resources", "runtime", "primary-runtime", "dependencies", "node", "bin", "node.exe")
	if fileExists(p) {
		return p
	}
	return ""
}

// runPatchChecksAsync 在后台跑一遍补丁自检；不阻塞启动。结果打印日志并（可选）写进自检。
func runPatchChecksAsync(root string) {
	go func() {
		// Linux/Kali：app.asar（DSH Electron 内核）不在本机，三个 patch-*.mjs 无对象；
		// 跳过并记一行日志，避免启动日志刷三条 exec 失败/脚本缺失。
		if runtime.GOOS != "windows" {
			log.Printf("[patch-check] 跳过（Linux: 无 DSH app.asar，n/a）")
			return
		}
		res := patchCheckAll(root, patchCheckNodePath(root))
		var failed []string
		for _, r := range res {
			if !r.OK {
				failed = append(failed, fmt.Sprintf("%s (%s)", r.Script, r.Detail))
			}
		}
		if len(failed) == 0 {
			log.Printf("[patch-check] 三类补丁 --check 全部通过")
			return
		}
		log.Printf("[patch-check] 补丁缺失/失败: %s", strings.Join(failed, "; "))
	}()
}

// 防止 encoding/json 未使用（如未来加结构化输出）。
var _ = json.Marshal
