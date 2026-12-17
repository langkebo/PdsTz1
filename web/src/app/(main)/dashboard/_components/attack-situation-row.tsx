"use client";

// 攻击态势中心（对照原项目截图 8ff35d05）：
//   顶部态势概览条（资产/项目/方向/漏洞/高危/红队）+ 资产统计 + 风险等级雷达
//   + 漏洞 TOP 监测 + 漏洞严重度 × 处置状态 + 漏洞详情。
// 数据来源：
//   资产/项目/方向 → GET /api/assets/projects（server/assets.go assetProjectSummary）
//   漏洞 → api.findings()（dashboard 已加载的 findings 数组）
//   红队 → 活跃任务数（tasksByStatus.running）

import * as React from "react";

import Link from "next/link";

import { ArrowUpRightIcon, BugIcon, FolderKanbanIcon, LayersIcon, RadarIcon, ShieldAlertIcon, TargetIcon } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  PolarAngleAxis,
  PolarGrid,
  Radar,
  RadarChart,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { ChartContainer, type ChartConfig } from "@/components/ui/chart";
import { useLiveTranslation } from "@/i18n/use-live-translation";
import type { Finding } from "@/lib/types";
import { cn } from "@/lib/utils";

interface AssetSummary {
  total_assets: number;
  total_projects: number;
  total_directions: number;
  unassigned: number;
  projects: { project_id: number; project_name: string; total: number; directions: number }[];
}

const SEV_ORDER = ["critical", "high", "medium", "low"] as const;

export function AttackSituationRow({
  summary,
  findings,
  runningTasks,
  taskTotal,
}: {
  summary: AssetSummary | null;
  findings: Finding[];
  runningTasks: number;
  taskTotal: number;
}) {
  const { t: translate } = useLiveTranslation();

  const sevCount = React.useMemo(() => {
    const m: Record<string, number> = { critical: 0, high: 0, medium: 0, low: 0 };
    for (const f of findings) if (f.severity in m) m[f.severity]++;
    return m;
  }, [findings]);

  const statusCount = React.useMemo(() => {
    const m: Record<string, number> = {};
    for (const f of findings) {
      const k = f.status || "pending";
      m[k] = (m[k] ?? 0) + 1;
    }
    return m;
  }, [findings]);

  const radarData = React.useMemo(
    () => [
      { level: translate("overview.sevCritical"), count: sevCount.critical, key: "critical" },
      { level: translate("overview.sevHigh"), count: sevCount.high, key: "high" },
      { level: translate("overview.sevMedium"), count: sevCount.medium, key: "medium" },
      { level: translate("overview.sevLow"), count: sevCount.low, key: "low" },
    ],
    [sevCount, translate],
  );

  const radarMax = Math.max(1, ...radarData.map((d) => d.count));

  const topClasses = React.useMemo(() => {
    const m: Record<string, number> = {};
    for (const f of findings) {
      const k = (f.vulnclass || f.name || translate("overview.unclassified")).trim();
      m[k] = (m[k] ?? 0) + 1;
    }
    return Object.entries(m)
      .sort(([, a], [, b]) => b - a)
      .slice(0, 6)
      .map(([name, count]) => ({ name, count }));
  }, [findings, translate]);

  const sevStatusData = React.useMemo(
    () => SEV_ORDER.map((sev) => {
      const rows = findings.filter((f) => f.severity === sev);
      const pending = rows.filter((f) => (f.status || "pending") === "pending").length;
      return {
        sev: translate(`overview.sev${sev.charAt(0).toUpperCase()}${sev.slice(1)}`),
        total: rows.length,
        pending,
        closed: rows.length - pending,
      };
    }),
    [findings, translate],
  );

  const recentFindings = React.useMemo(
    () => [...findings].sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts)).slice(0, 6),
    [findings],
  );

  const chartConfig = {
    count: { label: translate("overview.vulnCount"), color: "hsl(0 72% 55%)" },
    total: { label: translate("overview.total"), color: "hsl(0 72% 55%)" },
    pending: { label: translate("overview.pending"), color: "hsl(38 92% 50%)" },
    closed: { label: translate("overview.closed"), color: "hsl(160 60% 45%)" },
  } satisfies ChartConfig;

  const overviewCards = [
    {
      key: "assets",
      label: translate("overview.ovAssets"),
      value: summary?.total_assets ?? 0,
      icon: LayersIcon,
      tone: "text-[#e60012]",
      href: "/function/assets",
    },
    {
      key: "projects",
      label: translate("overview.ovProjects"),
      value: summary?.total_projects ?? 0,
      icon: FolderKanbanIcon,
      tone: "",
      href: "/function/projects",
    },
    {
      key: "directions",
      label: translate("overview.ovDirections"),
      value: summary?.total_directions ?? 0,
      icon: TargetIcon,
      tone: "",
      href: "/function/findings/insights",
    },
    {
      key: "vulns",
      label: translate("overview.ovVulns"),
      value: findings.length,
      icon: BugIcon,
      tone: "text-[#e60012]",
      href: "/function/findings",
    },
    {
      key: "high",
      label: translate("overview.ovHigh"),
      value: sevCount.critical + sevCount.high,
      icon: ShieldAlertIcon,
      tone: "text-orange-500",
      href: "/function/findings/insights",
    },
    {
      key: "redteam",
      label: translate("overview.ovRedTeam"),
      value: runningTasks,
      icon: RadarIcon,
      tone: "",
      href: "/function/tasks",
    },
  ];

  return (
    <div className="flex flex-col gap-3">
      {/* 顶部态势概览条 */}
      <Card className="px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="inline-block h-4 w-1 rounded-full bg-[#e60012]" />
            <span className="text-sm font-semibold">{translate("overview.attackCenter")}</span>
            <span className="text-muted-foreground hidden text-[11px] sm:inline">
              {translate("overview.attackCenterHint")}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {overviewCards.map((c) => {
              const Icon = c.icon;
              return (
                <Link
                  key={c.key}
                  href={c.href}
                  className="bg-card hover:border-primary/40 flex min-w-[84px] flex-col items-center rounded-lg border px-3 py-1.5 transition-colors"
                  title={c.label}
                >
                  <span className={cn("text-lg font-bold tabular-nums", c.tone)}>{c.value.toLocaleString()}</span>
                  <span className="text-muted-foreground flex items-center gap-1 text-[10px]">
                    <Icon className="size-3" />
                    {c.label}
                  </span>
                </Link>
              );
            })}
          </div>
        </div>
      </Card>

      {/* 三列：资产统计 | 风险等级雷达 | 漏洞 TOP 监测 */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        {/* 资产统计 */}
        <Card className="p-4">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-xs font-semibold">
              <LayersIcon className="text-muted-foreground size-3.5" />
              {translate("overview.assetStats")}
            </div>
            <Link href="/function/assets" className="text-muted-foreground text-[10px] hover:text-foreground">
              {translate("overview.more")}
            </Link>
          </div>
          <div className="grid grid-cols-3 gap-2">
            {[
              { label: translate("overview.ovAssets"), value: summary?.total_assets ?? 0, tone: "text-[#e60012]" },
              { label: translate("overview.ovProjects"), value: summary?.total_projects ?? 0, tone: "" },
              { label: translate("overview.ovDirections"), value: summary?.total_directions ?? 0, tone: "" },
            ].map((it) => (
              <div key={it.label} className="flex flex-col items-center rounded-lg border py-2.5">
                <span className={cn("text-xl font-bold tabular-nums", it.tone)}>{it.value.toLocaleString()}</span>
                <span className="text-muted-foreground text-[10px]">{it.label}</span>
              </div>
            ))}
          </div>
          {(summary?.projects ?? []).length > 0 ? (
            <div className="mt-3 space-y-1.5">
              <div className="text-muted-foreground text-[10px]">{translate("overview.byProject")}</div>
              {(summary?.projects ?? [])
                .slice()
                .sort((a, b) => b.total - a.total)
                .slice(0, 5)
                .map((p) => (
                  <div key={p.project_id} className="flex items-center gap-2 text-[11px]">
                    <span className="min-w-0 flex-1 truncate" title={p.project_name}>
                      {p.project_name}
                    </span>
                    <span className="text-muted-foreground tabular-nums">{p.total}</span>
                  </div>
                ))}
            </div>
          ) : (
            <div className="text-muted-foreground py-3 text-center text-[11px]">{translate("overview.noProjectAssets")}</div>
          )}
          {summary && summary.unassigned > 0 ? (
            <div className="text-muted-foreground mt-2 border-t pt-2 text-[10px]">
              {translate("overview.unassignedAssets", { count: summary.unassigned })}
            </div>
          ) : null}
        </Card>

        {/* 风险等级雷达 */}
        <Card className="p-4">
          <div className="mb-2 flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-xs font-semibold">
              <RadarIcon className="text-muted-foreground size-3.5" />
              {translate("overview.riskRadar")}
            </div>
            <span className="text-muted-foreground text-[10px] tabular-nums">
              {translate("overview.totalCount", { count: findings.length })}
            </span>
          </div>
          {findings.length === 0 ? (
            <div className="text-muted-foreground flex h-[190px] items-center justify-center text-xs">
              {translate("overview.noVulnRecords")}
            </div>
          ) : (
            <ChartContainer config={chartConfig} className="mx-auto h-[200px] w-full">
              <RadarChart data={radarData} outerRadius="72%">
                <PolarGrid />
                <PolarAngleAxis dataKey="level" tick={{ fontSize: 10 }} />
                <Radar
                  name={translate("overview.vulnCount")}
                  dataKey="count"
                  stroke="hsl(0 72% 55%)"
                  fill="hsl(0 72% 55%)"
                  fillOpacity={0.35}
                />
                <RechartsTooltip
                  formatter={(value) => [String(value), translate("overview.vulnCount")]}
                  contentStyle={{ fontSize: 11 }}
                />
              </RadarChart>
            </ChartContainer>
          )}
          <div className="text-muted-foreground mt-1 text-center text-[10px] tabular-nums">
            {translate("overview.radarMax", { max: radarMax })}
          </div>
        </Card>

        {/* 漏洞 TOP 监测 */}
        <Card className="p-4">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-xs font-semibold">
              <ShieldAlertIcon className="text-muted-foreground size-3.5" />
              {translate("overview.vulnTop")}
            </div>
            <span className="text-muted-foreground text-[10px] tabular-nums">
              {translate("overview.topCount", { count: topClasses.length })}
            </span>
          </div>
          {topClasses.length === 0 ? (
            <div className="text-muted-foreground flex h-[170px] items-center justify-center text-xs">
              {translate("overview.noVulnRecords")}
            </div>
          ) : (
            <div className="space-y-2">
              {topClasses.map((c) => {
                const max = topClasses[0]?.count || 1;
                return (
                  <div key={c.name} className="flex items-center gap-2 text-[11px]">
                    <span className="min-w-0 flex-1 truncate" title={c.name}>
                      {c.name}
                    </span>
                    <div className="bg-muted h-1.5 w-20 overflow-hidden rounded-full">
                      <div className="h-full rounded-full bg-[#e60012]/70" style={{ width: `${(c.count / max) * 100}%` }} />
                    </div>
                    <span className="w-6 text-right tabular-nums">{c.count}</span>
                  </div>
                );
              })}
            </div>
          )}
        </Card>
      </div>

      {/* 下排：漏洞严重度 × 处置状态 | 漏洞详情 */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        <Card className="p-4 lg:col-span-2">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-xs font-semibold">
              <BugIcon className="text-muted-foreground size-3.5" />
              {translate("overview.sevStatusTitle")}
            </div>
            <span className="text-muted-foreground text-[10px]">{translate("overview.sevStatusHint")}</span>
          </div>
          <ChartContainer config={chartConfig} className="h-[180px] w-full">
            <BarChart data={sevStatusData} margin={{ top: 4, right: 4, bottom: 0, left: 0 }} maxBarSize={36}>
              <CartesianGrid vertical={false} />
              <XAxis dataKey="sev" tickLine={false} axisLine={false} tick={{ fontSize: 10 }} />
              <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fontSize: 10 }} width={28} />
              <RechartsTooltip contentStyle={{ fontSize: 11 }} />
              <Bar dataKey="pending" stackId="s" fill="var(--color-pending)" radius={[0, 0, 0, 0]} />
              <Bar dataKey="closed" stackId="s" fill="var(--color-closed)" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ChartContainer>
          <div className="text-muted-foreground mt-1 flex items-center gap-4 text-[10px]">
            <span className="flex items-center gap-1">
              <span className="size-2 rounded-sm bg-[var(--color-pending)]" />
              {translate("overview.pending")} {statusCount.pending ?? 0}
            </span>
            <span className="flex items-center gap-1">
              <span className="size-2 rounded-sm bg-[var(--color-closed)]" />
              {translate("overview.closed")} {findings.length - (statusCount.pending ?? 0)}
            </span>
          </div>
        </Card>

        <Card className="p-4">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-xs font-semibold">
              <BugIcon className="text-muted-foreground size-3.5" />
              {translate("overview.vulnDetail")}
            </div>
            <Link href="/function/findings" className="text-muted-foreground flex items-center gap-0.5 text-[10px] hover:text-foreground">
              {translate("overview.more")}
              <ArrowUpRightIcon className="size-2.5" />
            </Link>
          </div>
          {recentFindings.length === 0 ? (
            <div className="text-muted-foreground py-8 text-center text-xs">{translate("overview.noVulnRecords")}</div>
          ) : (
            <div className="space-y-1.5">
              {recentFindings.map((f) => (
                <Link
                  key={f.id}
                  href={`/function/findings/detail?id=${f.finding_id ?? f.id}`}
                  className="hover:bg-muted/40 flex items-center gap-2 rounded-md border px-2 py-1.5 text-[11px]"
                >
                  <Badge
                    variant="outline"
                    className={cn(
                      "shrink-0 px-1 py-0 text-[9px]",
                      f.severity === "critical"
                        ? "border-red-500/40 text-red-600 dark:text-red-400"
                        : f.severity === "high"
                          ? "border-orange-500/40 text-orange-600 dark:text-orange-400"
                          : f.severity === "medium"
                            ? "border-amber-500/40 text-amber-600 dark:text-amber-400"
                            : "text-muted-foreground",
                    )}
                  >
                    {f.severity}
                  </Badge>
                  <span className="min-w-0 flex-1 truncate">{f.name || f.vulnclass || "—"}</span>
                  <span className="text-muted-foreground shrink-0 text-[9px] tabular-nums">{f.ts?.slice(5, 10) ?? ""}</span>
                </Link>
              ))}
            </div>
          )}
          {taskTotal > 0 ? (
            <div className="text-muted-foreground mt-3 border-t pt-2 text-[10px]">
              {translate("overview.taskCoverage", { running: runningTasks, total: taskTotal })}
            </div>
          ) : null}
        </Card>
      </div>
    </div>
  );
}
