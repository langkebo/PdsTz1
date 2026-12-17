"use client";

// 漏洞观察（漏洞统计）——对照原项目截图 9dddc24c：
//   项目下拉（全部渗透项目 / 单个项目）+「总漏洞」大字 + 五档等级占比条
//   （严重/高危/中危/低危/信息）+ 状态分布 + 最近 N 天趋势 + 漏洞类型 Top N。
// 数据源：GET /api/exploration/findings/insights?project_id=&days=30

import * as React from "react";

import Link from "next/link";

import { ArrowLeftIcon, BugIcon, RefreshCwIcon, ShieldAlertIcon, TrendingUpIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useUITranslation } from "@/i18n/use-ui-translation";
import { api } from "@/lib/api";
import type { FindingInsights } from "@/lib/types";
import { cn } from "@/lib/utils";

const SEV_COLOR: Record<string, string> = {
  critical: "bg-red-600",
  high: "bg-orange-500",
  medium: "bg-amber-500",
  low: "bg-slate-400",
  info: "bg-emerald-500",
};

const SEV_BADGE: Record<string, string> = {
  critical: "bg-red-600 text-white hover:bg-red-600",
  high: "bg-orange-500 text-white hover:bg-orange-500",
  medium: "bg-amber-500 text-white hover:bg-amber-500",
  low: "bg-slate-400 text-white hover:bg-slate-400",
  info: "bg-emerald-500 text-white hover:bg-emerald-500",
};

const DAY_OPTIONS = [7, 30, 90];

export default function FindingsInsightsPage() {
  const { ui, i18n } = useUITranslation();
  const isEn = /^en(?:-|$)/i.test(i18n.resolvedLanguage ?? i18n.language ?? "");
  const [projectId, setProjectId] = React.useState("");
  const [days, setDays] = React.useState(30);
  const [data, setData] = React.useState<FindingInsights | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState("");

  const load = React.useCallback(async () => {
    setLoading(true);
    try {
      setData(await api.findingInsights(projectId, days));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [projectId, days]);

  React.useEffect(() => {
    void load();
  }, [load]);

  const sevLabel = (b: { key: string; label: string }) => {
    if (!isEn) return b.label;
    return (
      {
        critical: "Critical",
        high: "High",
        medium: "Medium",
        low: "Low",
        info: "Info",
      }[b.key] ?? b.label
    );
  };

  const maxTrend = Math.max(1, ...(data?.trend ?? []).map((t) => t.count));
  const maxClass = Math.max(1, ...(data?.top_classes ?? []).map((c) => c.count));

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <ShieldAlertIcon className="size-5" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{ui("insights.title")}</h1>
            <p className="text-muted-foreground text-sm">{ui("insights.subtitle")}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Select value={projectId || "__all__"} onValueChange={(v) => setProjectId(v === "__all__" ? "" : v)}>
            <SelectTrigger size="sm" className="h-8 w-52">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                <SelectItem value="__all__">{ui("assets.allProjects")}</SelectItem>
                {(data?.projects ?? []).map((p) => (
                  <SelectItem key={p.project_id} value={String(p.project_id)}>
                    {p.name} ({p.count})
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
          <div className="inline-flex items-center rounded-lg bg-muted p-[3px]">
            {DAY_OPTIONS.map((d) => (
              <button
                key={d}
                type="button"
                onClick={() => setDays(d)}
                className={cn(
                  "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                  days === d ? "bg-primary text-primary-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {ui("insights.days", { n: d })}
              </button>
            ))}
          </div>
          <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
            <RefreshCwIcon className={cn("size-4", loading && "animate-spin")} />
            {ui("projects.refresh")}
          </Button>
          <Button size="sm" variant="outline" asChild>
            <Link href="/function/findings">
              <ArrowLeftIcon />
              {ui("insights.backToFindings")}
            </Link>
          </Button>
        </div>
      </div>

      {error ? (
        <div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
          {ui("insights.loadFailed", { message: error })}
        </div>
      ) : null}

      {/* 主统计卡：对照截图「全部项目漏洞统计」+ 总漏洞 */}
      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-4">
          <div>
            <CardTitle className="text-base">
              {projectId
                ? ui("insights.projectStats", { name: (data?.projects ?? []).find((p) => String(p.project_id) === projectId)?.name ?? projectId })
                : ui("insights.allProjectStats")}
            </CardTitle>
            <p className="text-muted-foreground mt-1 text-xs">
              {ui("insights.coveredProjects", { covered: data?.projects_covered ?? 0, total: data?.projects_total ?? 0 })}
            </p>
          </div>
          <div className="text-right">
            <div className={cn("text-3xl font-bold tabular-nums text-[#e60012]")}>{loading && !data ? "…" : (data?.total ?? 0)}</div>
            <div className="text-muted-foreground text-xs">{ui("insights.totalVulns")}</div>
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {(data?.by_severity ?? []).map((b) => (
            <div key={b.key} className="flex items-center gap-3">
              <Badge className={cn("w-12 shrink-0 justify-center text-[11px]", SEV_BADGE[b.key] ?? "")}>{sevLabel(b)}</Badge>
              <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
                <div className={cn("h-full rounded-full transition-all", SEV_COLOR[b.key] ?? "bg-slate-400")} style={{ width: `${b.pct}%` }} />
              </div>
              <span className="w-16 shrink-0 text-right text-xs tabular-nums">{b.count}</span>
              <span className="text-muted-foreground w-12 shrink-0 text-right text-xs tabular-nums">{b.pct}%</span>
            </div>
          ))}
          {(data?.total ?? 0) === 0 ? (
            <div className="text-muted-foreground py-6 text-center text-sm">{ui("insights.empty")}</div>
          ) : null}
        </CardContent>
      </Card>

      {/* 状态分布 + 漏洞类型 Top N */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <BugIcon className="size-4" />
              {ui("insights.byStatus")}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            {(data?.by_status ?? []).length === 0 ? (
              <div className="text-muted-foreground text-xs">{ui("insights.empty")}</div>
            ) : (
              (data?.by_status ?? []).map((s) => (
                <div key={s.key} className="flex items-center gap-2 text-xs">
                  <span className="w-28 shrink-0 font-mono">{s.key}</span>
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
                    <div className="h-full rounded-full bg-primary/70" style={{ width: `${s.pct}%` }} />
                  </div>
                  <span className="w-10 shrink-0 text-right tabular-nums">{s.count}</span>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <TrendingUpIcon className="size-4" />
              {ui("insights.topClasses")}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            {(data?.top_classes ?? []).length === 0 ? (
              <div className="text-muted-foreground text-xs">{ui("insights.empty")}</div>
            ) : (
              (data?.top_classes ?? []).map((c) => (
                <div key={c.class} className="flex items-center gap-2 text-xs">
                  <span className="w-40 shrink-0 truncate" title={c.class}>
                    {c.class}
                  </span>
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
                    <div className="h-full rounded-full bg-[#e60012]/70" style={{ width: `${(c.count / maxClass) * 100}%` }} />
                  </div>
                  <span className="w-10 shrink-0 text-right tabular-nums">{c.count}</span>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      {/* 趋势（最近 N 天） */}
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">{ui("insights.trendTitle", { n: data?.trend_days ?? days })}</CardTitle>
        </CardHeader>
        <CardContent>
          {(data?.trend ?? []).length === 0 ? (
            <div className="text-muted-foreground py-6 text-center text-xs">{ui("insights.trendEmpty")}</div>
          ) : (
            <div className="flex h-36 items-end gap-1.5">
              {(data?.trend ?? []).map((t) => (
                <div key={t.date} className="group flex min-w-0 flex-1 flex-col items-center gap-1" title={`${t.date}: ${t.count}`}>
                  <div className="flex h-28 w-full flex-col justify-end gap-0.5">
                    {t.high > 0 ? (
                      <div className="rounded-t-sm bg-red-500" style={{ height: `${Math.max(4, (t.high / maxTrend) * 100)}%` }} />
                    ) : null}
                    <div
                      className="rounded-sm bg-primary/60 group-hover:bg-primary"
                      style={{ height: `${Math.max(2, ((t.count - t.high) / maxTrend) * 100)}%` }}
                    />
                  </div>
                  <span className="text-muted-foreground hidden w-full truncate text-center text-[9px] sm:block">
                    {t.date.slice(5)}
                  </span>
                </div>
              ))}
            </div>
          )}
          <div className="text-muted-foreground mt-2 flex items-center gap-4 text-[10px]">
            <span className="flex items-center gap-1">
              <span className="size-2 rounded-sm bg-red-500" />
              {ui("insights.legendHigh")}
            </span>
            <span className="flex items-center gap-1">
              <span className="size-2 rounded-sm bg-primary/60" />
              {ui("insights.legendOther")}
            </span>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
