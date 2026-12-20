"use client";
import * as React from "react";

import { AlertTriangleIcon, CheckCircle2Icon, GitBranchIcon, RefreshCwIcon, ShieldCheckIcon } from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import type { DevArchiveRecord, DevLoopStatus } from "@/lib/types";

function fmtTime(ts?: string) {
  if (!ts) return "—";
  try {
    return new Date(ts).toLocaleString("zh-CN", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return ts;
  }
}

function GateBadge({ rec }: { rec: DevArchiveRecord }) {
  const gate = rec.eval?.gate;
  const ok = gate ?? rec.valid_parent;
  return ok ? (
    <Badge variant="default" className="gap-1">
      <CheckCircle2Icon className="size-3" /> PASS
    </Badge>
  ) : (
    <Badge variant="destructive" className="gap-1">
      <AlertTriangleIcon className="size-3" /> FAIL
    </Badge>
  );
}

export function DevLoopAudit() {
  const [data, setData] = React.useState<{ ok: boolean; dev?: DevLoopStatus; error?: string } | null>(null);
  const [loading, setLoading] = React.useState(true);
  const load = React.useCallback(async () => {
    setLoading(true);
    try {
      const r = await api.devStatus();
      setData(r);
    } finally {
      setLoading(false);
    }
  }, []);
  React.useEffect(() => {
    void load();
  }, [load]);
  const [busy, setBusy] = React.useState<string | null>(null);
  const doApprove = async (r: DevArchiveRecord) => {
    if (busy) return;
    if (r.review_required) {
      if (!window.confirm(`gen${r.genid} 标记 review_required（含敏感路径），确认已人工复核 diff 并允许合并？`)) return;
    } else if (!window.confirm(`确认把 gen${r.genid} 的补丁合并到主工作区？（合并后请 git diff 复核并提交基线）`)) return;
    setBusy(`approve-${r.genid}`);
    try {
      const res = await api.devApprove(r.genid, { allow_unsafe: Boolean(r.review_required) });
      if (res.ok) toast.success(`gen${r.genid} 已合并：${res.merged || ""}${res.cleanup ? " · " + res.cleanup : ""}`);
      else toast.error(res.error || res.detail || "合并失败");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "合并失败");
    } finally {
      setBusy(null);
      void load();
    }
  };
  const doReject = async (r: DevArchiveRecord) => {
    if (busy) return;
    if (!window.confirm(`确认拒绝 gen${r.genid} 并清理 worktree？补丁不会被合并。`)) return;
    setBusy(`reject-${r.genid}`);
    try {
      const res = await api.devReject(r.genid);
      if (res.ok) toast.success(`gen${r.genid} 已拒绝并清理`);
      else toast.error(res.error || "拒绝失败");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "拒绝失败");
    } finally {
      setBusy(null);
      void load();
    }
  };
  const doCleanup = async (r: DevArchiveRecord) => {
    if (busy) return;
    if (!window.confirm(`清理 gen${r.genid} 的 worktree 与分支（不合并）？`)) return;
    setBusy(`cleanup-${r.genid}`);
    try {
      const res = await api.devCleanup(r.genid);
      if (res.ok) toast.success(`gen${r.genid} worktree 已清理`);
      else toast.error(res.error || "清理失败");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "清理失败");
    } finally {
      setBusy(null);
      void load();
    }
  };

  const dev = data?.dev;
  const pending = dev?.pending || [];
  const recent = dev?.recent || [];
  const reviewCount = recent.filter((r) => r.review_required).length;

  return (
    <div className="flex min-w-0 flex-1 flex-col gap-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold">二开自改进闭环 · 审批与审计</h1>
          <p className="text-sm text-muted-foreground">
            只读视图：档案（dev-archive）、待办（dev-backlog）、补丁 / PR 草稿、待收口 worktree、沙箱与自检状态。
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void load()} disabled={loading}>
          <RefreshCwIcon className="size-4" /> 刷新
        </Button>
      </div>

      {data && !data.ok && (
        <div className="rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm text-destructive">
          {data.error || "读取二开闭环状态失败"}
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm text-muted-foreground">档案总数</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-semibold">{dev?.total ?? "—"}</CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm text-muted-foreground">待办（open / in_progress）</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-semibold">{pending.length}</CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm text-muted-foreground">待人工复核（最近 20 条中）</CardTitle>
          </CardHeader>
          <CardContent className="text-2xl font-semibold">{reviewCount}</CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm text-muted-foreground">运行态</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2 text-sm">
            <Badge variant={dev?.selfcheck === "ok" ? "default" : "secondary"}>自检 {dev?.selfcheck || "—"}</Badge>
            <Badge variant={dev?.sandbox?.docker && dev?.sandbox?.imagePresent ? "default" : "secondary"}>
              沙箱 {dev?.sandbox?.docker ? (dev?.sandbox?.imagePresent ? "就绪" : "无镜像") : "无 docker"}
            </Badge>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-base">
            <ShieldCheckIcon className="size-4" /> 待办队列（需处理）
          </CardTitle>
        </CardHeader>
        <CardContent>
          {pending.length === 0 ? (
            <p className="text-sm text-muted-foreground">暂无 open 待办（运行 `node scripts/dev-backlog.mjs refresh` 可从自检失败/档案失败门禁生成）。</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>ID</TableHead>
                  <TableHead>严重度</TableHead>
                  <TableHead>来源</TableHead>
                  <TableHead>标题</TableHead>
                  <TableHead>状态</TableHead>
                  <TableHead>gen</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {pending.map((it) => (
                  <TableRow key={it.id}>
                    <TableCell className="font-mono text-xs">{it.id}</TableCell>
                    <TableCell>
                      <Badge variant={it.severity === "P1" ? "destructive" : "outline"}>{it.severity || "—"}</Badge>
                    </TableCell>
                    <TableCell>{it.source || "—"}</TableCell>
                    <TableCell className="max-w-[420px] truncate" title={it.title}>
                      {it.title}
                    </TableCell>
                    <TableCell>{it.status}</TableCell>
                    <TableCell>{it.genid ?? "—"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="flex items-center gap-2 text-base">
            <GitBranchIcon className="size-4" /> 最近档案（审批视图，最新在前）
          </CardTitle>
        </CardHeader>
        <CardContent>
          {recent.length === 0 ? (
            <p className="text-sm text-muted-foreground">暂无档案记录（docs/dev-archive.jsonl 为空）。</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>gen</TableHead>
                  <TableHead>时间</TableHead>
                  <TableHead>类型</TableHead>
                  <TableHead>任务</TableHead>
                  <TableHead>门禁</TableHead>
                  <TableHead>分数</TableHead>
                  <TableHead>需复核</TableHead>
                  <TableHead>沙箱</TableHead>
                  <TableHead>补丁</TableHead>
                  <TableHead>审批</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {recent.map((r) => (
                  <TableRow key={`${r.genid}-${r.ts || ""}`}>
                    <TableCell className="font-mono text-xs">{r.genid}</TableCell>
                    <TableCell className="whitespace-nowrap text-xs">{fmtTime(r.ts)}</TableCell>
                    <TableCell className="text-xs">{r.kind || "candidate"}</TableCell>
                    <TableCell className="max-w-[320px] truncate" title={r.task}>
                      {r.task || "—"}
                    </TableCell>
                    <TableCell>
                      <GateBadge rec={r} />
                    </TableCell>
                    <TableCell className="font-mono text-xs">
                      {typeof r.eval?.score === "number" ? r.eval.score : "—"}
                      {r.eval?.dev_eval ? ` (${r.eval.dev_eval})` : ""}
                    </TableCell>
                    <TableCell>
                      {r.review_required ? <Badge variant="secondary">需要</Badge> : <span className="text-muted-foreground">否</span>}
                    </TableCell>
                    <TableCell className="text-xs">
                      {r.sandbox ? (r.sandbox.degraded ? "降级(未隔离)" : r.sandbox.network || "沙箱") : "—"}
                    </TableCell>
                    <TableCell className="max-w-[200px] truncate text-xs" title={r.patch?.path}>
                      {r.patch?.path || "—"}
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1">
                        <Button
                          size="sm"
                          variant="default"
                          className="h-7 px-2 text-xs"
                          disabled={Boolean(busy) || !r.patch?.path || (r.eval?.gate === false)}
                          title={!r.patch?.path ? "无补丁，无法合并" : r.eval?.gate === false ? "未通过门禁，不可合并" : "把补丁合并到主工作区"}
                          onClick={() => void doApprove(r)}
                        >
                          {busy === `approve-${r.genid}` ? "合并中…" : "批准合并"}
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-7 px-2 text-xs"
                          disabled={Boolean(busy)}
                          title="不合并，仅清理 worktree 与分支"
                          onClick={() => void doReject(r)}
                        >
                          拒绝
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          className="h-7 px-2 text-xs"
                          disabled={Boolean(busy)}
                          title="仅清理 worktree 与分支（不合并）"
                          onClick={() => void doCleanup(r)}
                        >
                          清理
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-3 sm:grid-cols-2">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">待收口 worktree</CardTitle>
          </CardHeader>
          <CardContent className="text-sm">
            {(dev?.worktrees || []).length === 0 ? (
              <p className="text-muted-foreground">无（没有 pending 的候选/元层 worktree）。</p>
            ) : (
              <ul className="space-y-2">
                {(dev?.worktrees || []).map((w) => (
                  <li key={String(w.genid)} className="rounded border px-2 py-1">
                    <span className="font-mono text-xs">gen{w.genid}</span> {w.kind === "meta" ? "元层" : "候选"} · {w.agent || "—"} ·{" "}
                    <span className="break-all">{w.worktree}</span>
                    <div className="text-xs text-muted-foreground">{w.task}</div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base">补丁与 PR 草稿</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <div>
              <span className="text-muted-foreground">补丁（docs/dev-loop-patches）：</span>
              {(dev?.patches || []).length ? (dev?.patches || []).join("、") : "无"}
            </div>
            <div>
              <span className="text-muted-foreground">PR 草稿（docs/dev-loop-pr）：</span>
              {(dev?.pr_drafts || []).length ? (dev?.pr_drafts || []).join("、") : "无"}
            </div>
            <p className="text-xs text-muted-foreground">
              复核后在项目根执行 `git apply` 或按 PR 草稿合并；合并后运行 `node scripts/dev-loop.mjs cleanup --gen N`。
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
