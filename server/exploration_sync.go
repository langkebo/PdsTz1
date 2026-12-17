package server

import (
	"log"
	"net/http"
	"strconv"

	"github.com/langkebo/PdsTz1/db"
)

// 数据双写增强：任务探索图 → 平台资产/漏洞/事实库（见 db/exploration_doublewrite.go）。
//
// 触发点：
//   1) Manager 把任务置为终态（done/failed/timeout）时异步调用 syncTaskExplorationToPlatform；
//   2) POST /api/tasks/{id}/sync-platform 手动补齐（幂等，重复调用结果一致）。

func (m *Manager) syncTaskExplorationToPlatform(id string) {
	if m == nil || m.pg == nil {
		return
	}
	tid, err := strconv.ParseInt(id, 10, 64)
	if err != nil || tid <= 0 {
		return
	}
	res, err := m.pg.SyncTaskExplorationToPlatform(tid)
	if err != nil {
		log.Printf("[dualwrite] 任务 #%d 探索图同步到平台失败: %v", tid, err)
		return
	}
	log.Printf("[dualwrite] 任务 #%d 探索图同步到平台: project=#%d facts=%d edges=%d findings=%d assets=%d",
		tid, res.ProjectID, res.FactsSynced, res.EdgesSynced, res.FindingsLinked, res.AssetsLinked)
}

// syncPlatformAsync 在任务终态路径上异步触发一次同步（不阻塞状态写入）。
func (m *Manager) syncPlatformAsync(id string) {
	go m.syncTaskExplorationToPlatform(id)
}

// POST /api/tasks/{id}/sync-platform —— 手动把任务探索图同步到平台库（幂等）。
func (s *Server) taskSyncPlatform(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	id, ok := pathInt(r, "id")
	if !ok || id <= 0 {
		writeErr(w, 400, "invalid task id")
		return
	}
	res, err := pg.SyncTaskExplorationToPlatform(id)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, res)
}

// 编译期断言：db.PlatformSyncResult 作为响应结构。
var _ = db.PlatformSyncResult{}
