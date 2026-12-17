"use client";

// 供应链（供应商 / 供应链资产）——对照原项目截图 b11414c3 / supply-chain.js：
//   项目下拉 + 刷新 + 导出 Excel；正文三区块：
//     1) 供应链公司（名称含 供应链/供应/物流）
//     2) 供应链数字化资产（按主域名集群）
//     3) 供应链事实（收集结论，category ∈ supplychain/supply/icp/contacts/financing/...）
// 数据源：GET /api/projects、GET /api/projects/{id}/fact-graph、GET /api/projects/{id}/facts、
//         GET /api/assets?project_id=...

import * as React from "react";

import {
  Building2Icon,
  DownloadIcon,
  GitBranchIcon,
  GlobeIcon,
  ListTreeIcon,
  Loader2Icon,
  RefreshCwIcon,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useUITranslation } from "@/i18n/use-ui-translation";
import { api } from "@/lib/api";
import type { Asset, DSHProject } from "@/lib/types";
import { cn } from "@/lib/utils";

type FactNode = { fact_key: string; category: string; summary: string; label?: string };
type FactRow = { fact_key: string; category: string; summary: string; body: string };

// 原项目 supply-chain.js renderFactBlocks 的 ALLOW 白名单（非公司类事实区块）。
const FACT_ALLOW = new Set(["supplychain", "supply", "icp", "contacts", "financing", "infra", "business", "asset", "general"]);

const SUPPLY_COMPANY_RE = /供应链|供应|物流/;

function parseBody(raw: string): Record<string, unknown> {
  if (!raw) return {};
  try {
    const b = JSON.parse(raw);
    if (b && typeof b === "object" && !Array.isArray(b)) return b as Record<string, unknown>;
  } catch {
    /* ignore */
  }
  try {
    const m = raw.match(/\{[\s\S]*\}/);
    if (m) {
      const b = JSON.parse(m[0]);
      if (b && typeof b === "object" && !Array.isArray(b)) return b as Record<string, unknown>;
    }
  } catch {
    /* ignore */
  }
  return {};
}

function assetHost(a: Asset): string {
  if (a.domain) return a.domain;
  if (a.root_domain) return a.root_domain;
  if (a.url) {
    try {
      return new URL(a.url).host;
    } catch {
      return a.url;
    }
  }
  if (a.ip) return a.ip;
  return "";
}

function rootOf(host: string): string {
  const parts = host.split(".").filter(Boolean);
  if (parts.length <= 2) return host;
  return parts.slice(-2).join(".");
}

function factText(b: Record<string, unknown>, fallback: string): string {
  const parts: string[] = [];
  for (const k of Object.keys(b)) {
    const v = b[k];
    if (v == null) continue;
    if (typeof v === "object") {
      const arr = Array.isArray(v) ? v : [v];
      for (const x of arr) {
        if (x && typeof x === "object") {
          const rec = x as Record<string, unknown>;
          const pick = rec.domain || rec.url || rec.name || rec.email || rec.host || rec.title;
          if (pick) parts.push(String(Array.isArray(pick) ? pick.join(",") : pick));
        } else if (x != null) {
          parts.push(String(x));
        }
      }
    } else if (typeof v === "string" && v.length < 300) {
      parts.push(v);
    } else if (typeof v === "number") {
      parts.push(String(v));
    }
  }
  const txt = parts.length ? parts.join(" · ") : fallback;
  return txt.slice(0, 220);
}

export default function SupplyChainPage() {
  const { ui } = useUITranslation();
  const [projects, setProjects] = React.useState<DSHProject[]>([]);
  const [projectId, setProjectId] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState("");
  const [nodes, setNodes] = React.useState<FactNode[]>([]);
  const [facts, setFacts] = React.useState<FactRow[]>([]);
  const [assets, setAssets] = React.useState<Asset[]>([]);

  const loadProjects = React.useCallback(async () => {
    try {
      const list = await api.projects();
      setProjects(list);
      setProjectId((cur) => cur || (list[0]?.id ?? ""));
      if (list.length === 0) setLoading(false);
    } catch (e) {
      setError((e as Error).message);
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  const loadAll = React.useCallback(async (pid: string) => {
    if (!pid) {
      setNodes([]);
      setFacts([]);
      setAssets([]);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const [graph, flist, assetsRes] = await Promise.all([
        api.factGraph(pid).catch(() => ({ nodes: [] as FactNode[], edges: [] })),
        api.projectFacts(pid).catch(() => [] as FactRow[]),
        api.projectAssets(pid, "", 500, 0).catch(() => ({ assets: [] as Asset[], total: 0 })),
      ]);
      setNodes((graph.nodes ?? []) as FactNode[]);
      setFacts(flist as FactRow[]);
      setAssets(assetsRes.assets ?? []);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadAll(projectId);
  }, [projectId, loadAll]);

  const bodyByKey = React.useMemo(() => {
    const m: Record<string, string> = {};
    for (const f of facts) if (f && f.fact_key) m[f.fact_key] = f.body || "";
    return m;
  }, [facts]);

  // 供应链公司：公司类事实且名称包含 供应链/供应/物流
  const supplyCompanies = React.useMemo(
    () =>
      nodes.filter((n) => {
        const name = n.summary || n.label || n.fact_key;
        return (n.category === "company" || (n.fact_key || "").startsWith("company/")) && SUPPLY_COMPANY_RE.test(name);
      }),
    [nodes],
  );

  // 供应链数字化资产：按主域名集群
  const assetClusters = React.useMemo(() => {
    const m = new Map<string, Asset[]>();
    for (const a of assets) {
      const host = assetHost(a);
      if (!host) continue;
      const root = rootOf(host);
      const arr = m.get(root) ?? [];
      arr.push(a);
      m.set(root, arr);
    }
    return [...m.entries()]
      .map(([root, list]) => ({ root, list, count: list.length }))
      .sort((a, b) => b.count - a.count);
  }, [assets]);

  // 供应链事实（收集结论）：非公司类、category 在白名单中
  const factGroups = React.useMemo(() => {
    const m = new Map<string, FactNode[]>();
    for (const n of nodes) {
      const cat = n.category || "other";
      if (cat === "company") continue;
      if (!FACT_ALLOW.has(cat)) continue;
      const arr = m.get(cat) ?? [];
      arr.push(n);
      m.set(cat, arr);
    }
    return [...m.entries()];
  }, [nodes]);

  const totalAssets = assets.length;

  function exportCsv() {
    const rows: string[][] = [["区块", "名称/主域名", "分类", "数量/摘要", "详情"]];
    for (const c of supplyCompanies) {
      const raw = c.summary || c.label || c.fact_key;
      rows.push(["供应链公司", raw, c.category, "1", factText(parseBody(bodyByKey[c.fact_key] ?? ""), raw)]);
    }
    for (const cl of assetClusters) {
      rows.push(["供应链数字化资产", cl.root, "domain", String(cl.count), cl.list.map(assetHost).join(" | ").slice(0, 300)]);
    }
    for (const [cat, list] of factGroups) {
      for (const n of list) {
        const raw = n.summary || n.label || n.fact_key;
        rows.push(["供应链事实", raw, cat, "1", factText(parseBody(bodyByKey[n.fact_key] ?? ""), raw)]);
      }
    }
    const esc = (v: string) => `"${v.replace(/"/g, '""')}"`;
    const csv = rows.map((r) => r.map(esc).join(",")).join("\n");
    const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `supply-chain-${projectId}-${Date.now()}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4">
      {/* Header：供应链（供应商/供应链资产） */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <GitBranchIcon className="size-5" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{ui("supply.title")}</h1>
            <p className="text-muted-foreground text-sm">{ui("supply.subtitle")}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Select value={projectId || "__none__"} onValueChange={(v) => setProjectId(v === "__none__" ? "" : v)}>
            <SelectTrigger size="sm" className="h-8 w-52">
              <SelectValue placeholder={ui("supply.chooseProject")} />
            </SelectTrigger>
            <SelectContent>
              <SelectGroup>
                {projects.length === 0 ? <SelectItem value="__none__">{ui("equity.noProjects")}</SelectItem> : null}
                {projects.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.name}
                  </SelectItem>
                ))}
              </SelectGroup>
            </SelectContent>
          </Select>
          <Button size="sm" variant="outline" onClick={() => void loadAll(projectId)} disabled={loading || !projectId}>
            <RefreshCwIcon className={cn("size-4", loading && "animate-spin")} />
            {ui("supply.refresh")}
          </Button>
          <Button
            size="sm"
            className="bg-[#e60012] text-white hover:bg-[#c9000f]"
            onClick={exportCsv}
            disabled={supplyCompanies.length + assetClusters.length + factGroups.length === 0}
          >
            <DownloadIcon />
            {ui("supply.exportExcel")}
          </Button>
        </div>
      </div>

      {error ? (
        <div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
          {ui("supply.loadFailed", { message: error })}
        </div>
      ) : null}

      {loading ? (
        <div className="text-muted-foreground flex items-center justify-center gap-2 py-16 text-sm">
          <Loader2Icon className="size-4 animate-spin" />
          {ui("common.loading")}
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          {/* 1) 供应链公司 */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <span className="inline-block h-3.5 w-1 rounded-full bg-[#e60012]" />
                {ui("supply.sectionCompanies")}
                <Badge variant="outline" className="text-[10px] tabular-nums">
                  {supplyCompanies.length}
                </Badge>
              </CardTitle>
            </CardHeader>
            <CardContent>
              {supplyCompanies.length === 0 ? (
                <div className="text-muted-foreground py-6 text-center text-xs">{ui("supply.emptyCompanies")}</div>
              ) : (
                <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                  {supplyCompanies.map((n) => {
                    const raw = n.summary || n.label || n.fact_key;
                    const b = parseBody(bodyByKey[n.fact_key] ?? "");
                    return (
                      <div key={n.fact_key} className="hover:bg-muted/40 flex items-start gap-2 rounded-lg border p-2.5 text-xs">
                        <Building2Icon className="text-muted-foreground mt-0.5 size-3.5 shrink-0" />
                        <div className="min-w-0 flex-1">
                          <div className="truncate font-medium" title={raw}>
                            {raw}
                          </div>
                          <div className="text-muted-foreground mt-0.5 truncate text-[11px]" title={factText(b, raw)}>
                            {factText(b, raw)}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>

          {/* 2) 供应链数字化资产（按主域名集群） */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <span className="inline-block h-3.5 w-1 rounded-full bg-[#e60012]" />
                {ui("supply.sectionAssets")}
                <Badge variant="outline" className="text-[10px] tabular-nums">
                  {assetClusters.length}
                </Badge>
                <span className="text-muted-foreground text-[10px] font-normal tabular-nums">
                  {ui("supply.assetTotal", { count: totalAssets })}
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent>
              {assetClusters.length === 0 ? (
                <div className="text-muted-foreground py-6 text-center text-xs">{ui("supply.emptyAssets")}</div>
              ) : (
                <div className="grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-3">
                  {assetClusters.map((cl) => (
                    <div key={cl.root} className="rounded-lg border p-2.5">
                      <div className="flex items-center gap-1.5">
                        <GlobeIcon className="text-muted-foreground size-3.5 shrink-0" />
                        <span className="min-w-0 flex-1 truncate text-xs font-medium" title={cl.root}>
                          {cl.root}
                        </span>
                        <Badge variant="secondary" className="text-[10px] tabular-nums">
                          {cl.count}
                        </Badge>
                      </div>
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {cl.list.slice(0, 6).map((a) => (
                          <span
                            key={a.id}
                            className="bg-muted/60 max-w-[12rem] truncate rounded px-1.5 py-0.5 font-mono text-[10px]"
                            title={assetHost(a)}
                          >
                            {assetHost(a)}
                          </span>
                        ))}
                        {cl.list.length > 6 ? (
                          <span className="text-muted-foreground text-[10px]">+{cl.list.length - 6}</span>
                        ) : null}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* 3) 供应链事实（收集结论） */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-sm">
                <span className="inline-block h-3.5 w-1 rounded-full bg-[#e60012]" />
                {ui("supply.sectionFacts")}
                <Badge variant="outline" className="text-[10px] tabular-nums">
                  {factGroups.reduce((n, [, list]) => n + list.length, 0)}
                </Badge>
              </CardTitle>
            </CardHeader>
            <CardContent>
              {factGroups.length === 0 ? (
                <div className="text-muted-foreground py-6 text-center text-xs">{ui("supply.emptyFacts")}</div>
              ) : (
                <div className="flex flex-col gap-3">
                  {factGroups.map(([cat, list]) => (
                    <div key={cat}>
                      <div className="text-muted-foreground mb-1.5 flex items-center gap-1.5 text-[11px] font-medium">
                        <ListTreeIcon className="size-3" />
                        <span className="uppercase tracking-wide">{cat}</span>
                        <span className="tabular-nums">({list.length})</span>
                      </div>
                      <div className="flex flex-col gap-1">
                        {list.slice(0, 20).map((n) => {
                          const raw = n.summary || n.label || n.fact_key;
                          const b = parseBody(bodyByKey[n.fact_key] ?? "");
                          return (
                            <div key={n.fact_key} className="hover:bg-muted/40 flex items-center gap-2 rounded-md border px-2 py-1.5 text-[11px]">
                              <span className="min-w-0 max-w-[14rem] shrink-0 truncate font-medium" title={raw}>
                                {raw}
                              </span>
                              <span className="text-muted-foreground min-w-0 flex-1 truncate text-[11px]" title={factText(b, raw)}>
                                {factText(b, raw)}
                              </span>
                            </div>
                          );
                        })}
                        {list.length > 20 ? (
                          <div className="text-muted-foreground text-[10px]">
                            {ui("supply.moreItems", { count: list.length - 20 })}
                          </div>
                        ) : null}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
