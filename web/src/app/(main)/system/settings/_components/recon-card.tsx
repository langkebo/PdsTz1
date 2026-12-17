"use client";

import * as React from "react";

import { DatabaseIcon } from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { localizedError } from "@/i18n/errors";
import { useLiveTranslation } from "@/i18n/use-live-translation";
import { api } from "@/lib/api";
import type { ReconProvider } from "@/lib/types";

import { SettingsSectionCard } from "./settings-primitives";

// 系统设置 → 数据源（FOFA/ZoomEye/Quake/Shodan）API Key 配置。
// 对照原项目截图 7eaea296「系统设置 · 资产管理（FOFA/ZoomEye/Quake key）」。
// 只回显 base_url 与 key_set；api_key 明文永不回传，留空表示不修改。
export function ReconSourcesCard() {
  const { t } = useLiveTranslation();
  const [providers, setProviders] = React.useState<ReconProvider[]>([]);
  const [baseUrls, setBaseUrls] = React.useState<Record<string, string>>({});
  const [keys, setKeys] = React.useState<Record<string, string>>({});
  const [saving, setSaving] = React.useState(false);
  const [loading, setLoading] = React.useState(true);

  React.useEffect(() => {
    api
      .reconProviders()
      .then((list) => {
        setProviders(list);
        const b: Record<string, string> = {};
        for (const p of list) b[p.provider] = p.base_url;
        setBaseUrls(b);
      })
      .catch(() => setProviders([]))
      .finally(() => setLoading(false));
  }, []);

  async function save() {
    setSaving(true);
    try {
      const payload = providers.map((p) => ({
        provider: p.provider,
        base_url: baseUrls[p.provider] ?? "",
        // 留空 = 不修改（key 已配置时保持原值）
        ...(keys[p.provider]?.trim() ? { api_key: keys[p.provider].trim() } : {}),
      }));
      const list = await api.saveReconProviders(payload);
      setProviders(list);
      setKeys({});
      toast.success(t("settings.reconSaved"));
    } catch (err) {
      toast.error(t("settings.reconSaveFailed", { message: localizedError(err, t) }));
    } finally {
      setSaving(false);
    }
  }

  return (
    <SettingsSectionCard
      icon={DatabaseIcon}
      title={t("settings.reconTitle")}
      description={t("settings.reconHelp")}
      action={
        <Button size="sm" onClick={() => void save()} disabled={saving || loading}>
          {t("settings.reconSave")}
        </Button>
      }
    >
      {loading ? (
        <div className="text-muted-foreground text-xs">{t("common.loading")}</div>
      ) : (
        <div className="flex flex-col gap-5">
          {providers.map((p) => {
            const label = p.provider === "fofa" ? "FOFA" : p.provider === "zoomeye" ? "ZoomEye" : p.provider === "quake" ? "Quake" : "Shodan";
            const configured = p.key_set || p.env_key;
            return (
              <div key={p.provider} className="space-y-2 border-b pb-4 last:border-b-0 last:pb-0">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium">{label}</span>
                  <Badge variant={configured ? "secondary" : "outline"} className="text-[10px]">
                    {configured ? t("settings.reconKeySet") : t("settings.reconKeyUnset")}
                  </Badge>
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-medium" htmlFor={`recon-base-${p.provider}`}>
                    {t("settings.reconBaseUrl")}
                  </label>
                  <Input
                    id={`recon-base-${p.provider}`}
                    value={baseUrls[p.provider] ?? ""}
                    onChange={(e) => setBaseUrls((prev) => ({ ...prev, [p.provider]: e.target.value }))}
                    placeholder={p.default_base}
                    disabled={saving}
                  />
                  <p className="text-muted-foreground text-[11px]">{t("settings.reconBaseHint")}</p>
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-medium" htmlFor={`recon-key-${p.provider}`}>
                    {t("settings.reconApiKey")}
                  </label>
                  <Input
                    id={`recon-key-${p.provider}`}
                    type="password"
                    autoComplete="off"
                    value={keys[p.provider] ?? ""}
                    onChange={(e) => setKeys((prev) => ({ ...prev, [p.provider]: e.target.value }))}
                    placeholder={t("settings.reconApiKeyPlaceholder")}
                    disabled={saving}
                  />
                  <p className="text-muted-foreground text-[11px]">
                    {t("settings.reconBaseHint")} {p.env_key ? `(${p.env_name})` : ""}
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </SettingsSectionCard>
  );
}
