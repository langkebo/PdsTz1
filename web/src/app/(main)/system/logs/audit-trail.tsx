"use client";

import * as React from "react";

import { DownloadIcon, RefreshCwIcon, SearchIcon, ShieldCheckIcon } from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useUITranslation } from "@/i18n/use-ui-translation";
import { api } from "@/lib/api";
import type { AuditEvent, AuditEventFilter, AuditEventStats } from "@/lib/types";

// 日志审计页「审计流水」区块（对照原项目截图 f77648db）：
// 顶部筛选统计（当前筛选/成功/失败/近 7 天）+ 快捷时间 + 类别/操作/结果/起止时间/关键词 + 表格 + 导出 CSV。
const PAGE_SIZE = 20;

const CATEGORY_OPTIONS = ["", "认证", "审批", "任务", "配置"];
const ACTION_OPTIONS = ["", "登录", "初始化密码", "修改密码", "允许工具调用", "拒绝工具调用", "创建任务"];

function fmtTime(iso: string): string {
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const p = (n: number) => String(n).padStart(2, "0");
  const off = -d.getTimezoneOffset();
  const sign = off >= 0 ? "+" : "-";
  const oh = Math.floor(Math.abs(off) / 60);
  const om = Math.abs(off) % 60;
  return `${d.getFullYear()}/${p(d.getMonth() + 1)}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())} UTC${sign}${oh}${om ? ":" + p(om) : ""}`;
}

export function AuditTrail() {
  const { ui } = useUITranslation();
  const [filter, setFilter] = React.useState<AuditEventFilter>({});
  const [keyword, setKeyword] = React.useState("");
  const [items, setItems] = React.useState<AuditEvent[]>([]);
  const [total, setTotal] = React.useState(0);
  const [activeFiltered, setActiveFiltered] = React.useState(0);
  const [stats, setStats] = React.useState<AuditEventStats | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState("");
  const [exporting, setExporting] = React.useState(false);
  const [page, setPage] = React.useState(1);

  const load = React.useCallback(
    async (f: AuditEventFilter, p = 1) => {
      setLoading(true);
      setError("");
      try {
        const res = await api.auditEvents(f, p, PAGE_SIZE);
        setItems(res.items ?? []);
        setTotal(res.total ?? 0);
        setActiveFiltered(res.total ?? 0);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  const loadStats = React.useCallback(async () => {
    try {
      setStats(await api.auditEventStats());
    } catch {
      /* 统计失败不阻塞列表 */
    }
  }, []);

  React.useEffect(() => {
    void load({}, 1);
    void loadStats();
  }, [load, loadStats]);

  function applyFilter(next: AuditEventFilter) {
    setFilter(next);
    setPage(1);
    void load(next, 1);
  }

  function quickRange(kind: "15m" | "1h" | "24h" | "7d" | "today") {
    const now = new Date();
    let from = new Date(now);
    if (kind === "15m") from = new Date(now.getTime() - 15 * 60 * 1000);
    else if (kind === "1h") from = new Date(now.getTime() - 60 * 60 * 1000);
    else if (kind === "24h") from = new Date(now.getTime() - 24 * 60 * 60 * 1000);
    else if (kind === "7d") from = new Date(now.getTime() - 7 * 24 * 60 * 60 * 1000);
    else {
      from = new Date(now);
      from.setHours(0, 0, 0, 0);
    }
    const next: AuditEventFilter = { ...filter, from: from.toISOString() };
    if (kind === "today") {
      const end = new Date(now);
      end.setHours(23, 59, 59, 999);
      next.to = end.toISOString();
    } else {
      delete next.to;
    }
    applyFilter(next);
  }

  async function handleExport() {
    setExporting(true);
    try {
      await api.exportAuditEvents(filter);
    } catch {
      toast.error(ui("audit.exportFailed"));
    } finally {
      setExporting(false);
    }
  }

  const actions = React.useMemo(() => {
    const set = new Set(ACTION_OPTIONS);
    for (const it of items) if (it.action) set.add(it.action);
    return Array.from(set);
  }, [items]);

  const resultBadge = (r: string) =>
    r === "failed" ? (
      <Badge className="border-destructive/40 bg-destructive/10 text-destructive">{ui("audit.failed")}</Badge>
    ) : (
      <Badge className="border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
        {ui("audit.success")}
      </Badge>
    );

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <ShieldCheckIcon className="mt-1 size-5 text-muted-foreground" />
            <div>
              <CardTitle className="text-base">{ui("audit.title")}</CardTitle>
              <CardDescription className="max-w-2xl">{ui("audit.subtitle")}</CardDescription>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge variant="secondary">{ui("audit.total", { count: activeFiltered })}</Badge>
            <Badge className="border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
              {ui("audit.success")} {stats?.success ?? 0}
            </Badge>
            <Badge className="border-destructive/40 bg-destructive/10 text-destructive">
              {ui("audit.failed")} {stats?.failed ?? 0}
            </Badge>
            <Badge variant="outline">{ui("audit.last7d", { count: stats?.last7d ?? 0 })}</Badge>
          </div>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {/* 快捷时间 */}
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-muted-foreground mr-1">{ui("audit.from")}:</span>
          <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => quickRange("15m")}>
            {ui("audit.quick5m")}
          </Button>
          <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => quickRange("1h")}>
            {ui("audit.quick1h")}
          </Button>
          <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => quickRange("24h")}>
            {ui("audit.quick24h")}
          </Button>
          <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => quickRange("7d")}>
            {ui("audit.quick7d")}
          </Button>
          <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => quickRange("today")}>
            {ui("audit.quickToday")}
          </Button>
        </div>

        {/* 筛选行 */}
        <div className="flex flex-wrap items-end gap-2">
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted-foreground">{ui("audit.category")}</span>
            <Select
              value={filter.category ?? ""}
              onValueChange={(v) => applyFilter({ ...filter, category: v || undefined, from: undefined, to: undefined })}
            >
              <SelectTrigger className="h-8 w-36">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="">{ui("audit.allCategories")}</SelectItem>
                {CATEGORY_OPTIONS.filter(Boolean).map((c) => (
                  <SelectItem key={c} value={c}>
                    {c}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted-foreground">{ui("audit.action")}</span>
            <Select
              value={filter.action ?? ""}
              onValueChange={(v) => applyFilter({ ...filter, action: v || undefined })}
            >
              <SelectTrigger className="h-8 w-36">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="">{ui("audit.allActions")}</SelectItem>
                {actions.filter(Boolean).map((a) => (
                  <SelectItem key={a} value={a}>
                    {a}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted-foreground">{ui("audit.result")}</span>
            <Select
              value={filter.result ?? ""}
              onValueChange={(v) => applyFilter({ ...filter, result: v || undefined })}
            >
              <SelectTrigger className="h-8 w-32">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="">{ui("audit.allResults")}</SelectItem>
                <SelectItem value="success">{ui("audit.success")}</SelectItem>
                <SelectItem value="failed">{ui("audit.failed")}</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted-foreground">{ui("audit.from")}</span>
            <Input
              type="date"
              className="h-8 w-36"
              value={filter.from ? filter.from.slice(0, 10) : ""}
              onChange={(e) => applyFilter({ ...filter, from: e.target.value || undefined })}
            />
          </div>
          <div className="flex flex-col gap-1">
            <span className="text-xs text-muted-foreground">{ui("audit.to")}</span>
            <Input
              type="date"
              className="h-8 w-36"
              value={filter.to ? filter.to.slice(0, 10) : ""}
              onChange={(e) => applyFilter({ ...filter, to: e.target.value || undefined })}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[220px] flex-1">
            <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              className="h-8 pl-8"
              placeholder={ui("audit.searchPlaceholder")}
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") applyFilter({ ...filter, q: keyword || undefined });
              }}
            />
          </div>
          <Button size="sm" className="h-8" onClick={() => applyFilter({ ...filter, q: keyword || undefined })}>
            {ui("audit.filter")}
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="h-8"
            onClick={() => {
              setKeyword("");
              applyFilter({ category: undefined, action: undefined, result: undefined, from: undefined, to: undefined, q: undefined });
            }}
          >
            {ui("audit.reset")}
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="h-8"
            onClick={() => {
              void load(filter, page);
              void loadStats();
            }}
          >
            <RefreshCwIcon className="size-3.5" />
            {ui("audit.refresh")}
          </Button>
          <Button size="sm" variant="outline" className="h-8" disabled={exporting} onClick={() => void handleExport()}>
            <DownloadIcon className="size-3.5" />
            {ui("audit.export")}
          </Button>
        </div>

        {error ? (
          <p className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
            {ui("audit.loadFailed")}: {error}
          </p>
        ) : null}

        {/* 表格 */}
        <div className="overflow-x-auto rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="w-[190px]">{ui("audit.time")}</TableHead>
                <TableHead>{ui("audit.message")}</TableHead>
                <TableHead className="w-[90px]">{ui("audit.category")}</TableHead>
                <TableHead className="w-[120px]">{ui("audit.action")}</TableHead>
                <TableHead className="w-[90px]">{ui("audit.result")}</TableHead>
                <TableHead className="w-[110px]">{ui("audit.actor")}</TableHead>
                <TableHead className="w-[120px]">{ui("audit.ip")}</TableHead>
                <TableHead className="w-[140px]">{ui("audit.resource")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loading && items.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={8} className="h-24 text-center text-sm text-muted-foreground">
                    {ui("common.loading")}
                  </TableCell>
                </TableRow>
              ) : items.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={8} className="h-24 text-center">
                    <div className="text-sm font-medium">{ui("audit.empty")}</div>
                    <div className="mt-1 text-xs text-muted-foreground">{ui("audit.emptyHint")}</div>
                  </TableCell>
                </TableRow>
              ) : (
                items.map((e) => (
                  <TableRow key={e.id}>
                    <TableCell className="whitespace-nowrap tabular-nums text-xs text-muted-foreground">
                      {fmtTime(e.at)}
                    </TableCell>
                    <TableCell className="max-w-[420px] truncate text-sm">{e.message}</TableCell>
                    <TableCell>
                      <Badge variant="outline">{e.category || "—"}</Badge>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">{e.action || "—"}</TableCell>
                    <TableCell>{resultBadge(e.result)}</TableCell>
                    <TableCell className="text-xs">{e.actor || "—"}</TableCell>
                    <TableCell className="font-mono text-xs">{e.ip || "—"}</TableCell>
                    <TableCell className="font-mono text-xs text-muted-foreground">{e.resource || "—"}</TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </div>

        {total > PAGE_SIZE ? (
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>
              {page} / {Math.ceil(total / PAGE_SIZE)}
            </span>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant="outline"
                className="h-7 text-xs"
                disabled={page <= 1}
                onClick={() => {
                  const next = page - 1;
                  setPage(next);
                  void load(filter, next);
                }}
              >
                {ui("common.previous")}
              </Button>
              <Button
                size="sm"
                variant="outline"
                className="h-7 text-xs"
                disabled={page >= Math.ceil(total / PAGE_SIZE)}
                onClick={() => {
                  const next = page + 1;
                  setPage(next);
                  void load(filter, next);
                }}
              >
                {ui("common.next")}
              </Button>
            </div>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
