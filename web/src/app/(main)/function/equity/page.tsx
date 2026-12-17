"use client";

// 股权穿透（子孙公司）——对照原项目截图 6048ce1c / supply-chain.js：
//   项目下拉 + 刷新 + 导出 Excel；正文「公司层级（基于项目事实图，contains = 持股/控股关系）」。
// 数据源：
//   GET /api/projects                    项目列表
//   GET /api/projects/{id}/fact-graph    事实节点 + 边（contains = 持股/控股）
//   GET /api/projects/{id}/facts         事实正文（body 含法人/城市/注册资本/信用代码/持股比例等）
// 树：边 source → target 且 type/edge_type = contains；category=company 或 fact_key 以 company/ 开头
// 的节点视为公司；无父节点的公司为根。支持展开/收起、全部展开/收起、导出 CSV。

import * as React from "react";

import { toast } from "sonner";

import {
  ChevronDownIcon,
  ChevronRightIcon,
  DownloadIcon,
  GitBranchIcon,
  Loader2Icon,
  RefreshCwIcon,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useUITranslation } from "@/i18n/use-ui-translation";
import { api } from "@/lib/api";
import type { DSHProject } from "@/lib/types";
import { cn } from "@/lib/utils";

type FactNode = { fact_key: string; category: string; summary: string; label?: string };
type FactEdge = { source: string; target: string; type?: string; edge_type?: string; confidence?: string };

interface EquityNode {
  key: string;
  name: string;
  body: Record<string, unknown>;
  rawSummary: string;
  children: EquityNode[];
  depth: number;
}

const FIELD_LABELS: Record<string, string> = {
  legal: "法定代表人",
  regcap: "注册资本",
  esdate: "成立日期",
  creditCode: "统一社会信用代码",
  status: "经营状态",
  valuation: "估值",
  stockCode: "股票代码",
  industry: "行业",
  address: "地址",
  website: "官网",
  phone: "电话",
  email: "邮箱",
  shareholder: "股东",
  group: "集团",
  city: "城市",
  ratio: "持股比例",
};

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

function extractCompanyName(raw: string): string {
  if (!raw) return "";
  const s = String(raw).trim();
  let cut = s.length;
  const reBracket =
    /[（(](?=[^（(]*?(持股|控股|对外投资|参保|注册资本|注册|法人|官网|电话|邮箱|信用代码|在营|注销|实缴|万|USD|%|成立|门店))/;
  const m = s.match(reBracket);
  if (m && m.index && m.index > 0) {
    let closeIdx = s.indexOf("）", m.index);
    if (closeIdx < 0) closeIdx = s.indexOf(")", m.index);
    if (closeIdx > 0) {
      const inner = s.slice(m.index + 1, closeIdx);
      if (!/(公司|集团|厂|店|社|部|中心|有限|总店)$/.test(inner)) cut = Math.min(cut, m.index);
    }
  }
  const semi = s.search(/[；;]/);
  if (semi > 0) cut = Math.min(cut, semi);
  const eq = s.search(/[=＝：:]/);
  if (eq > 0) cut = Math.min(cut, eq);
  const comma = s.search(/，/);
  if (comma > 0) {
    const before = s.slice(0, comma);
    if (!/(公司|集团|厂|店|社|部|中心|有限|总店)$/.test(before)) cut = Math.min(cut, comma);
  }
  const name = s.slice(0, cut).trim();
  return name || s;
}

function isCompany(n: FactNode): boolean {
  return n.category === "company" || (n.fact_key || "").startsWith("company/");
}

function buildForest(nodes: FactNode[], edges: FactEdge[], bodies: Record<string, string>): EquityNode[] {
  const byKey = new Map(nodes.map((n) => [n.fact_key, n]));
  const childrenOf = new Map<string, string[]>();
  const hasParent = new Set<string>();
  for (const e of edges) {
    const type = e.type || e.edge_type || "";
    if (type !== "contains") continue;
    if (!byKey.has(e.target)) continue;
    hasParent.add(e.target);
    const arr = childrenOf.get(e.source) ?? [];
    arr.push(e.target);
    childrenOf.set(e.source, arr);
  }
  const build = (key: string, depth: number, seen: Set<string>): EquityNode | null => {
    const n = byKey.get(key);
    if (!n || seen.has(key)) return null;
    seen.add(key);
    const rawSummary = n.summary || n.label || key;
    const node: EquityNode = {
      key,
      name: extractCompanyName(rawSummary) || key,
      body: parseBody(bodies[key] ?? ""),
      rawSummary,
      children: [],
      depth,
    };
    for (const k of childrenOf.get(key) ?? []) {
      const child = build(k, depth + 1, seen);
      if (child) node.children.push(child);
    }
    seen.delete(key);
    return node;
  };
  const roots = nodes.filter((n) => isCompany(n) && !hasParent.has(n.fact_key));
  const out: EquityNode[] = [];
  const seen = new Set<string>();
  for (const r of roots) {
    const built = build(r.fact_key, 0, seen);
    if (built) out.push(built);
  }
  // 兜底：有环或没有根的公司节点也展示出来（标为顶层）
  for (const n of nodes) {
    if (!isCompany(n) || hasParent.has(n.fact_key)) continue;
    if (out.some((x) => x.key === n.fact_key)) continue;
    const built = build(n.fact_key, 0, new Set());
    if (built) out.push(built);
  }
  return out;
}

function countAll(roots: EquityNode[]): { total: number; level1: number; level2: number } {
  let total = 0;
  let level1 = 0;
  let level2 = 0;
  const walk = (n: EquityNode) => {
    total++;
    if (n.depth === 1) level1++;
    if (n.depth === 2) level2++;
    n.children.forEach(walk);
  };
  roots.forEach(walk);
  return { total, level1, level2 };
}

export default function EquityPage() {
  const { ui, i18n } = useUITranslation();
  const isEn = /^en(?:-|$)/i.test(i18n.resolvedLanguage ?? i18n.language ?? "");
  const [projects, setProjects] = React.useState<DSHProject[]>([]);
  const [projectId, setProjectId] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState("");
  const [forest, setForest] = React.useState<EquityNode[]>([]);
  const [nodeCount, setNodeCount] = React.useState(0);
  const [collapsed, setCollapsed] = React.useState<Set<string>>(new Set());
  const [expandedDetail, setExpandedDetail] = React.useState<Set<string>>(new Set());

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

  const loadGraph = React.useCallback(async (pid: string) => {
    if (!pid) {
      setForest([]);
      setNodeCount(0);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const [graph, facts] = await Promise.all([
        api.factGraph(pid).catch(() => ({ nodes: [] as FactNode[], edges: [] as FactEdge[] })),
        api.projectFacts(pid).catch(() => []),
      ]);
      const bodies: Record<string, string> = {};
      for (const f of facts) {
        if (f && f.fact_key) bodies[f.fact_key] = f.body || "";
      }
      const nodes = (graph.nodes ?? []) as FactNode[];
      const edges = (graph.edges ?? []) as FactEdge[];
      const trees = buildForest(nodes, edges, bodies);
      setForest(trees);
      setNodeCount(nodes.filter(isCompany).length);
      setCollapsed(new Set());
      setExpandedDetail(new Set());
    } catch (e) {
      setError((e as Error).message);
      setForest([]);
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadGraph(projectId);
  }, [projectId, loadGraph]);

  const stats = React.useMemo(() => countAll(forest), [forest]);

  function toggle(key: string) {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  function collapseAll(v: boolean) {
    if (!v) {
      setCollapsed(new Set());
      return;
    }
    const all = new Set<string>();
    const walk = (n: EquityNode) => {
      if (n.children.length > 0) all.add(n.key);
      n.children.forEach(walk);
    };
    forest.forEach(walk);
    setCollapsed(all);
  }

  function exportCsv() {
    if (forest.length === 0) return;
    const rows: string[][] = [["层级", "公司名称", "持股比例", "法定代表人", "城市", "注册资本", "统一社会信用代码", "经营状态", "母公司"]];
    const walk = (n: EquityNode, parent: string) => {
      const b = n.body;
      rows.push([
        String(n.depth + 1),
        n.name,
        String(b.ratio ?? ""),
        String(b.legal ?? b.fr ?? ""),
        String(b.city ?? ""),
        String(b.regcap ?? ""),
        String(b.creditCode ?? ""),
        String(b.status ?? ""),
        parent,
      ]);
      n.children.forEach((c) => walk(c, n.name));
    };
    forest.forEach((r) => walk(r, ""));
    const esc = (v: string) => `"${v.replace(/"/g, '""')}"`;
    const csv = rows.map((r) => r.map(esc).join(",")).join("\n");
    const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `equity-${projectId}-${Date.now()}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  const fieldLabel = (k: string) => (isEn ? k : (FIELD_LABELS[k] ?? k));

  const renderNode = (n: EquityNode, parentName: string): React.ReactNode => {
    const hasKids = n.children.length > 0;
    const isCollapsed = collapsed.has(n.key);
    const detailOpen = expandedDetail.has(n.key);
    const b = n.body;
    const ratio = b.ratio;
    const metaPairs: [string, string][] = [];
    if (b.legal) metaPairs.push(["legal", String(b.legal)]);
    if (b.city) metaPairs.push(["city", String(b.city)]);
    if (b.creditCode) metaPairs.push(["creditCode", String(b.creditCode)]);
    if (b.regcap) metaPairs.push(["regcap", String(b.regcap)]);
    if (parentName) metaPairs.push(["parent", parentName]);
    const extraKeys = Object.keys(b).filter(
      (k) => !["legal", "city", "creditCode", "regcap", "ratio", "name"].includes(k) && b[k] !== "" && b[k] != null,
    );
    const detailKeys = Object.keys(b).filter((k) => b[k] !== "" && b[k] != null);

    return (
      <div key={n.key} className={cn("space-y-1.5", n.depth > 0 && "border-l pl-4")}>
        <div
          className={cn(
            "rounded-lg border p-2.5 transition-colors",
            n.depth === 0 ? "border-primary/30 bg-primary/[0.03]" : "hover:bg-muted/40",
          )}
        >
          <div className="flex flex-wrap items-center gap-1.5">
            {hasKids ? (
              <button
                type="button"
                onClick={() => toggle(n.key)}
                className="text-muted-foreground hover:text-foreground rounded p-0.5"
                aria-label={isCollapsed ? ui("equity.expand") : ui("equity.collapse")}
              >
                {isCollapsed ? <ChevronRightIcon className="size-3.5" /> : <ChevronDownIcon className="size-3.5" />}
              </button>
            ) : (
              <span className="size-4" />
            )}
            <span className="text-sm font-medium">{n.name}</span>
            {ratio != null && ratio !== "" ? (
              <Badge variant="secondary" className="text-[10px]">
                {ui("equity.ratio", { value: String(ratio) })}
              </Badge>
            ) : null}
            {hasKids ? (
              <Badge variant="outline" className="text-[10px]">
                {ui("equity.childrenCount", { count: n.children.length })}
              </Badge>
            ) : null}
            {detailKeys.length > 0 ? (
              <button
                type="button"
                className="text-muted-foreground hover:text-foreground ml-auto text-[10px] underline-offset-2 hover:underline"
                onClick={() =>
                  setExpandedDetail((prev) => {
                    const next = new Set(prev);
                    if (next.has(n.key)) next.delete(n.key);
                    else next.add(n.key);
                    return next;
                  })
                }
              >
                {detailOpen ? ui("equity.hideDetail") : ui("equity.showDetail")}
              </button>
            ) : null}
          </div>
          {metaPairs.length > 0 ? (
            <div className="mt-1.5 grid grid-cols-2 gap-x-4 gap-y-1 pl-5 text-[11px] sm:grid-cols-3">
              {metaPairs.map(([k, v]) => (
                <div key={k} className="flex min-w-0 gap-1">
                  <span className="text-muted-foreground shrink-0">{k === "parent" ? ui("equity.parent") : fieldLabel(k)}</span>
                  <span className="truncate" title={v}>
                    {v}
                  </span>
                </div>
              ))}
            </div>
          ) : null}
          {detailOpen && extraKeys.length > 0 ? (
            <div className="bg-muted/40 mt-2 grid grid-cols-1 gap-1 rounded-md p-2 text-[11px] sm:grid-cols-2">
              {extraKeys.map((k) => (
                <div key={k} className="flex min-w-0 gap-1">
                  <span className="text-muted-foreground shrink-0">{fieldLabel(k)}</span>
                  <span className="break-all">{String(b[k])}</span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
        {hasKids && !isCollapsed ? (
          <div className="space-y-1.5">{n.children.map((c) => renderNode(c, n.name))}</div>
        ) : null}
      </div>
    );
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <GitBranchIcon className="size-5" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{ui("equity.title")}</h1>
            <p className="text-muted-foreground text-sm">{ui("equity.subtitle")}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Select value={projectId || "__none__"} onValueChange={(v) => setProjectId(v === "__none__" ? "" : v)}>
            <SelectTrigger size="sm" className="h-8 w-52">
              <SelectValue placeholder={ui("equity.chooseProject")} />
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
          <Button size="sm" variant="outline" onClick={() => void loadGraph(projectId)} disabled={loading || !projectId}>
            <RefreshCwIcon className={cn("size-4", loading && "animate-spin")} />
            {ui("equity.refresh")}
          </Button>
          <Button
            size="sm"
            className="bg-[#e60012] text-white hover:bg-[#c9000f]"
            onClick={exportCsv}
            disabled={forest.length === 0}
          >
            <DownloadIcon />
            {ui("equity.exportExcel")}
          </Button>
        </div>
      </div>

      {error ? (
        <div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
          {ui("equity.loadFailed", { message: error })}
        </div>
      ) : null}

      {/* 说明条 + 统计 */}
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2 pb-2">
          <CardTitle className="flex items-center gap-2 text-sm">
            <span className="inline-block size-1.5 rounded-full bg-[#e60012]" />
            {ui("equity.levelTitle")}
          </CardTitle>
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant="secondary" className="text-[10px]">
              {ui("equity.statCompanies", { count: nodeCount })}
            </Badge>
            <Badge variant="outline" className="text-[10px]">
              {ui("equity.statRoots", { count: forest.length })}
            </Badge>
            <Badge variant="outline" className="text-[10px]">
              {ui("equity.statLevel1", { count: stats.level1 })}
            </Badge>
            <Badge variant="outline" className="text-[10px]">
              {ui("equity.statLevel2", { count: stats.level2 })}
            </Badge>
            {forest.length > 0 ? (
              <>
                <Button size="sm" variant="ghost" className="h-6 px-2 text-[11px]" onClick={() => collapseAll(false)}>
                  {ui("equity.expandAll")}
                </Button>
                <Button size="sm" variant="ghost" className="h-6 px-2 text-[11px]" onClick={() => collapseAll(true)}>
                  {ui("equity.collapseAll")}
                </Button>
              </>
            ) : null}
          </div>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="text-muted-foreground flex items-center justify-center gap-2 py-16 text-sm">
              <Loader2Icon className="size-4 animate-spin" />
              {ui("common.loading")}
            </div>
          ) : forest.length === 0 ? (
            <div className="flex flex-col items-center justify-center gap-2 py-16 text-center">
              <GitBranchIcon className="text-muted-foreground/40 size-10" />
              <p className="text-sm font-medium">{ui("equity.emptyTitle")}</p>
              <p className="text-muted-foreground max-w-md text-xs">{ui("equity.emptyHint")}</p>
            </div>
          ) : (
            <div className="space-y-2">{forest.map((r) => renderNode(r, ""))}</div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
