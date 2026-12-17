"use client";

import * as React from "react";

import { KeyRoundIcon } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { localizedError } from "@/i18n/errors";
import { useLiveTranslation } from "@/i18n/use-live-translation";
import { api } from "@/lib/api";

import { SettingsSectionCard } from "./settings-primitives";

// 系统设置 → 安全分组里的「登录密码」卡片。
// 与侧边栏账户菜单的「修改密码」弹窗共用同一个后端接口（POST /api/auth/change-password）。
// 放在设置页是为了对齐原项目「系统设置 → 安全设置」的入口位置。
export function ChangePasswordCard() {
  const { t } = useLiveTranslation();
  const [oldPassword, setOldPassword] = React.useState("");
  const [newPassword, setNewPassword] = React.useState("");
  const [confirmPassword, setConfirmPassword] = React.useState("");
  const [saving, setSaving] = React.useState(false);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!oldPassword || !newPassword) {
      toast.error(t("account.passwordRequired"));
      return;
    }
    if (newPassword !== confirmPassword) {
      toast.error(t("account.passwordMismatch"));
      return;
    }
    setSaving(true);
    api
      .changePassword(oldPassword, newPassword)
      .then(() => {
        toast.success(t("account.passwordChanged"));
        setOldPassword("");
        setNewPassword("");
        setConfirmPassword("");
      })
      .catch((err) => toast.error(t("account.changeFailed", { message: localizedError(err, t) })))
      .finally(() => setSaving(false));
  }

  return (
    <SettingsSectionCard
      icon={KeyRoundIcon}
      title={t("settings.accountSecurityTitle")}
      description={t("settings.accountSecurityHelp")}
    >
      <form onSubmit={submit}>
        <FieldGroup>
          <Field>
            <FieldLabel htmlFor="settings-old-password">{t("account.currentPassword")}</FieldLabel>
            <Input
              id="settings-old-password"
              type="password"
              autoComplete="current-password"
              value={oldPassword}
              onChange={(e) => setOldPassword(e.target.value)}
              placeholder={t("auth.enterPassword")}
              disabled={saving}
            />
          </Field>
          <Field>
            <FieldLabel htmlFor="settings-new-password">{t("account.newPassword")}</FieldLabel>
            <Input
              id="settings-new-password"
              type="password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              disabled={saving}
            />
          </Field>
          <Field>
            <FieldLabel htmlFor="settings-confirm-password">{t("account.confirmNewPassword")}</FieldLabel>
            <Input
              id="settings-confirm-password"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              disabled={saving}
            />
          </Field>
          <FieldDescription>{t("settings.accountSecurityNote")}</FieldDescription>
        </FieldGroup>
        <div className="mt-4 flex gap-2">
          <Button type="submit" disabled={saving || !oldPassword || !newPassword || !confirmPassword}>
            {saving ? t("settings.saving") : t("account.changePassword")}
          </Button>
        </div>
      </form>
    </SettingsSectionCard>
  );
}
