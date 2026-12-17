package db

// 会话探索图 → 平台资产/漏洞库 双写钩子（开发方案 §2.2「数据双写增强」，对照技术文档 §9.7）。
//
// 背景：pentrack 的双写钩子负责 DSH 内核内的项目/资产/漏洞同步；但 PdsTz 自身
// 任务（exploration 图）里的已确认事实、漏洞节点与锚定资产此前只停留在
// exploration_nodes / findings / assets 三处互不关联，平台「项目管理」页的
// 事实数/漏洞数/资产数看不到任务产出。这里提供幂等同步：
//
//   - 任务 → dsh_projects（名称固定为「任务#<id> <名称/描述>」，scope_json 记来源）
//   - 已确认 fact 节点（state='confirmed'）→ dsh_project_facts（fact_key 含节点 id，幂等 upsert）
//   - fact 之间的 derived_from 边 → dsh_project_fact_edges
//   - 漏洞节点 / 带 task_id 的 findings → findings.project_id
//   - fact/finding 节点锚定的资产 → dsh_project_assets
//
// 触发点：Manager 把任务置为终态（done/failed/timeout）时异步调用一次；
// 也可经 POST /api/tasks/{id}/sync-platform 手动补齐。重复调用结果一致。

import (
	"fmt"
	"strings"
)

// PlatformSyncResult 是一次「探索图 → 平台」同步的统计。
type PlatformSyncResult struct {
	ProjectID      int64  `json:"project_id"`
	ProjectName    string `json:"project_name"`
	FactsSynced    int    `json:"facts_synced"`
	EdgesSynced    int    `json:"edges_synced"`
	FindingsLinked int    `json:"findings_linked"`
	AssetsLinked   int    `json:"assets_linked"`
}

// platformProjectName 给任务生成稳定的平台项目名（dsh_projects.name 有 UNIQUE 约束）。
func platformProjectName(taskID int64, name, description string) string {
	label := strings.TrimSpace(name)
	if label == "" {
		label = strings.TrimSpace(description)
	}
	// 截断到 40 个 rune，避免超长描述把项目名撑爆。
	if r := []rune(label); len(r) > 40 {
		label = string(r[:40])
	}
	if label == "" {
		return fmt.Sprintf("任务#%d", taskID)
	}
	return fmt.Sprintf("任务#%d %s", taskID, label)
}

// SyncTaskExplorationToPlatform 把任务探索图里的已确认结论同步到平台表（幂等）。
func (d *DB) SyncTaskExplorationToPlatform(taskID int64) (*PlatformSyncResult, error) {
	if taskID <= 0 {
		return nil, fmt.Errorf("invalid task id")
	}
	var name, description, goal string
	var expID int64
	err := d.QueryRow(`SELECT COALESCE(name,''), description, goal, exploration_id FROM tasks WHERE id=$1`, taskID).
		Scan(&name, &description, &goal, &expID)
	if err != nil {
		return nil, fmt.Errorf("load task #%d: %w", taskID, err)
	}
	res := &PlatformSyncResult{}
	res.ProjectName = platformProjectName(taskID, name, description)
	scopeJSON := fmt.Sprintf(`{"source":"task","task_id":%d}`, taskID)
	if err := d.QueryRow(`
INSERT INTO dsh_projects(name, description, scope_json)
VALUES ($1, $2, $3)
ON CONFLICT (name) DO UPDATE SET
  description = EXCLUDED.description,
  scope_json  = CASE WHEN dsh_projects.scope_json = '' THEN EXCLUDED.scope_json ELSE dsh_projects.scope_json END
RETURNING id`, res.ProjectName, description, scopeJSON).Scan(&res.ProjectID); err != nil {
		return nil, fmt.Errorf("upsert platform project: %w", err)
	}
	projectID := res.ProjectID

	// ---- fact 节点 → dsh_project_facts ----
	type factRow struct {
		nodeID  int64
		summary string
		detail  string
		evid    string
		conf    string
		cat     string
		worker  string
	}
	rows, err := d.Query(`
SELECT id, COALESCE(payload->>'summary',''), COALESCE(payload->>'detail',''),
       COALESCE(payload->>'evidence',''), COALESCE(payload->>'confidence',''),
       COALESCE(payload->>'category',''), COALESCE(origin,'')
FROM exploration_nodes
WHERE exploration_id=$1 AND kind='fact' AND state='confirmed'
ORDER BY id`, expID)
	if err != nil {
		return nil, fmt.Errorf("list fact nodes: %w", err)
	}
	var facts []factRow
	for rows.Next() {
		var f factRow
		if err := rows.Scan(&f.nodeID, &f.summary, &f.detail, &f.evid, &f.conf, &f.cat, &f.worker); err != nil {
			rows.Close()
			return nil, err
		}
		facts = append(facts, f)
	}
	rows.Close()
	if err := rows.Err(); err != nil {
		return nil, err
	}

	keyOf := make(map[int64]string, len(facts))
	for _, f := range facts {
		key := fmt.Sprintf("task:%d:fact:%d", taskID, f.nodeID)
		keyOf[f.nodeID] = key
		body := strings.TrimSpace(f.detail)
		if e := strings.TrimSpace(f.evid); e != "" {
			if body != "" {
				body += "\n"
			}
			body += "证据：" + e
		}
		conf := strings.TrimSpace(f.conf)
		if conf == "" {
			conf = "observed"
		}
		source := "exploration"
		if w := strings.TrimSpace(f.worker); w != "" {
			source = "exploration:" + w
		}
		if _, err := d.Exec(`
INSERT INTO dsh_project_facts(project_id, fact_key, category, summary, body, confidence, source)
VALUES ($1,$2,$3,$4,$5,$6,$7)
ON CONFLICT (project_id, fact_key) DO UPDATE SET
  category = EXCLUDED.category, summary = EXCLUDED.summary, body = EXCLUDED.body,
  confidence = EXCLUDED.confidence, source = EXCLUDED.source`,
			projectID, key, f.cat, f.summary, body, conf, source); err != nil {
			return nil, fmt.Errorf("sync fact %d: %w", f.nodeID, err)
		}
		res.FactsSynced++
	}

	// ---- fact→fact 的 derived_from 边 → dsh_project_fact_edges ----
	if len(keyOf) > 1 {
		type edgePair struct {
			srcKey, dstKey string
		}
		erows, err := d.Query(`
SELECT e.src_id, e.dst_id
FROM exploration_edges e
JOIN exploration_nodes s ON s.id = e.src_id
JOIN exploration_nodes t ON t.id = e.dst_id
WHERE e.exploration_id=$1 AND e.rel='derived_from'
  AND s.kind='fact' AND s.state='confirmed'
  AND t.kind='fact' AND t.state='confirmed'`, expID)
		if err == nil {
			var pairs []edgePair
			for erows.Next() {
				var src, dst int64
				if err := erows.Scan(&src, &dst); err != nil {
					continue
				}
				if keyOf[src] != "" && keyOf[dst] != "" {
					pairs = append(pairs, edgePair{keyOf[src], keyOf[dst]})
				}
			}
			erows.Close()
			for _, p := range pairs {
				tag, err := d.Exec(`
INSERT INTO dsh_project_fact_edges(project_id, source_fact_key, target_fact_key, edge_type)
VALUES ($1,$2,$3,'derived_from')
ON CONFLICT (project_id, source_fact_key, target_fact_key, edge_type) DO NOTHING`,
					projectID, p.srcKey, p.dstKey)
				if err != nil {
					return nil, fmt.Errorf("sync fact edge: %w", err)
				}
				if n, _ := tag.RowsAffected(); n > 0 {
					res.EdgesSynced++
				}
			}
		}
	}

	// ---- 漏洞节点 / 任务 findings → findings.project_id ----
	tag, err := d.Exec(`
UPDATE findings f SET project_id=$1
FROM exploration_nodes n
WHERE n.id=f.node_id AND n.exploration_id=$2 AND n.kind='finding' AND f.project_id IS NULL`, projectID, expID)
	if err != nil {
		return nil, fmt.Errorf("link finding nodes: %w", err)
	}
	if n, _ := tag.RowsAffected(); n > 0 {
		res.FindingsLinked += int(n)
	}
	tag, err = d.Exec(`UPDATE findings SET project_id=$1 WHERE task_id=$2 AND project_id IS NULL`, projectID, taskID)
	if err != nil {
		return nil, fmt.Errorf("link task findings: %w", err)
	}
	if n, _ := tag.RowsAffected(); n > 0 {
		res.FindingsLinked += int(n)
	}

	// ---- fact/finding 节点锚定的资产 → dsh_project_assets ----
	tag, err = d.Exec(`
INSERT INTO dsh_project_assets(project_id, asset_id)
SELECT DISTINCT $1::bigint, a.asset_id
FROM exploration_anchors a
JOIN exploration_nodes n ON n.id = a.node_id
WHERE n.exploration_id=$2::bigint AND n.kind IN ('fact','finding')
ON CONFLICT (project_id, asset_id) DO NOTHING`, projectID, expID)
	if err != nil {
		return nil, fmt.Errorf("link assets: %w", err)
	}
	if n, _ := tag.RowsAffected(); n > 0 {
		res.AssetsLinked += int(n)
	}
	return res, nil
}
