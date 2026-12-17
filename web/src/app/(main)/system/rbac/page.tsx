"use client";

// 平台权限（RBAC）——对照原项目截图 e81fcabf：
//   顶部统计条（账号数/角色数/授权数）+ 左侧用户列表（搜索/新建）+ 右侧角色权限卡片
//   （管理员/操作员/审计员 + 权限点 + 资源范围）。
// 数据源：/api/rbac/{summary,users,roles}；内置 admin（PdsTz）不可删/停用。

import * as React from "react";

import { toast } from "sonner";

import {
  CheckIcon,
  KeyRoundIcon,
  PencilIcon,
  PlusIcon,
  RefreshCwIcon,
  ShieldCheckIcon,
  Trash2Icon,
  UserIcon,
  UsersIcon,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useUITranslation } from "@/i18n/use-ui-translation";
import { api } from "@/lib/api";
import type { RBACRole, RBACUser } from "@/lib/types";
import { cn } from "@/lib/utils";

const PERMISSION_PRESETS: { key: string; labelKey: string }[] = [
  { key: "task:read", labelKey: "rbac.perm.taskRead" },
  { key: "task:write", labelKey: "rbac.perm.taskWrite" },
  { key: "asset:read", labelKey: "rbac.perm.assetRead" },
  { key: "asset:write", labelKey: "rbac.perm.assetWrite" },
  { key: "finding:read", labelKey: "rbac.perm.findingRead" },
  { key: "finding:write", labelKey: "rbac.perm.findingWrite" },
  { key: "recon:read", labelKey: "rbac.perm.reconRead" },
  { key: "recon:write", labelKey: "rbac.perm.reconWrite" },
  { key: "project:read", labelKey: "rbac.perm.projectRead" },
  { key: "project:write", labelKey: "rbac.perm.projectWrite" },
  { key: "chat:use", labelKey: "rbac.perm.chatUse" },
  { key: "audit:read", labelKey: "rbac.perm.auditRead" },
  { key: "logs:read", labelKey: "rbac.perm.logsRead" },
  { key: "config:write", labelKey: "rbac.perm.configWrite" },
  { key: "*", labelKey: "rbac.perm.all" },
];

const PERM_LABEL_KEYS: Record<string, string> = Object.fromEntries(
  PERMISSION_PRESETS.map((p) => [p.key, p.labelKey]),
);

export default function RbacPage() {
  const { ui } = useUITranslation();
  const [users, setUsers] = React.useState<RBACUser[]>([]);
  const [roles, setRoles] = React.useState<RBACRole[]>([]);
  const [summary, setSummary] = React.useState<{ users: number; roles: number; grants: number } | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState("");
  const [search, setSearch] = React.useState("");
  const [activeRoleId, setActiveRoleId] = React.useState<number | null>(null);

  const [userDialog, setUserDialog] = React.useState(false);
  const [editingUser, setEditingUser] = React.useState<RBACUser | null>(null);
  const [username, setUsername] = React.useState("");
  const [displayName, setDisplayName] = React.useState("");
  const [roleKey, setRoleKey] = React.useState("operator");
  const [savingUser, setSavingUser] = React.useState(false);

  const [roleDialog, setRoleDialog] = React.useState(false);
  const [editingRole, setEditingRole] = React.useState<RBACRole | null>(null);
  const [roleKeyInput, setRoleKeyInput] = React.useState("");
  const [roleName, setRoleName] = React.useState("");
  const [roleDesc, setRoleDesc] = React.useState("");
  const [roleScope, setRoleScope] = React.useState<"all" | "scoped">("scoped");
  const [rolePerms, setRolePerms] = React.useState<Set<string>>(new Set());
  const [savingRole, setSavingRole] = React.useState(false);

  const load = React.useCallback(async () => {
    setLoading(true);
    try {
      const [u, r, s] = await Promise.all([api.rbacUsers(), api.rbacRoles(), api.rbacSummary()]);
      setUsers(u);
      setRoles(r);
      setSummary(s);
      setActiveRoleId((cur) => cur ?? (r.find((x) => x.key === "admin")?.id ?? r[0]?.id ?? null));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void load();
  }, [load]);

  const visibleUsers = React.useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return users;
    return users.filter(
      (u) => u.username.toLowerCase().includes(q) || (u.display_name ?? "").toLowerCase().includes(q),
    );
  }, [users, search]);

  const activeRole = roles.find((r) => r.id === activeRoleId) ?? null;
  const roleUsers = activeRole ? users.filter((u) => u.role_id === activeRole.id) : [];

  function openCreateUser() {
    setEditingUser(null);
    setUsername("");
    setDisplayName("");
    setRoleKey(roles.find((r) => r.key === "operator")?.key ?? roles[0]?.key ?? "operator");
    setUserDialog(true);
  }

  function openEditUser(u: RBACUser) {
    setEditingUser(u);
    setUsername(u.username);
    setDisplayName(u.display_name);
    setRoleKey(u.role_key || "operator");
    setUserDialog(true);
  }

  async function submitUser(e: React.FormEvent) {
    e.preventDefault();
    if (!username.trim()) {
      toast.error(ui("rbac.usernameRequired"));
      return;
    }
    setSavingUser(true);
    try {
      if (editingUser) {
        await api.rbacUpdateUser(editingUser.id, { display_name: displayName, role_key: roleKey });
        toast.success(ui("rbac.userUpdated"));
      } else {
        await api.rbacCreateUser({ username: username.trim(), display_name: displayName, role_key: roleKey });
        toast.success(ui("rbac.userCreated"));
      }
      setUserDialog(false);
      await load();
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setSavingUser(false);
    }
  }

  async function toggleUserEnabled(u: RBACUser) {
    try {
      await api.rbacUpdateUser(u.id, { enabled: !u.enabled });
      await load();
    } catch (err) {
      toast.error((err as Error).message);
    }
  }

  async function removeUser(u: RBACUser) {
    try {
      await api.rbacDeleteUser(u.id);
      toast.success(ui("rbac.userDeleted"));
      await load();
    } catch (err) {
      toast.error((err as Error).message);
    }
  }

  function openCreateRole() {
    setEditingRole(null);
    setRoleKeyInput("");
    setRoleName("");
    setRoleDesc("");
    setRoleScope("scoped");
    setRolePerms(new Set(["task:read", "asset:read", "finding:read"]));
    setRoleDialog(true);
  }

  function openEditRole(r: RBACRole) {
    setEditingRole(r);
    setRoleKeyInput(r.key);
    setRoleName(r.name);
    setRoleDesc(r.description);
    setRoleScope(r.resource_scope === "scoped" ? "scoped" : "all");
    setRolePerms(new Set(r.permissions));
    setRoleDialog(true);
  }

  async function submitRole(e: React.FormEvent) {
    e.preventDefault();
    if (!editingRole && (!roleKeyInput.trim() || !roleName.trim())) {
      toast.error(ui("rbac.roleRequired"));
      return;
    }
    setSavingRole(true);
    try {
      if (editingRole) {
        await api.rbacUpdateRole(editingRole.id, {
          description: roleDesc,
          resource_scope: roleScope,
          permissions: Array.from(rolePerms),
          ...(editingRole.builtin ? {} : { name: roleName }),
        });
        toast.success(ui("rbac.roleUpdated"));
      } else {
        await api.rbacCreateRole({
          key: roleKeyInput.trim(),
          name: roleName.trim(),
          description: roleDesc,
          resource_scope: roleScope,
          permissions: Array.from(rolePerms),
        });
        toast.success(ui("rbac.roleCreated"));
      }
      setRoleDialog(false);
      await load();
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setSavingRole(false);
    }
  }

  async function removeRole(r: RBACRole) {
    try {
      await api.rbacDeleteRole(r.id);
      toast.success(ui("rbac.roleDeleted"));
      if (activeRoleId === r.id) setActiveRoleId(null);
      await load();
    } catch (err) {
      toast.error((err as Error).message);
    }
  }

  const permLabel = (key: string) => {
    const labelKey = PERM_LABEL_KEYS[key];
    return labelKey ? ui(labelKey) : key;
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <ShieldCheckIcon className="size-5" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{ui("rbac.title")}</h1>
            <p className="text-muted-foreground text-sm">{ui("rbac.subtitle")}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
            <RefreshCwIcon className={cn("size-4", loading && "animate-spin")} />
            {ui("rbac.refresh")}
          </Button>
          <Button size="sm" variant="outline" onClick={openCreateRole}>
            <KeyRoundIcon />
            {ui("rbac.newRole")}
          </Button>
          <Button size="sm" className="bg-[#e60012] text-white hover:bg-[#c9000f]" onClick={openCreateUser}>
            <PlusIcon />
            {ui("rbac.newUser")}
          </Button>
        </div>
      </div>

      {error ? (
        <div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
          {ui("rbac.loadFailed", { message: error })}
        </div>
      ) : null}

      {/* 统计条 */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="bg-card flex items-center gap-2 rounded-lg border px-3 py-2 text-sm">
          <span className="text-[#e60012] font-bold tabular-nums">{summary?.users ?? 0}</span>
          <span className="text-muted-foreground text-xs">{ui("rbac.statAccounts")}</span>
        </div>
        <div className="bg-card flex items-center gap-2 rounded-lg border px-3 py-2 text-sm">
          <span className="text-[#e60012] font-bold tabular-nums">{summary?.roles ?? 0}</span>
          <span className="text-muted-foreground text-xs">{ui("rbac.statRoles")}</span>
        </div>
        <div className="bg-card flex items-center gap-2 rounded-lg border px-3 py-2 text-sm">
          <span className="text-[#e60012] font-bold tabular-nums">{summary?.grants ?? 0}</span>
          <span className="text-muted-foreground text-xs">{ui("rbac.statGrants")}</span>
        </div>
      </div>

      {/* 用户 + 角色 */}
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 lg:grid-cols-[20rem_minmax(0,1fr)]">
        {/* 用户列表 */}
        <Card className="flex min-h-0 flex-col overflow-hidden">
          <CardHeader className="pb-2">
            <div className="flex items-center justify-between">
              <CardTitle className="text-sm">{ui("rbac.usersTitle")}</CardTitle>
              <Badge variant="outline" className="text-[10px] tabular-nums">
                {users.length}
              </Badge>
            </div>
            <p className="text-muted-foreground text-[11px]">{ui("rbac.usersHint")}</p>
          </CardHeader>
          <CardContent className="flex min-h-0 flex-1 flex-col gap-2 overflow-hidden">
            <Input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={ui("rbac.searchPlaceholder")}
              className="h-8 text-xs"
            />
            <div className="min-h-0 flex-1 space-y-1.5 overflow-auto">
              {visibleUsers.length === 0 ? (
                <div className="text-muted-foreground py-8 text-center text-xs">{ui("rbac.noUsers")}</div>
              ) : (
                visibleUsers.map((u) => (
                  <div
                    key={u.id}
                    className="hover:bg-muted/40 flex items-center gap-2 rounded-lg border px-2.5 py-2"
                  >
                    <span className="bg-primary/10 text-primary flex size-7 shrink-0 items-center justify-center rounded-full">
                      <UserIcon className="size-3.5" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="truncate text-xs font-medium">{u.display_name || u.username}</span>
                        {u.builtin ? (
                          <Badge variant="secondary" className="px-1 py-0 text-[9px]">
                            {ui("rbac.builtin")}
                          </Badge>
                        ) : null}
                      </div>
                      <div className="text-muted-foreground truncate text-[10px]">
                        @{u.username} · {u.role_name || ui("rbac.noRole")}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-0.5">
                      <button
                        type="button"
                        onClick={() => void toggleUserEnabled(u)}
                        className={cn(
                          "rounded px-1.5 py-0.5 text-[10px]",
                          u.enabled
                            ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                            : "bg-muted text-muted-foreground",
                        )}
                        title={u.enabled ? ui("rbac.disable") : ui("rbac.enable")}
                      >
                        {u.enabled ? ui("rbac.enabled") : ui("rbac.disabled")}
                      </button>
                      <Button
                        size="icon"
                        variant="ghost"
                        className="size-6"
                        aria-label={ui("rbac.editUser")}
                        onClick={() => openEditUser(u)}
                      >
                        <PencilIcon className="size-3" />
                      </Button>
                      {!u.builtin ? (
                        <Button
                          size="icon"
                          variant="ghost"
                          className="size-6"
                          aria-label={ui("rbac.deleteUser")}
                          onClick={() => void removeUser(u)}
                        >
                          <Trash2Icon className="text-destructive size-3" />
                        </Button>
                      ) : null}
                    </div>
                  </div>
                ))
              )}
            </div>
          </CardContent>
        </Card>

        {/* 角色权限 */}
        <div className="flex min-h-0 flex-col gap-3 overflow-auto">
          {roles.map((r) => {
            const active = r.id === activeRoleId;
            return (
              <Card
                key={r.id}
                className={cn("cursor-pointer gap-2 px-4 py-3 transition-colors", active && "border-primary/50 bg-primary/[0.02]")}
                onClick={() => setActiveRoleId(r.id)}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={cn(
                        "flex size-4 items-center justify-center rounded-full border",
                        active ? "border-primary bg-primary text-primary-foreground" : "border-muted-foreground/40",
                      )}
                    >
                      {active ? <CheckIcon className="size-2.5" /> : null}
                    </span>
                    <span className="text-sm font-semibold">{r.name}</span>
                    {r.builtin ? (
                      <Badge variant="secondary" className="text-[9px]">
                        {ui("rbac.builtin")}
                      </Badge>
                    ) : null}
                    <Badge variant={r.resource_scope === "all" ? "secondary" : "outline"} className="text-[10px]">
                      {r.resource_scope === "all" ? ui("rbac.scopeAll") : ui("rbac.scopeScoped")}
                    </Badge>
                  </div>
                  <div className="flex items-center gap-1">
                    <Button
                      size="icon"
                      variant="ghost"
                      className="size-6"
                      aria-label={ui("rbac.editRole")}
                      onClick={(e) => {
                        e.stopPropagation();
                        openEditRole(r);
                      }}
                    >
                      <PencilIcon className="size-3" />
                    </Button>
                    {!r.builtin ? (
                      <Button
                        size="icon"
                        variant="ghost"
                        className="size-6"
                        aria-label={ui("rbac.deleteRole")}
                        onClick={(e) => {
                          e.stopPropagation();
                          void removeRole(r);
                        }}
                      >
                        <Trash2Icon className="text-destructive size-3" />
                      </Button>
                    ) : null}
                  </div>
                </div>
                <p className="text-muted-foreground pl-6 text-xs">{r.description || "—"}</p>
                <div className="text-muted-foreground flex flex-wrap items-center gap-2 pl-6 text-[11px]">
                  <span className="tabular-nums">
                    {ui("rbac.permCount", { count: r.permissions.length })}
                  </span>
                  <span className="tabular-nums">{ui("rbac.userCount", { count: r.user_count })}</span>
                </div>
                {active ? (
                  <div className="mt-1 flex flex-wrap gap-1 pl-6">
                    {r.permissions.map((p) => (
                      <Badge key={p} variant="outline" className="font-mono text-[10px]">
                        {permLabel(p)}
                      </Badge>
                    ))}
                  </div>
                ) : null}
                {active && roleUsers.length > 0 ? (
                  <div className="text-muted-foreground pl-6 text-[11px]">
                    {ui("rbac.roleMembers", { names: roleUsers.map((u) => u.display_name || u.username).join("、") })}
                  </div>
                ) : null}
              </Card>
            );
          })}
          {roles.length === 0 && !loading ? (
            <div className="text-muted-foreground py-16 text-center text-sm">{ui("rbac.noRoles")}</div>
          ) : null}
        </div>
      </div>

      {/* 用户对话框 */}
      <Dialog open={userDialog} onOpenChange={setUserDialog}>
        <DialogContent className="sm:max-w-md">
          <form onSubmit={submitUser}>
            <DialogHeader>
              <DialogTitle>{editingUser ? ui("rbac.editUserTitle") : ui("rbac.newUserTitle")}</DialogTitle>
              <DialogDescription>{ui("rbac.userDialogHelp")}</DialogDescription>
            </DialogHeader>
            <div className="flex flex-col gap-3 py-4">
              <div className="space-y-1.5">
                <Label htmlFor="rbac-username">{ui("rbac.username")}</Label>
                <Input
                  id="rbac-username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  disabled={Boolean(editingUser)}
                  placeholder="operator1"
                  autoFocus
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rbac-display">{ui("rbac.displayName")}</Label>
                <Input
                  id="rbac-display"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder={ui("rbac.displayNamePlaceholder")}
                />
              </div>
              <div className="space-y-1.5">
                <Label>{ui("rbac.role")}</Label>
                <Select value={roleKey} onValueChange={setRoleKey}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      {roles.map((r) => (
                        <SelectItem key={r.key} value={r.key}>
                          {r.name} ({r.key})
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setUserDialog(false)} disabled={savingUser}>
                {ui("common.cancel")}
              </Button>
              <Button type="submit" disabled={savingUser}>
                {savingUser ? ui("common.saving") : ui("common.save")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* 角色对话框 */}
      <Dialog open={roleDialog} onOpenChange={setRoleDialog}>
        <DialogContent className="sm:max-w-lg">
          <form onSubmit={submitRole}>
            <DialogHeader>
              <DialogTitle>{editingRole ? ui("rbac.editRoleTitle") : ui("rbac.newRoleTitle")}</DialogTitle>
              <DialogDescription>{ui("rbac.roleDialogHelp")}</DialogDescription>
            </DialogHeader>
            <div className="flex max-h-[60vh] flex-col gap-3 overflow-auto py-4">
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="rbac-role-key">{ui("rbac.roleKey")}</Label>
                  <Input
                    id="rbac-role-key"
                    value={roleKeyInput}
                    onChange={(e) => setRoleKeyInput(e.target.value)}
                    disabled={Boolean(editingRole)}
                    placeholder="auditor2"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="rbac-role-name">{ui("rbac.roleName")}</Label>
                  <Input
                    id="rbac-role-name"
                    value={roleName}
                    onChange={(e) => setRoleName(e.target.value)}
                    disabled={Boolean(editingRole?.builtin)}
                    placeholder={ui("rbac.roleNamePlaceholder")}
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rbac-role-desc">{ui("rbac.roleDescription")}</Label>
                <Textarea
                  id="rbac-role-desc"
                  value={roleDesc}
                  onChange={(e) => setRoleDesc(e.target.value)}
                  rows={2}
                  placeholder={ui("rbac.roleDescriptionPlaceholder")}
                />
              </div>
              <div className="space-y-1.5">
                <Label>{ui("rbac.resourceScope")}</Label>
                <Select value={roleScope} onValueChange={(v) => setRoleScope(v as "all" | "scoped")}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      <SelectItem value="all">{ui("rbac.scopeAll")}</SelectItem>
                      <SelectItem value="scoped">{ui("rbac.scopeScoped")}</SelectItem>
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label>{ui("rbac.permissions")}</Label>
                <div className="flex flex-wrap gap-1.5">
                  {PERMISSION_PRESETS.map((p) => {
                    const on = rolePerms.has(p.key);
                    return (
                      <button
                        key={p.key}
                        type="button"
                        onClick={() =>
                          setRolePerms((prev) => {
                            const next = new Set(prev);
                            if (next.has(p.key)) next.delete(p.key);
                            else next.add(p.key);
                            return next;
                          })
                        }
                        className={cn(
                          "rounded-full border px-2 py-0.5 text-[11px] transition-colors",
                          on ? "border-primary bg-primary/10 text-primary" : "hover:bg-muted",
                        )}
                      >
                        {ui(p.labelKey)}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setRoleDialog(false)} disabled={savingRole}>
                {ui("common.cancel")}
              </Button>
              <Button type="submit" disabled={savingRole}>
                {savingRole ? ui("common.saving") : ui("common.save")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
