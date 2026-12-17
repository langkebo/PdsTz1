"use client";

// 纪律机制页（指纹闸 + 非阻塞硬闸）——对照 DSH 插件 dsh-drt-fpguard4 / dsh-drt-nonblocking：
//   两道闸的开关与阈值（settings 表经 /api/discipline/config 读写）+ 最近判定日志（/api/discipline/logs）。
// 数据源：GET/PUT /api/discipline/config、GET /api/discipline/logs?kind=fpguard|nonblocking。

import * as React from "react";

import { FingerprintIcon, Loader2Icon, RefreshCwIcon, ShieldAlertIcon } from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useLiveTranslation } from "@/i18n/use-live-translation";
import { api } from "@/lib/api";
import type { DisciplineConfig, DisciplineLogLine } from "@/lib/types";
import { cn } from "@/lib/utils";

const NB_FIELDS: { key: keyof DisciplineConfig; labelKey: string; hintKey: string }[] = [
  { key: "max_job_wait_ms", labelKey: "discipline.maxJobWait", hintKey: "discipline.maxJobWaitHint" },
  { key: "foreground_wall_ms", labelKey: "discipline.foregroundWall", hintKey: "discipline.foregroundWallHint" },
  { key: "max_inline_chars", labelKey: "discipline.maxInline", hintKey: "discipline.maxInlineHint" },
  { key: "min_sleep_seconds", labelKey: "discipline.minSleep", hintKey: "discipline.minSleepHint" },
  { key: "repeat_window_ms", labelKey: "discipline.repeatWindow", hintKey: "discipline.repeatWindowHint" },
];

export default function DisciplinePage() {
  const { t } = useLiveTranslation();
  const [cfg, setCfg] = React.useState<DisciplineConfig | null>(null);
  const [draft, setDraft] = React.useState<DisciplineConfig | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [kind, setKind] = React.useState<"fpguard" | "nonblocking">("fpguard");
  const [lines, setLines] = React.useState<DisciplineLogLine[]>([]);
  const [loadingLogs, setLoadingLogs] = React.useState(false);

  const loadConfig = React.useCallback(() => {
    api
      .disciplineConfig()
      .then((c) => {
        setCfg(c);
        setDraft(c);
      })
      .catch((e) => toast.error(t("discipline.loadFailed", { message: (e as Error).message })));
  }, [t]);

  const loadLogs = React.useCallback(
    (k: "fpguard" | "nonblocking") => {
      setLoadingLogs(true);
      api
        .disciplineLogs(k, 100)
        .then(setLines)
        .catch(() => setLines([]))
        .finally(() => setLoadingLogs(false));
    },
    [],
  );

  React.useEffect(() => {
    loadConfig();
  }, [loadConfig]);

  React.useEffect(() => {
    loadLogs(kind);
  }, [kind, loadLogs]);

  async function save() {
    if (!draft) return;
    setSaving(true);
    try {
      const next = await api.saveDisciplineConfig(draft);
      setCfg(next);
      setDraft(next);
      toast.success(t("discipline.saved"));
    } catch (e) {
      toast.error(t("discipline.saveFailed", { message: (e as Error).message }));
    } finally {
      setSaving(false);
    }
  }

  const dirty = cfg && draft && JSON.stringify(cfg) !== JSON.stringify(draft);

  return (
    <div className="flex flex-1 flex-col gap-4 md:gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{t("discipline.title")}</h1>
          <p className="text-muted-foreground text-sm">{t("discipline.subtitle")}</p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              loadConfig();
              loadLogs(kind);
            }}
          >
            <RefreshCwIcon className="size-4" /> {t("discipline.refresh")}
          </Button>
          <Button size="sm" onClick={() => void save()} disabled={saving || !dirty}>
            {saving ? <Loader2Icon className="size-4 animate-spin" /> : null}
            {t("discipline.save")}
          </Button>
        </div>
      </div>

      {draft ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <FingerprintIcon className="size-4" />
                {t("discipline.fpTitle")}
                <Badge variant={draft.fpguard_enabled ? "default" : "outline"} className="text-[10px]">
                  {draft.fpguard_enabled ? t("discipline.on") : t("discipline.off")}
                </Badge>
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-3 text-sm">
              <p className="text-muted-foreground text-xs">{t("discipline.fpHint")}</p>
              <div className="flex items-center justify-between">
                <Label>{t("discipline.enabled")}</Label>
                <Switch
                  checked={draft.fpguard_enabled}
                  onCheckedChange={(v) => setDraft({ ...draft, fpguard_enabled: v })}
                />
              </div>
              <div className="flex items-center justify-between gap-4">
                <Label>{t("discipline.fpMode")}</Label>
                <div className="flex gap-2">
                  {(["deny", "warn"] as const).map((m) => (
                    <Button
                      key={m}
                      size="sm"
                      variant={draft.fpguard_mode === m ? "default" : "outline"}
                      onClick={() => setDraft({ ...draft, fpguard_mode: m })}
                    >
                      {m === "deny" ? t("discipline.modeDeny") : t("discipline.modeWarn")}
                    </Button>
                  ))}
                </div>
              </div>
              <p className="text-muted-foreground text-xs">{t("discipline.fpWordsHint")}</p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <ShieldAlertIcon className="size-4" />
                {t("discipline.nbTitle")}
                <Badge variant={draft.nonblocking_enabled ? "default" : "outline"} className="text-[10px]">
                  {draft.nonblocking_enabled ? t("discipline.on") : t("discipline.off")}
                </Badge>
              </CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-3 text-sm">
              <p className="text-muted-foreground text-xs">{t("discipline.nbHint")}</p>
              <div className="flex items-center justify-between">
                <Label>{t("discipline.enabled")}</Label>
                <Switch
                  checked={draft.nonblocking_enabled}
                  onCheckedChange={(v) => setDraft({ ...draft, nonblocking_enabled: v })}
                />
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {NB_FIELDS.map((f) => (
                  <div key={String(f.key)} className="flex flex-col gap-1">
                    <Label className="text-xs">{t(f.labelKey)}</Label>
                    <Input
                      type="number"
                      value={Number(draft[f.key] ?? 0)}
                      onChange={(e) =>
                        setDraft({ ...draft, [f.key]: Math.max(0, Number(e.target.value) || 0) } as DisciplineConfig)
                      }
                    />
                    <span className="text-muted-foreground text-[11px]">{t(f.hintKey)}</span>
                  </div>
                ))}
                <div className="flex flex-col gap-1 sm:col-span-2">
                  <Label className="text-xs">{t("discipline.warnRules")}</Label>
                  <Input
                    value={draft.nonblocking_warn_rules}
                    onChange={(e) => setDraft({ ...draft, nonblocking_warn_rules: e.target.value })}
                    placeholder="R8"
                  />
                  <span className="text-muted-foreground text-[11px]">{t("discipline.warnRulesHint")}</span>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            {t("discipline.logsTitle")}
            <Button
              variant="ghost"
              size="sm"
              onClick={() => loadLogs(kind)}
              disabled={loadingLogs}
              className="ml-auto"
            >
              <RefreshCwIcon className={cn("size-3.5", loadingLogs && "animate-spin")} />
            </Button>
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <Tabs value={kind} onValueChange={(v) => setKind(v as "fpguard" | "nonblocking")}>
            <TabsList>
              <TabsTrigger value="fpguard">{t("discipline.tabFp")}</TabsTrigger>
              <TabsTrigger value="nonblocking">{t("discipline.tabNb")}</TabsTrigger>
            </TabsList>
          </Tabs>
          <div className="max-h-[420px] overflow-auto rounded-md border">
            {lines.length === 0 ? (
              <div className="text-muted-foreground p-6 text-center text-sm">
                {loadingLogs ? t("discipline.loading") : t("discipline.noLogs")}
              </div>
            ) : (
              <table className="w-full text-xs">
                <thead className="bg-muted/50 sticky top-0">
                  <tr>
                    <th className="px-3 py-2 text-left font-medium">{t("discipline.colTime")}</th>
                    <th className="px-3 py-2 text-left font-medium">{t("discipline.colTool")}</th>
                    <th className="px-3 py-2 text-left font-medium">{t("discipline.colRule")}</th>
                    <th className="px-3 py-2 text-left font-medium">{t("discipline.colAction")}</th>
                    <th className="px-3 py-2 text-left font-medium">{t("discipline.colNote")}</th>
                  </tr>
                </thead>
                <tbody>
                  {lines.map((l, i) => (
                    <tr key={i} className="border-t">
                      <td className="whitespace-nowrap px-3 py-1.5 tabular-nums">{l.ts?.slice(11, 19)}</td>
                      <td className="px-3 py-1.5 font-mono">{l.tool}</td>
                      <td className="px-3 py-1.5 font-mono">{l.rule}</td>
                      <td className="px-3 py-1.5">
                        <Badge variant={l.action === "deny" ? "destructive" : "outline"} className="text-[10px]">
                          {l.action}
                        </Badge>
                      </td>
                      <td className="text-muted-foreground max-w-[420px] truncate px-3 py-1.5" title={l.note}>
                        {l.note}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
