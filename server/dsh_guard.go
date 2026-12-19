package server

import (
	"context"
	"log"
	"time"

	"github.com/langkebo/PdsTz1/config"
)

// ============================================================================
// DSH 内核守护（P0-3）
//
// 问题：PdsTzTeam.exe（Electron/DSH 内核）偶发中途退出（43110 变 000），
// 后端只在启动时拉起一次，无自动重拉 → 长时间运行后 iframe 白屏。
//
// 方案：后台每 dshGuardInterval 定时探测 DSH 端口是否在听：
//   - 在听 → 正常，重置连续失败计数；
//   - 不在听且配置了 DSH_HOME、且自动拉起已开启（或本进程管过 DSH）→ 触发 dsh.start() 重拉；
//   - 带退避（连续失败时拉长间隔），并写统一日志（/api/logs 可见）。
//
// 设计约束：仅在「配置了 DSH_HOME」时才守；不改变 dsh.start 自身的幂等/防重入逻辑。
// ============================================================================

const dshGuardInterval = 20 * time.Second

// dshGuardMaxBackoff 连续重拉失败时的最大轮询间隔。
const dshGuardMaxBackoff = 5 * time.Minute

// startDSHGuard 启动后台守护 goroutine（由 server.go 在初始化时调用一次）。
func (s *Server) startDSHGuard(ctx context.Context) {
	// 仅在配置了 DSH_HOME 时守护（未配置时 DSH 是可选增强，不打扰）。
	if config.DSHHome() == "" {
		return
	}
	go func() {
		ticker := time.NewTicker(dshGuardInterval)
		defer ticker.Stop()
		consecutiveFail := 0
		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
				if s.dsh == nil {
					continue
				}
				st := s.dsh.status()
				if st.Running {
					consecutiveFail = 0
					continue
				}
				// 仅当开启了自动拉起、或本进程曾拉起过且用户未主动停止时才重拉；
				// 正在拉起中则等待，避免并发起第二个宿主。
				s.dsh.mu.Lock()
				starting := s.dsh.starting
				userStopped := s.dsh.userStopped
				managed := s.dsh.managed
				s.dsh.mu.Unlock()
				if starting || userStopped || (!config.DSHAutoStart() && !managed) {
					consecutiveFail = 0
					continue
				}
				// 端口不在听 → 尝试重拉（dsh.start 内部幂等，已在跑会直接返回状态）。
				consecutiveFail++
				log.Printf("[dsh-guard] DSH 未运行（连续 %d 次），尝试自动重拉...", consecutiveFail)
				rst := s.dsh.start()
				if rst.Error == "" && rst.Running {
					log.Printf("[dsh-guard] DSH 已重新拉起（port=%d）", rst.Port)
					consecutiveFail = 0
				} else {
					msg := rst.Error
					if msg == "" {
						msg = "unknown"
					}
					log.Printf("[dsh-guard] 重拉未成功: %s", msg)
					// 退避：失败越多，下次探测越晚（上限 dshGuardMaxBackoff）。
					backoff := time.Duration(consecutiveFail) * dshGuardInterval
					if backoff > dshGuardMaxBackoff {
						backoff = dshGuardMaxBackoff
					}
					select {
					case <-ctx.Done():
						return
					case <-time.After(backoff):
					}
				}
			}
		}
	}()
}
