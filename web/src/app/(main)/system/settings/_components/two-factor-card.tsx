"use client";

import { ShieldCheckIcon } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useLiveTranslation } from "@/i18n/use-live-translation";

import { SettingsSectionCard } from "./settings-primitives";

// 系统设置 → 安全分组里的「二步验证（2FA）」占位卡片。
// 对照原项目「系统设置 → 安全设置」截图（23950e07）里的 2FA 项：
// 目前只保留入口与说明，开关禁用并标「规划中」，等后端 TOTP 能力落地后再接。
export function TwoFactorCard() {
  const { t } = useLiveTranslation();
  return (
    <SettingsSectionCard
      icon={ShieldCheckIcon}
      title={t("settings.twoFactorTitle")}
      description={t("settings.twoFactorHelp")}
      badge={<Badge variant="secondary">{t("settings.twoFactorPlanned")}</Badge>}
    >
      <div className="flex items-center justify-between gap-4">
        <p className="text-sm text-muted-foreground">{t("settings.twoFactorUnavailable")}</p>
        <Button size="sm" variant="outline" disabled>
          {t("settings.twoFactorPlanned")}
        </Button>
      </div>
    </SettingsSectionCard>
  );
}
