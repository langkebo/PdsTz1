package db

import (
	"fmt"
	"testing"
	"time"
)

func TestSyncTaskExplorationToPlatform(t *testing.T) {
	d, err := Open(testDSN(t))
	if err != nil {
		t.Skipf("postgres unavailable (%v)", err)
	}
	t.Cleanup(func() { d.Close() })

	task, err := d.CreateTask("同步测试任务", "验证探索图双写", nil, 0, 0)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = d.DeleteTask(task.ID) })
	exp := d.Exploration(task.ExplorationID)
	projectName := platformProjectName(task.ID, task.Name, task.Description)
	t.Cleanup(func() {
		_, _ = d.Exec(`DELETE FROM dsh_projects WHERE name=$1`, projectName)
	})

	// 两条已确认 fact（带 derived_from 边）+ 一条 dismissed fact（不应同步）
	rootFact, err := exp.AddNode(KindFact, map[string]any{"summary": "起点事实", "detail": "d0"}, 5, "confirmed", "worker", nil)
	if err != nil {
		t.Fatal(err)
	}
	childFact, err := exp.AddNode(KindFact, map[string]any{"summary": "子结论", "detail": "d1", "evidence": "cmd -> out", "confidence": "observed"}, 5, "confirmed", "worker", nil)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := exp.AddNode(KindFact, map[string]any{"summary": "已驳回"}, 5, "dismissed", "worker", nil); err != nil {
		t.Fatal(err)
	}
	if err := exp.Link(childFact, RelDerivedFrom, rootFact); err != nil {
		t.Fatal(err)
	}

	// 资产 + 漏洞节点（锚定资产）
	assetID, err := d.Assets().UpsertIP(UpsertIPReq{IP: fmt.Sprintf("203.0.113.%d", time.Now().UnixNano()%200+1)})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _, _ = d.Exec(`DELETE FROM assets WHERE id=$1`, assetID) })
	if _, err := exp.AddNode(KindFinding, map[string]any{"vulnclass": "sqli", "severity": "high", "summary": "SQL 注入"}, 9, "confirmed", "worker", []int64{assetID}); err != nil {
		t.Fatal(err)
	}
	findingID, err := d.AddFinding(task.ID, 0, "sqli", "SQL 注入", "high", "summary", "evidence", "worker", []int64{assetID})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _, _ = d.Exec(`DELETE FROM findings WHERE id=$1`, findingID) })

	res, err := d.SyncTaskExplorationToPlatform(task.ID)
	if err != nil {
		t.Fatalf("sync: %v", err)
	}
	if res.ProjectID <= 0 {
		t.Fatalf("project id = %d", res.ProjectID)
	}
	if res.FactsSynced != 2 {
		t.Fatalf("facts_synced = %d, want 2", res.FactsSynced)
	}
	if res.EdgesSynced != 1 {
		t.Fatalf("edges_synced = %d, want 1", res.EdgesSynced)
	}
	if res.FindingsLinked != 1 {
		t.Fatalf("findings_linked = %d, want 1", res.FindingsLinked)
	}
	if res.AssetsLinked != 1 {
		t.Fatalf("assets_linked = %d, want 1", res.AssetsLinked)
	}

	// 幂等：再跑一次不重复增加
	res2, err := d.SyncTaskExplorationToPlatform(task.ID)
	if err != nil {
		t.Fatalf("second sync: %v", err)
	}
	if res2.ProjectID != res.ProjectID || res2.FactsSynced != 2 || res2.EdgesSynced != 0 || res2.FindingsLinked != 0 || res2.AssetsLinked != 0 {
		t.Fatalf("second sync not idempotent: %+v", res2)
	}

	var factCount, edgeCount, assetCount, findingProject int
	if err := d.QueryRow(`SELECT count(*) FROM dsh_project_facts WHERE project_id=$1`, res.ProjectID).Scan(&factCount); err != nil {
		t.Fatal(err)
	}
	if factCount != 2 {
		t.Fatalf("project facts = %d, want 2", factCount)
	}
	if err := d.QueryRow(`SELECT count(*) FROM dsh_project_fact_edges WHERE project_id=$1`, res.ProjectID).Scan(&edgeCount); err != nil {
		t.Fatal(err)
	}
	if edgeCount != 1 {
		t.Fatalf("project fact edges = %d, want 1", edgeCount)
	}
	if err := d.QueryRow(`SELECT count(*) FROM dsh_project_assets WHERE project_id=$1`, res.ProjectID).Scan(&assetCount); err != nil {
		t.Fatal(err)
	}
	if assetCount != 1 {
		t.Fatalf("project assets = %d, want 1", assetCount)
	}
	if err := d.QueryRow(`SELECT project_id FROM findings WHERE id=$1`, findingID).Scan(&findingProject); err != nil {
		t.Fatal(err)
	}
	if int64(findingProject) != res.ProjectID {
		t.Fatalf("finding project_id = %d, want %d", findingProject, res.ProjectID)
	}
}
