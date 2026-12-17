"use client";

// 信息收集（FOFA / ZoomEye / Quake / Shodan）——对照原项目截图 2f45834c / f0b36d62。
// 结构：01 数据源 → 02 查询方式（自然语言 + 查询语法 + 语法提示）→ 03 返回配置 → 04 返回字段 → 查询结果。
// 数据来源：POST /api/fofa/search（provider 泛化）、POST /api/fofa/parse、POST /api/recon/import。

import * as React from "react";

import { toast } from "sonner";

import {
  AlertCircleIcon,
  DownloadIcon,
  HelpCircleIcon,
  Loader2Icon,
  RefreshCwIcon,
  SearchIcon,
  SparklesIcon,
  UploadIcon,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useUITranslation } from "@/i18n/use-ui-translation";
import { api } from "@/lib/api";
import type { ReconProvider, ReconSearchResult } from "@/lib/types";
import { cn } from "@/lib/utils";

type ProviderKey = "fofa" | "zoomeye" | "quake" | "shodan";

type ProviderConfig = {
  label: string;
  placeholder: string;
  nlPlaceholder: string;
  hint: string;
  fields: string;
  presets: [string, string][];
  fieldPresets: [string, string][];
  guideSummary: string;
  docsUrl: string;
};

const PROVIDERS: Record<ProviderKey, { zh: ProviderConfig; en: ProviderConfig }> = {
  fofa: {
    zh: {
      label: "FOFA",
      placeholder: '例如：app="Apache" && country="CN"',
      nlPlaceholder: "例如：找美国 Missouri 的 Apache 站点，标题包含 Home",
      hint: "查询语法参考 FOFA 文档，支持 && / || / () 等。",
      fields: "host,ip,port,domain,title,protocol,country,province,city,server",
      presets: [
        ["Apache + 中国", 'app="Apache" && country="CN"'],
        ["登录页 + 中国", 'title="登录" && country="CN"'],
        ["指定域名", 'domain="example.com"'],
        ["指定 IP", 'ip="1.1.1.1"'],
      ],
      fieldPresets: [
        ["最小字段", "host,ip,port,domain"],
        ["Web 常用", "host,title,ip,port,domain,protocol,server,icp,country,province,city"],
        ["情报增强", "host,ip,port,domain,title,protocol,country,province,city,server,as_number,as_organization,icp,header,banner"],
      ],
      guideSummary: 'FOFA 使用 field="value" 精确匹配，支持 &&、||、! 和括号组合；字符串建议用双引号包裹。',
      docsUrl: "https://en.fofa.info/api",
    },
    en: {
      label: "FOFA",
      placeholder: 'e.g. app="Apache" && country="CN"',
      nlPlaceholder: "e.g. Apache sites in Missouri, title contains Home",
      hint: "See the FOFA docs; supports && / || / () and more.",
      fields: "host,ip,port,domain,title,protocol,country,province,city,server",
      presets: [
        ["Apache + China", 'app="Apache" && country="CN"'],
        ["Login page + China", 'title="login" && country="CN"'],
        ["Specific domain", 'domain="example.com"'],
        ["Specific IP", 'ip="1.1.1.1"'],
      ],
      fieldPresets: [
        ["Minimal", "host,ip,port,domain"],
        ["Web common", "host,title,ip,port,domain,protocol,server,icp,country,province,city"],
        ["Intel+", "host,ip,port,domain,title,protocol,country,province,city,server,as_number,as_organization,icp,header,banner"],
      ],
      guideSummary: 'FOFA matches field="value" exactly; combine with &&, ||, ! and parentheses; quote strings with double quotes.',
      docsUrl: "https://en.fofa.info/api",
    },
  },
  zoomeye: {
    zh: {
      label: "ZoomEye",
      placeholder: '例如：app="Apache" && country="CN"',
      nlPlaceholder: "例如：找中国的 SSH 服务，排除蜜罐",
      hint: "ZoomEye 支持 app/title/domain/ip/port/country/city 等语法。",
      fields: "ip,port,domain,hostname,title,service,app,country,city",
      presets: [
        ["Apache + 中国", 'app="Apache" && country="CN"'],
        ["SSH 服务", 'service="ssh"'],
        ["指定域名", 'domain="example.com"'],
        ["指定 IP", 'ip="1.1.1.1"'],
      ],
      fieldPresets: [
        ["最小字段", "ip,port,domain,hostname"],
        ["Web 常用", "ip,port,domain,hostname,title,service,app,country,city"],
        ["情报增强", "ip,port,domain,hostname,title,service,app,country,city,org,isp,ssl"],
      ],
      guideSummary: "ZoomEye 支持字段检索、引号短语、AND/OR/NOT 与括号组合；字段名以官方控制台实际支持为准。",
      docsUrl: "https://www.zoomeye.ai/help",
    },
    en: {
      label: "ZoomEye",
      placeholder: 'e.g. app="Apache" && country="CN"',
      nlPlaceholder: "e.g. SSH services in China, excluding honeypots",
      hint: "ZoomEye supports app/title/domain/ip/port/country/city and more.",
      fields: "ip,port,domain,hostname,title,service,app,country,city",
      presets: [
        ["Apache + China", 'app="Apache" && country="CN"'],
        ["SSH service", 'service="ssh"'],
        ["Specific domain", 'domain="example.com"'],
        ["Specific IP", 'ip="1.1.1.1"'],
      ],
      fieldPresets: [
        ["Minimal", "ip,port,domain,hostname"],
        ["Web common", "ip,port,domain,hostname,title,service,app,country,city"],
        ["Intel+", "ip,port,domain,hostname,title,service,app,country,city,org,isp,ssl"],
      ],
      guideSummary: "ZoomEye supports field search, quoted phrases, AND/OR/NOT and parentheses; check the official console for field names.",
      docsUrl: "https://www.zoomeye.ai/help",
    },
  },
  quake: {
    zh: {
      label: "Quake",
      placeholder: '例如：service.name:"http" AND country_cn:"中国"',
      nlPlaceholder: "例如：找中国的 HTTP 服务，标题包含登录",
      hint: "Quake 使用 DSL 语法，常见字段如 service.name、domain、ip、port、country_cn。",
      fields: "ip,port,domain,service.name,service.http.title,location.country_cn,location.province_cn,location.city_cn",
      presets: [
        ["HTTP + 中国", 'service.name:"http" AND country_cn:"中国"'],
        ["443 端口", "port:443"],
        ["指定域名", 'domain:"example.com"'],
        ["指定 IP", 'ip:"1.1.1.1"'],
      ],
      fieldPresets: [
        ["最小字段", "ip,port,domain"],
        ["Web 常用", "ip,port,domain,service.name,service.http.title,location.country_cn,location.city_cn"],
        ["情报增强", "ip,port,domain,service.name,service.http.title,service.http.server,location.country_cn,location.province_cn,location.city_cn,asn"],
      ],
      guideSummary: 'Quake 使用 Lucene/DSL 风格查询，常见形式是 field:"value"，逻辑运算符通常使用 AND、OR、NOT。',
      docsUrl: "https://quake.360.net/quake/#/help",
    },
    en: {
      label: "Quake",
      placeholder: 'e.g. service.name:"http" AND country_cn:"China"',
      nlPlaceholder: "e.g. HTTP services in China with login in the title",
      hint: "Quake uses DSL syntax; common fields include service.name, domain, ip, port, country_cn.",
      fields: "ip,port,domain,service.name,service.http.title,location.country_cn,location.province_cn,location.city_cn",
      presets: [
        ["HTTP + China", 'service.name:"http" AND country_cn:"China"'],
        ["Port 443", "port:443"],
        ["Specific domain", 'domain:"example.com"'],
        ["Specific IP", 'ip:"1.1.1.1"'],
      ],
      fieldPresets: [
        ["Minimal", "ip,port,domain"],
        ["Web common", "ip,port,domain,service.name,service.http.title,location.country_cn,location.city_cn"],
        ["Intel+", "ip,port,domain,service.name,service.http.title,service.http.server,location.country_cn,location.province_cn,location.city_cn,asn"],
      ],
      guideSummary: 'Quake uses Lucene/DSL-style queries, typically field:"value", with AND, OR, NOT operators.',
      docsUrl: "https://quake.360.net/quake/#/help",
    },
  },
  shodan: {
    zh: {
      label: "Shodan",
      placeholder: "例如：apache country:CN",
      nlPlaceholder: "例如：找美国的 Apache 服务器",
      hint: "Shodan 使用 key:value 语法，如 apache country:CN port:443。",
      fields: "ip_str,port,hostnames,domains,org,country_name,product,title,server",
      presets: [
        ["Apache + 中国", "apache country:CN"],
        ["443 端口", "port:443"],
        ["指定域名", "hostname:example.com"],
        ["指定 IP", "ip:1.1.1.1"],
      ],
      fieldPresets: [
        ["最小字段", "ip_str,port,hostnames"],
        ["Web 常用", "ip_str,port,hostnames,domains,org,country_name,product,title,server"],
        ["情报增强", "ip_str,port,hostnames,domains,org,country_name,product,title,server,version,ssl"],
      ],
      guideSummary: "Shodan 使用 key:value 形式，多个条件以空格分隔；支持 country:、port:、hostname: 等。",
      docsUrl: "https://help.shodan.io/the-basics/search-query-fundamentals",
    },
    en: {
      label: "Shodan",
      placeholder: "e.g. apache country:CN",
      nlPlaceholder: "e.g. Apache servers in the United States",
      hint: "Shodan uses key:value syntax, e.g. apache country:CN port:443.",
      fields: "ip_str,port,hostnames,domains,org,country_name,product,title,server",
      presets: [
        ["Apache + China", "apache country:CN"],
        ["Port 443", "port:443"],
        ["Specific domain", "hostname:example.com"],
        ["Specific IP", "ip:1.1.1.1"],
      ],
      fieldPresets: [
        ["Minimal", "ip_str,port,hostnames"],
        ["Web common", "ip_str,port,hostnames,domains,org,country_name,product,title,server"],
        ["Intel+", "ip_str,port,hostnames,domains,org,country_name,product,title,server,version,ssl"],
      ],
      guideSummary: "Shodan uses key:value terms separated by spaces; supports country:, port:, hostname: and more.",
      docsUrl: "https://help.shodan.io/the-basics/search-query-fundamentals",
    },
  },
};

export default function ReconPage() {
  const { ui, i18n } = useUITranslation();
  const isEn = /^en(?:-|$)/i.test(i18n.resolvedLanguage ?? i18n.language ?? "");
  const [provider, setProvider] = React.useState<ProviderKey>("fofa");
  const [providers, setProviders] = React.useState<ReconProvider[]>([]);
  const [query, setQuery] = React.useState("");
  const [nl, setNl] = React.useState("");
  const [size, setSize] = React.useState("100");
  const [page, setPage] = React.useState("1");
  const [fields, setFields] = React.useState(PROVIDERS.fofa.zh.fields);
  const [full, setFull] = React.useState(false);
  const [loading, setLoading] = React.useState(false);
  const [parsing, setParsing] = React.useState(false);
  const [importing, setImporting] = React.useState(false);
  const [error, setError] = React.useState("");
  const [result, setResult] = React.useState<ReconSearchResult | null>(null);
  const [selected, setSelected] = React.useState<Set<number>>(new Set());
  const [showGuide, setShowGuide] = React.useState(false);
  const [projects, setProjects] = React.useState<{ id: string; name: string }[]>([]);
  const [projectId, setProjectId] = React.useState("");

  const cfg = PROVIDERS[provider][isEn ? "en" : "zh"];
  const providerStatus = providers.find((p) => p.provider === provider);
  const keyReady = Boolean(providerStatus?.key_set || providerStatus?.env_key);

  React.useEffect(() => {
    api
      .reconProviders()
      .then(setProviders)
      .catch(() => setProviders([]));
    api
      .projects()
      .then((list) => setProjects(list.map((p) => ({ id: p.id, name: p.name }))))
      .catch(() => setProjects([]));
  }, []);

  React.useEffect(() => {
    setFields(PROVIDERS[provider][isEn ? "en" : "zh"].fields);
    setResult(null);
    setSelected(new Set());
    setError("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [provider, isEn]);

  async function runSearch(e?: React.FormEvent) {
    e?.preventDefault();
    const q = query.trim();
    if (!q) {
      toast.error(ui("recon.enterQuery"));
      return;
    }
    setLoading(true);
    setError("");
    try {
      const r = await api.reconSearch({
        provider,
        query: q,
        size: Math.min(10000, Math.max(1, Number(size) || 100)),
        page: Math.max(1, Number(page) || 1),
        fields: fields.trim(),
        full,
      });
      setResult(r);
      setSelected(new Set());
    } catch (err) {
      setError((err as Error).message);
      setResult(null);
    } finally {
      setLoading(false);
    }
  }

  async function runParse() {
    if (!nl.trim()) {
      toast.error(ui("recon.enterNl"));
      return;
    }
    setParsing(true);
    try {
      const r = await api.reconParse(provider, nl.trim());
      setQuery(r.query);
      toast.success(ui("recon.parseDone"));
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setParsing(false);
    }
  }

  async function importSelected() {
    if (!result || selected.size === 0) return;
    const rows = [...selected].map((i) => result.results[i]).filter(Boolean);
    const assets = rows.map((r) => ({
      target: String(r.host ?? r.url ?? r.ip_str ?? r.ip ?? r.domain ?? r.hostname ?? ""),
      host: r.host ? String(r.host) : undefined,
      domain: r.domain ? String(r.domain) : undefined,
      ip: (r.ip ?? r.ip_str) ? String(r.ip ?? r.ip_str) : undefined,
      port: Number(r.port) || undefined,
    }));
    const valid = assets.filter((a) => a.target);
    if (valid.length === 0) {
      toast.error(ui("recon.noImportable"));
      return;
    }
    setImporting(true);
    try {
      const r = await api.reconImport(projectId, provider, valid);
      toast.success(ui("recon.importDone", { created: r.created, skipped: r.skipped }));
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setImporting(false);
    }
  }

  function exportCsv() {
    if (!result) return;
    const cols = result.fields;
    const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const lines = [cols.map(esc).join(","), ...result.results.map((r) => cols.map((c) => esc(r[c])).join(","))];
    const blob = new Blob(["\uFEFF" + lines.join("\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `recon-${provider}-${Date.now()}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  const allSelected = Boolean(result && result.results.length > 0 && selected.size === result.results.length);

  return (
    <div className="flex flex-1 flex-col gap-4">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <SearchIcon className="size-5" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{ui("recon.title")}</h1>
            <p className="text-muted-foreground text-sm">{ui("recon.subtitle")}</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              setQuery("");
              setNl("");
              setSize("100");
              setPage("1");
              setFields(cfg.fields);
              setFull(false);
              setResult(null);
              setSelected(new Set());
              setError("");
            }}
          >
            {ui("recon.reset")}
          </Button>
          <Button size="sm" onClick={() => void runSearch()} disabled={loading}>
            {loading ? <Loader2Icon className="animate-spin" /> : <SearchIcon />}
            {ui("recon.query")}
          </Button>
        </div>
      </div>

      {/* 01 数据源 + 02 查询方式 */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[16rem_minmax(0,1fr)]">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">
              <span className="mr-1.5 text-xs font-semibold text-[#e60012]">01</span>
              {ui("recon.sectionSource")}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            <Select value={provider} onValueChange={(v) => setProvider(v as ProviderKey)}>
              <SelectTrigger className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectGroup>
                  {(Object.keys(PROVIDERS) as ProviderKey[]).map((k) => (
                    <SelectItem key={k} value={k}>
                      {PROVIDERS[k][isEn ? "en" : "zh"].label}
                    </SelectItem>
                  ))}
                </SelectGroup>
              </SelectContent>
            </Select>
            <p className="text-muted-foreground text-xs leading-relaxed">
              {ui("recon.sourceHint", { env: providerStatus?.env_name ?? "" })}
            </p>
            <Badge variant={keyReady ? "secondary" : "outline"} className="w-fit text-[10px]">
              {keyReady ? ui("recon.keyConfigured") : ui("recon.keyMissing")}
            </Badge>
            {!keyReady ? (
              <a href="/system/settings#recon" className="text-primary text-xs hover:underline">
                {ui("recon.goSettings")}
              </a>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm">
              <span className="mr-1.5 text-xs font-semibold text-[#e60012]">02</span>
              {ui("recon.sectionQuery")}
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            {/* 自然语言 */}
            <div className="space-y-1.5">
              <label className="text-xs font-medium">{ui("recon.nlLabel")}</label>
              <div className="flex gap-2">
                <Input
                  value={nl}
                  onChange={(e) => setNl(e.target.value)}
                  placeholder={cfg.nlPlaceholder}
                  className="flex-1"
                />
                <Button variant="outline" size="sm" onClick={() => void runParse()} disabled={parsing}>
                  {parsing ? <Loader2Icon className="animate-spin" /> : <SparklesIcon />}
                  {ui("recon.aiParse")}
                </Button>
              </div>
              <p className="text-muted-foreground text-[11px]">{ui("recon.parseHint")}</p>
            </div>

            {/* 查询语法 */}
            <form onSubmit={runSearch} className="space-y-1.5">
              <label className="text-xs font-medium">{ui("recon.queryLabel", { provider: cfg.label })}</label>
              <div className="flex gap-2">
                <Input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={cfg.placeholder}
                  className="flex-1 font-mono text-xs"
                />
                <Button type="submit" size="sm" className="bg-[#e60012] text-white hover:bg-[#c9000f]" disabled={loading}>
                  {loading ? <Loader2Icon className="animate-spin" /> : null}
                  {ui("recon.query")}
                </Button>
              </div>
              <p className="text-muted-foreground text-[11px]">{cfg.hint}</p>
              <div className="flex flex-wrap gap-1.5">
                {cfg.presets.map(([label, q]) => (
                  <button
                    key={label}
                    type="button"
                    onClick={() => setQuery(q)}
                    className="hover:bg-muted rounded-full border px-2 py-0.5 text-[11px] transition-colors"
                  >
                    {label}
                  </button>
                ))}
              </div>
            </form>

            {/* 语法提示条 */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[#e60012]/20 bg-[#e60012]/5 px-3 py-2 text-[11px]">
              <span className="text-muted-foreground min-w-0 flex-1">{cfg.guideSummary}</span>
              <div className="flex shrink-0 items-center gap-2">
                <a href={cfg.docsUrl} target="_blank" rel="noopener noreferrer" className="text-primary hover:underline">
                  {ui("recon.officialDocs")}
                </a>
                <Button size="sm" variant="outline" className="h-6 px-2 text-[11px]" onClick={() => setShowGuide((v) => !v)}>
                  <HelpCircleIcon className="size-3" />
                  {ui("recon.showExamples")}
                </Button>
              </div>
            </div>
            {showGuide ? (
              <div className="bg-muted/40 grid grid-cols-1 gap-2 rounded-md border p-3 text-[11px] sm:grid-cols-3">
                {cfg.presets.map(([label, q]) => (
                  <button
                    key={label}
                    type="button"
                    className="hover:bg-background rounded border px-2 py-1 text-left font-mono"
                    onClick={() => setQuery(q)}
                  >
                    <span className="text-muted-foreground block font-sans">{label}</span>
                    {q}
                  </button>
                ))}
              </div>
            ) : null}
          </CardContent>
        </Card>
      </div>

      {/* 03 返回配置 */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">
            <span className="mr-1.5 text-xs font-semibold text-[#e60012]">03</span>
            {ui("recon.sectionReturn")}
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap items-end gap-4">
          <div className="space-y-1">
            <label className="text-xs font-medium">{ui("recon.sizeLabel")}</label>
            <Input value={size} onChange={(e) => setSize(e.target.value)} className="w-32" inputMode="numeric" />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-medium">{ui("recon.pageLabel")}</label>
            <Input value={page} onChange={(e) => setPage(e.target.value)} className="w-24" inputMode="numeric" />
          </div>
          <label className="flex cursor-pointer items-center gap-2 pb-1.5 text-xs">
            <input type="checkbox" checked={full} onChange={(e) => setFull(e.target.checked)} className="size-3.5" />
            {ui("recon.fullLabel")}
          </label>
          <span className="text-muted-foreground pb-1.5 text-[11px]">{ui("recon.sizeHint")}</span>
        </CardContent>
      </Card>

      {/* 04 返回字段 */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm">
            <span className="mr-1.5 text-xs font-semibold text-[#e60012]">04</span>
            {ui("recon.sectionFields")}
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          <Input value={fields} onChange={(e) => setFields(e.target.value)} className="font-mono text-xs" />
          <div className="flex flex-wrap gap-1.5">
            {cfg.fieldPresets.map(([label, f]) => (
              <button
                key={label}
                type="button"
                onClick={() => setFields(f)}
                className="hover:bg-muted rounded-full border px-2 py-0.5 text-[11px] transition-colors"
              >
                {label}
              </button>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* 查询结果 */}
      <Card className="flex min-h-0 flex-1 flex-col overflow-hidden py-0">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-3">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold">{ui("recon.resultsTitle")}</span>
            {result ? (
              <span className="text-muted-foreground text-xs tabular-nums">
                {ui("recon.resultsMeta", {
                  total: result.total,
                  count: result.results.length,
                  page: result.page,
                  size: result.size,
                })}
              </span>
            ) : null}
            {selected.size > 0 ? (
              <Badge variant="secondary" className="text-[10px]">
                {ui("recon.selectedCount", { count: selected.size })}
              </Badge>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <Select value={projectId || "__none__"} onValueChange={(v) => setProjectId(v === "__none__" ? "" : v)}>
              <SelectTrigger size="sm" className="h-7 w-44 text-xs">
                <SelectValue placeholder={ui("recon.importProject")} />
              </SelectTrigger>
              <SelectContent>
                <SelectGroup>
                  <SelectItem value="__none__">{ui("recon.importNoProject")}</SelectItem>
                  {projects.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.name}
                    </SelectItem>
                  ))}
                </SelectGroup>
              </SelectContent>
            </Select>
            <Button size="sm" variant="outline" className="h-7 text-xs" onClick={exportCsv} disabled={!result || result.results.length === 0}>
              <DownloadIcon className="size-3.5" />
              {ui("recon.exportCsv")}
            </Button>
            <Button
              size="sm"
              variant="outline"
              className="h-7 text-xs"
              onClick={() => void importSelected()}
              disabled={importing || selected.size === 0}
            >
              {importing ? <Loader2Icon className="size-3.5 animate-spin" /> : <UploadIcon className="size-3.5" />}
              {ui("recon.importSelected")}
            </Button>
            <Button size="sm" variant="ghost" className="h-7 text-xs" onClick={() => void runSearch()} disabled={loading}>
              <RefreshCwIcon className={cn("size-3.5", loading && "animate-spin")} />
            </Button>
          </div>
        </div>

        {error ? (
          <div className="mx-4 mt-3 flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-xs text-destructive">
            <AlertCircleIcon className="mt-0.5 size-3.5 shrink-0" />
            <span className="break-all">{error}</span>
          </div>
        ) : null}

        <div className="min-h-0 flex-1 overflow-auto">
          {loading ? (
            <div className="text-muted-foreground py-16 text-center text-sm">
              <Loader2Icon className="mx-auto mb-2 size-5 animate-spin" />
              {ui("recon.querying")}
            </div>
          ) : !result ? (
            <div className="text-muted-foreground py-16 text-center text-sm">{ui("recon.empty")}</div>
          ) : result.results.length === 0 ? (
            <div className="text-muted-foreground py-16 text-center text-sm">{ui("recon.noResults")}</div>
          ) : (
            <Table>
              <TableHeader className="sticky top-0 z-10 bg-card">
                <TableRow>
                  <TableHead className="w-8">
                    <input
                      type="checkbox"
                      checked={allSelected}
                      onChange={(e) => {
                        if (e.target.checked) setSelected(new Set(result.results.map((_, i) => i)));
                        else setSelected(new Set());
                      }}
                      className="size-3.5"
                    />
                  </TableHead>
                  {result.fields.map((f) => (
                    <TableHead key={f} className="font-mono text-[11px]">
                      {f}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {result.results.map((row, i) => (
                  <TableRow key={i} className={selected.has(i) ? "bg-muted/40" : undefined}>
                    <TableCell className="w-8">
                      <input
                        type="checkbox"
                        checked={selected.has(i)}
                        onChange={() =>
                          setSelected((prev) => {
                            const next = new Set(prev);
                            if (next.has(i)) next.delete(i);
                            else next.add(i);
                            return next;
                          })
                        }
                        className="size-3.5"
                      />
                    </TableCell>
                    {result.fields.map((f) => (
                      <TableCell key={f} className="max-w-[18rem] truncate font-mono text-[11px]" title={String(row[f] ?? "")}>
                        {formatCell(row[f])}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </div>
      </Card>
    </div>
  );
}

function formatCell(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  try {
    return JSON.stringify(v);
  } catch {
    return String(v);
  }
}
