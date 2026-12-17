# 补同步误入数据的清理 (2026-08-16 实测)

## 背景
`scripts/sync_to_desredteam.py --project HH` **忽略 --project**, 遍历全部 pentrack 项目,
把无关项目(<客户公司>-信息收集、中信证券-信息收集等)的资产也推上了平台。
用户明确批评:"删除其他的入库 只保留当前drt系统的入库 你多半入库错了吧"。

## 判定哪些是本次误入(关键: dedup 干扰)
- 平台 `/api/assets/import` 有 dedup_key 去重: 日志 `[ok] X: N 条` 是"尝试同步数"≠"实际新增数"
- **唯一可靠口径 = 平台 DB `assets.created_at` 时间窗口**:
  ```sql
  SELECT project_id, COUNT(*) FROM assets
  WHERE created_at LIKE '2026-08-16 03:3%'   -- sync 运行的时间窗口
  GROUP BY project_id;
  ```
  只统计该窗口内插入的(实测: sync 窗口内出现 HH(保留)+ 中信证券-信息收集(误入))
- 陷阱: 别用 `source` 字段区分 —— sync 保留 pentrack 原值(source 五花八门,
  宽匹配会误删历史数据; 且更早插入的资产(<客户公司> 03:30、股权收集 02:33/02:57、
  落库验收 08-15)不是本次 sync 推的, 全删会误伤)

## 精确删除
```sql
-- 先计数确认, 再删
SELECT COUNT(*) FROM assets WHERE project_id='<误入项目UUID>' AND created_at LIKE '2026-08-16 03:3%';
DELETE FROM assets WHERE project_id='<误入项目UUID>' AND created_at LIKE '2026-08-16 03:3%';
```
- 平台运行中直改 DB 可行(短事务, 与 WAL 并存); 改前备份 conversations.db
- 误入项目 UUID 从 `.drt_project_map.json` 拿(pentrack 项目名 → 平台 UUID)

## 预防
- 跑 `sync_to_desredteam.py` 前先读脚本源码确认参数是否真的生效(它无 --project 过滤)
- 跑完立即核对日志 `[ok]` 行的项目名, 是否只有目标项目
- `sync_facts_to_desredteam.py` 有 --project 过滤(输出 `pentrack 项目数: 1` 即生效)
