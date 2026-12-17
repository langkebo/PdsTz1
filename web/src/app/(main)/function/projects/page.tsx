"use client";

import * as React from "react";

import Link from "next/link";

import {
  ChevronRightIcon,
  FolderKanbanIcon,
  PencilIcon,
  PlusIcon,
  RefreshCwIcon,
  SearchIcon,
  Trash2Icon,
} from "lucide-react";
import { toast } from "sonner";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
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
import { Textarea } from "@/components/ui/textarea";
import { useLiveTranslation } from "@/i18n/use-live-translation";
import { api } from "@/lib/api";
import type { DSHProject } from "@/lib/types";

// 项目管理页（对照原项目截图 48cd5bd9）：项目卡片/列表 + 新建 + 编辑 + 删除。
// 数据来源：DRT 兼容层的 GET/POST/PUT/DELETE /api/projects（dsh_projects 表，
// 由 pentrack 双写钩子写入，也可在此手工建/改/删）。
export default function ProjectsPage() {
  const { t } = useLiveTranslation();
  const [projects, setProjects] = React.useState<DSHProject[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [query, setQuery] = React.useState("");
  const [error, setError] = React.useState("");

  const [open, setOpen] = React.useState(false);
  const [editing, setEditing] = React.useState<DSHProject | null>(null);
  const [name, setName] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [scope, setScope] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const [removing, setRemoving] = React.useState<DSHProject | null>(null);

  const load = React.useCallback(async () => {
    try {
      const list = await api.projects();
      setProjects(list);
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

  function openCreate() {
    setEditing(null);
    setName("");
    setDescription("");
    setScope("");
    setOpen(true);
  }

  function openEdit(p: DSHProject) {
    setEditing(p);
    setName(p.name);
    setDescription(p.description ?? "");
    setScope(p.scope_json ?? "");
    setOpen(true);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      toast.error(t("projects.nameRequired"));
      return;
    }
    setSaving(true);
    try {
      if (editing) {
        await api.updateProject(editing.id, { name: name.trim(), description, scope_json: scope });
        toast.success(t("projects.updated"));
      } else {
        await api.createProject({ name: name.trim(), description, scope_json: scope });
        toast.success(t("projects.created"));
      }
      setOpen(false);
      await load();
    } catch (err) {
      toast.error(t("projects.saveFailed", { message: (err as Error).message }));
    } finally {
      setSaving(false);
    }
  }

  async function confirmDelete() {
    if (!removing) return;
    try {
      await api.deleteProject(removing.id);
      toast.success(t("projects.deleted"));
      setRemoving(null);
      await load();
    } catch (err) {
      toast.error(t("projects.deleteFailed", { message: (err as Error).message }));
    }
  }

  const visible = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return projects;
    return projects.filter(
      (p) => p.name.toLowerCase().includes(q) || (p.description ?? "").toLowerCase().includes(q),
    );
  }, [projects, query]);

  return (
    <div className="flex flex-1 flex-col gap-4">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <FolderKanbanIcon className="size-5" />
          </div>
          <div>
            <h1 className="text-xl font-semibold tracking-tight">{t("projects.title")}</h1>
            <p className="text-muted-foreground text-sm">{t("projects.subtitle")}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("projects.searchPlaceholder")}
              className="h-8 w-52 pl-8 text-sm"
            />
          </div>
          <Button size="sm" variant="outline" onClick={() => void load()}>
            <RefreshCwIcon />
            {t("projects.refresh")}
          </Button>
          <Button size="sm" onClick={openCreate}>
            <PlusIcon />
            {t("projects.new")}
          </Button>
        </div>
      </div>

      {error ? (
        <div className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
          {t("projects.loadFailed", { message: error })}
        </div>
      ) : null}

      {/* Body */}
      {loading ? (
        <div className="text-muted-foreground py-16 text-center text-sm">{t("common.loading")}</div>
      ) : visible.length === 0 ? (
        <Card className="flex flex-col items-center justify-center gap-3 py-14 text-center">
          <FolderKanbanIcon className="text-muted-foreground/40 size-10" />
          <p className="text-sm font-medium">
            {projects.length === 0 ? t("projects.emptyTitle") : t("projects.noMatch")}
          </p>
          <p className="text-muted-foreground max-w-md text-xs">{t("projects.emptyHint")}</p>
          {projects.length === 0 ? (
            <Button size="sm" onClick={openCreate}>
              <PlusIcon />
              {t("projects.new")}
            </Button>
          ) : null}
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {visible.map((p) => (
            <Card key={p.id} className="gap-2">
              <CardHeader className="pb-1">
                <div className="flex items-start justify-between gap-2">
                  <CardTitle className="min-w-0 truncate text-base">{p.name}</CardTitle>
                  <div className="flex shrink-0 items-center gap-1">
                    <Button
                      size="icon"
                      variant="ghost"
                      className="size-7"
                      aria-label={t("projects.edit")}
                      onClick={() => openEdit(p)}
                    >
                      <PencilIcon className="size-3.5" />
                    </Button>
                    <Button
                      size="icon"
                      variant="ghost"
                      className="size-7"
                      aria-label={t("projects.delete")}
                      onClick={() => setRemoving(p)}
                    >
                      <Trash2Icon className="text-destructive size-3.5" />
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="flex flex-col gap-3">
                <p className="text-muted-foreground line-clamp-2 min-h-[2.5rem] text-xs">
                  {p.description || t("projects.noDescription")}
                </p>
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge variant="outline" className="text-[10px]">
                    {t("projects.statFacts")} {p.fact_count ?? 0}
                  </Badge>
                  <Badge variant="outline" className="text-[10px]">
                    {t("projects.statEdges")} {p.edge_count ?? 0}
                  </Badge>
                  <Badge variant={p.vuln_count > 0 ? "default" : "outline"} className="text-[10px]">
                    {t("projects.statVulns")} {p.vuln_count ?? 0}
                  </Badge>
                </div>
                <div className="text-muted-foreground flex items-center justify-between border-t pt-2 text-[10px]">
                  <span className="tabular-nums">
                    {t("projects.createdAt")} {fmtDate(p.created_at)}
                  </span>
                  <Link
                    href={`/function/findings?project=${encodeURIComponent(p.id)}`}
                    className="flex items-center gap-0.5 hover:text-foreground"
                  >
                    {t("projects.viewFindings")}
                    <ChevronRightIcon className="size-3" />
                  </Link>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Create / Edit dialog */}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-lg">
          <form onSubmit={submit}>
            <DialogHeader>
              <DialogTitle>{editing ? t("projects.editTitle") : t("projects.newTitle")}</DialogTitle>
              <DialogDescription>{t("projects.dialogHelp")}</DialogDescription>
            </DialogHeader>
            <div className="flex flex-col gap-3 py-4">
              <div className="space-y-1.5">
                <Label htmlFor="project-name">{t("projects.name")}</Label>
                <Input
                  id="project-name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={t("projects.namePlaceholder")}
                  autoFocus
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="project-desc">{t("projects.description")}</Label>
                <Textarea
                  id="project-desc"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  rows={3}
                  placeholder={t("projects.descriptionPlaceholder")}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="project-scope">{t("projects.scope")}</Label>
                <Textarea
                  id="project-scope"
                  value={scope}
                  onChange={(e) => setScope(e.target.value)}
                  rows={2}
                  placeholder={t("projects.scopePlaceholder")}
                />
              </div>
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setOpen(false)} disabled={saving}>
                {t("common.cancel")}
              </Button>
              <Button type="submit" disabled={saving}>
                {saving ? t("common.saving") : t("common.save")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Delete confirm */}
      <AlertDialog open={Boolean(removing)} onOpenChange={(v) => !v && setRemoving(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t("projects.deleteTitle")}</AlertDialogTitle>
            <AlertDialogDescription>
              {t("projects.deleteHelp", { name: removing?.name ?? "" })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("common.cancel")}</AlertDialogCancel>
            <AlertDialogAction onClick={() => void confirmDelete()}>{t("projects.delete")}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

function fmtDate(ts: string): string {
  if (!ts) return "—";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toLocaleDateString(undefined, { year: "numeric", month: "2-digit", day: "2-digit" });
}
