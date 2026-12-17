"use client";

// 资产覆盖台账（coverage ledger）——对照 DSH 插件 dsh-drt-coverage：
//   项目下拉 + 导入资产（文本域，一行一个）+ 覆盖度统计（总数/已测/未测/阻塞/跳过 +
//   按类型/分组分解 + 证据可校验率）+ 未测清单（可标记 tested/blocked/skipped）+ 生成 Markdown 报告。
// 数据源：/api/coverage/{overview,status,import,mark,report}。

import * as React from "react";

import { CheckCircle2Icon, ClipboardListIcon, RefreshCwIcon, Trash2Icon } from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useLiveTranslation } from "@/i18n/use-live-translation";
import { api } from "@/lib/api";
import type { CoverageLedgerSummary, CoverageLedgerProject } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function CoveragePage() {
  const { t } = useLiveTranslation();
  const [projects, setProjects] = React.useState<CoverageLedgerProject[]>([]);
  const [project, setProject] = React.useState("");
  const [summary, setSummary] = React.useState<CoverageLedgerSummary | null>(null);
  const [untested, setUntested] = React.useState<{ type: string; value: string; group: string; status: string }[]>([]);
  const [loading, setLoading] = React.useState(false);
  const [importText, setImportText] = React.useState("");
  const [newProject, setNewProject] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [report, setReport] = React.useState("");

  const loadOverview = React.useCallback(() => {
    api
      .coverageOverview()
      .then((ps) => {
        setProjects(ps);
        if (!project && ps.length > 0) setProject(ps[0].project);
      })
      .catch(() => setProjects([]));
  }, [project]);

  const loadProject = React.useCallback(
    (p: string) => {
      if (!p) {
        setSummary(null);
        setUntested([]);
        return;
      }
      setLoading(true);
      Promise.all([api.coverageStatus(p), api.coverageNext(p, 50)])
        .then(([st, nx]) => {
          setSummary(st.summary);
          setUntested(nx);
        })
        .catch((e) => toast.error(t("coverage.loadFailed", { message: (e as Error).message })))
        .finally(() => setLoading(false));
    },
    [t],
  );

  React.useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  React.useEffect(() => {
    loadProject(project);
  }, [project, loadProject]);

  async function doImport() {
    const p = project || newProject.trim();
    if (!p) {
      toast.error(t("coverage.projectRequired"));
      return;
    }
    const assets = importText
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (assets.length === 0) return;
    setBusy(true);
    try {
      const r = await api.coverageImport(p, assets, "");
      toast.success(t("coverage.imported", { added: r.added, dup: r.dup }));
      setImportText("");
      if (!project) setProject(p);
      loadOverview();
      loadProject(p);
    } catch (e) {
      toast.error(t("coverage.opFailed", { message: (e as Error).message }));
    } finally {
      setBusy(false);
    }
  }

  async function doMark(target: string, status: "tested" | "blocked" | "skipped") {
    if (!project) return;
    let note = "";
    if (status !== "tested") {
      note = window.prompt(t("coverage.notePrompt")) || "";
      if (!note.trim()) return;
    }
    setBusy(true);
    try {
      const r = await api.coverageMark(project, [target], status, "", "", note);
      if (r.miss && r.miss.length > 0) toast.warning(t("coverage.markMiss", { values: r.miss.join(", ") }));
      else toast.success(t("coverage.marked"));
      loadProject(project);
      loadOverview();
    } catch (e) {
      toast.error(t("coverage.opFailed", { message: (e as Error).message }));
    } finally {
      setBusy(false);
    }
  }

  async function doReport() {
    if (!project) return;
    setBusy(true);
    try {
      const md = await api.coverageReport(project);
      setReport(md);
    } catch (e) {
      toast.error(t("coverage.opFailed", { message: (e as Error).message }));
    } finally {
      setBusy(false);
    }
  }

  async function doDelete() {
    if (!project) return;
    if (!window.confirm(t("coverage.deleteConfirm", { name: project }))) return;
    setBusy(true);
    try {
      await api.coverageDelete(project);
      toast.success(t("coverage.deleted"));
      setProject("");
      setSummary(null);
      setUntested([]);
      loadOverview();
    } catch (e) {
      toast.error(t("coverage.opFailed", { message: (e as Error).message }));
    } finally {
      setBusy(false);
    }
  }

  const rate = summary?.tested_rate ?? 0;

  return (
    <div className="flex flex-1 flex-col gap-4 md:gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-semibold tracking-tight">
            <ClipboardListIcon className="size-5" />
            {t("coverage.title")}
          </h1>
          <p className="text-muted-foreground text-sm">{t("coverage.subtitle")}</p>
        </div>
        <div className="flex items-center gap-2">
          <Select value={project} onValueChange={setProject}>
            <SelectTrigger size="sm" className="w-52 shrink-0">
              <SelectValue placeholder={t("coverage.pickProject")} />
            </SelectTrigger>
            <SelectContent>
              {projects.map((p) => (
                <SelectItem key={p.project} value={p.project}>
                  {p.project} ({p.tested}/{p.total})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              loadOverview();
              loadProject(project);
            }}
            disabled={loading}
          >
            <RefreshCwIcon className={cn("size-4", loading && "animate-spin")} />
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <CardHeader>
            <CardTitle className="text-base">{t("coverage.importTitle")}</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            {!project ? (
              <div className="flex flex-col gap-1">
                <Label className="text-xs">{t("coverage.newProject")}</Label>
                <Input
                  value={newProject}
                  onChange={(e) => setNewProject(e.target.value)}
                  placeholder={t("coverage.newProjectPlaceholder")}
                />
              </div>
            ) : null}
            <Textarea
              rows={6}
              value={importText}
              onChange={(e) => setImportText(e.target.value)}
              placeholder={t("coverage.importPlaceholder")}
              className="font-mono text-xs"
            />
            <div className="flex items-center gap-2">
              <Button size="sm" onClick={() => void doImport()} disabled={busy || !importText.trim()}>
                {t("coverage.importButton")}
              </Button>
              {project ? (
                <Button size="sm" variant="destructive" onClick={() => void doDelete()} disabled={busy}>
                  <Trash2Icon className="size-3.5" /> {t("coverage.deleteProject")}
                </Button>
              ) : null}
            </div>
            <p className="text-muted-foreground text-[11px]">{t("coverage.importHint")}</p>
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-base">{t("coverage.summaryTitle")}</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            {summary && summary.total > 0 ? (
              <>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                  {[
                    [t("coverage.total"), summary.total],
                    [t("coverage.tested"), summary.tested],
                    [t("coverage.untested"), summary.untested],
                    [t("coverage.blocked"), summary.blocked],
                    [t("coverage.skipped"), summary.skipped],
                  ].map(([label, value]) => (
                    <div key={String(label)} className="rounded-md border px-3 py-2">
                      <div className="text-muted-foreground text-xs">{label}</div>
                      <div className="text-xl font-semibold tabular-nums">{value}</div>
                    </div>
                  ))}
                </div>
                <div className="flex flex-wrap items-center gap-3 text-sm">
                  <Badge variant="outline" className="tabular-nums">
                    {t("coverage.rate")}: {rate.toFixed(1)}%
                  </Badge>
                  <span className="text-muted-foreground text-xs">
                    {t("coverage.verifiable")}: {summary.verifiable_rate.toFixed(1)}%（{summary.with_hash}/{summary.tests}）
                  </span>
                  <Button size="sm" variant="outline" className="ml-auto" onClick={() => void doReport()} disabled={busy}>
                    {t("coverage.reportButton")}
                  </Button>
                </div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <div className="mb-1 text-xs font-medium">{t("coverage.byType")}</div>
                    <div className="flex flex-wrap gap-1.5">
                      {Object.entries(summary.by_type).map(([k, v]) => (
                        <Badge key={k} variant="secondary" className="text-[11px] tabular-nums">
                          {k} {v.tested}/{v.total}
                        </Badge>
                      ))}
                    </div>
                  </div>
                  <div>
                    <div className="mb-1 text-xs font-medium">{t("coverage.byGroup")}</div>
                    <div className="flex flex-wrap gap-1.5">
                      {Object.entries(summary.by_group).map(([k, v]) => (
                        <Badge key={k} variant="secondary" className="text-[11px] tabular-nums">
                          {k} {v.tested}/{v.total}
                        </Badge>
                      ))}
                    </div>
                  </div>
                </div>
              </>
            ) : (
              <div className="text-muted-foreground py-6 text-center text-sm">{t("coverage.empty")}</div>
            )}
          </CardContent>
        </Card>
      </div>

      {project && untested.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              {t("coverage.nextTitle")} ({untested.length})
            </CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            {untested.map((a) => (
              <div key={a.type + a.value} className="flex flex-wrap items-center gap-2 rounded-md border px-3 py-1.5 text-sm">
                <Badge variant="outline" className="text-[10px]">
                  {a.type}
                </Badge>
                <span className="font-mono text-xs">{a.value}</span>
                {a.status === "blocked" ? (
                  <Badge variant="destructive" className="text-[10px]">
                    blocked
                  </Badge>
                ) : null}
                <div className="ml-auto flex gap-1.5">
                  <Button size="sm" variant="outline" onClick={() => void doMark(a.value, "tested")} disabled={busy}>
                    <CheckCircle2Icon className="size-3.5" /> {t("coverage.markTested")}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => void doMark(a.value, "blocked")} disabled={busy}>
                    {t("coverage.markBlocked")}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => void doMark(a.value, "skipped")} disabled={busy}>
                    {t("coverage.markSkipped")}
                  </Button>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      ) : null}

      {report ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t("coverage.reportTitle")}</CardTitle>
          </CardHeader>
          <CardContent>
            <pre className="max-h-[420px] overflow-auto rounded-md border bg-muted/40 p-3 text-xs whitespace-pre-wrap">
              {report}
            </pre>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
