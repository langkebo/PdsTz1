import {
  Activity,
  Ban,
  BellRing,
  Bot,
  BotMessageSquare,
  Box,
  Brain,
  Bug,
  CalendarClock,
  ClipboardList,
  FolderKanban,
  Fingerprint,
  FolderOpen,
  FolderSync,
  GitBranch,
  LayoutDashboard,
  type LucideIcon,
  MessageSquare,
  Network,
  PieChart,
  Plug,
  Radio,
  RadioTower,
  Repeat,
  ScrollText,
  Search,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Target,
  Terminal,
  Workflow,
  Wrench,
} from "lucide-react";

export type NavBadge = "new" | "soon";

export interface NavSubItem {
  id: string;
  title: string;
  url: string;
  icon?: LucideIcon;
  badge?: NavBadge;
  disabled?: boolean;
  newTab?: boolean;
}

interface NavItemBase {
  id: string;
  title: string;
  icon?: LucideIcon;
  badge?: NavBadge;
  disabled?: boolean;
  newTab?: boolean;
}

export interface NavMainLinkItem extends NavItemBase {
  url: string;
  subItems?: never;
}

export interface NavMainParentItem extends NavItemBase {
  subItems: NavSubItem[];
}

export type NavMainItem = NavMainLinkItem | NavMainParentItem;

export interface NavGroup {
  id: number;
  label?: string;
  labelKey?: string;
  items: NavMainItem[];
}

export const sidebarItems: NavGroup[] = [
  {
    id: 1,
    label: "工作台",
    labelKey: "nav.workbench",
    items: [
      { id: "dashboard", title: "仪表盘", url: "/dashboard", icon: LayoutDashboard },
      { id: "chat", title: "对话", url: "/chat", icon: MessageSquare },
      { id: "dsh", title: "DSH 对话", url: "/dsh", icon: BotMessageSquare },
      { id: "tasks", title: "任务", url: "/function/tasks", icon: Target },
      { id: "projects", title: "项目管理", url: "/function/projects", icon: FolderKanban },
      { id: "schedules", title: "计划任务", url: "/function/schedules", icon: CalendarClock },
    ],
  },
  {
    id: 3,
    label: "渗透分析",
    labelKey: "nav.analysis",
    items: [
      { id: "findings", title: "发现", url: "/function/findings", icon: Bug },
      { id: "findingsInsights", title: "漏洞观察", url: "/function/findings/insights", icon: PieChart, badge: "new" },
      { id: "assets", title: "资产", url: "/function/assets", icon: Network },
      { id: "coverage", title: "覆盖台账", url: "/function/coverage", icon: ClipboardList },
      { id: "recon", title: "信息收集", url: "/function/recon", icon: Search },
      { id: "equity", title: "股权穿透", url: "/function/equity", icon: GitBranch },
      { id: "supply", title: "供应链", url: "/function/supply-chain", icon: Workflow },
    ],
  },
  {
    id: 4,
    label: "运行与流量",
    labelKey: "nav.runtime",
    items: [
      { id: "traffic", title: "流量", url: "/function/traffic", icon: Activity },
      { id: "repeater", title: "请求重发", url: "/function/repeater", icon: Repeat },
      { id: "commands", title: "工具执行", url: "/function/commands", icon: Terminal },
      { id: "llm-records", title: "LLM 录制", url: "/function/llm-records", icon: Radio },
      { id: "deshell", title: "DesShell", url: "/function/deshell", icon: RadioTower },
      { id: "sync", title: "资产同步", url: "/function/sync", icon: FolderSync },
      { id: "workspace", title: "工作空间", url: "/function/workspace", icon: FolderOpen },
    ],
  },
  {
    id: 2,
    label: "系统",
    labelKey: "nav.system",
    items: [
      { id: "llm", title: "LLM", url: "/system/llm", icon: Brain },
      { id: "agents", title: "Agent", url: "/system/agents", icon: Bot },
      { id: "mcp", title: "MCP", url: "/system/mcp", icon: Plug },
      { id: "skills", title: "Skill", url: "/system/skills", icon: Sparkles },
      { id: "tools", title: "工具", url: "/system/tools", icon: Wrench },
      { id: "notify", title: "通知推送", url: "/system/notify", icon: BellRing },
      { id: "intercept", title: "拦截规则", url: "/system/intercept", icon: ShieldAlert },
      { id: "asset-intercept", title: "资产拦截", url: "/system/intercept/assets", icon: Ban },
      { id: "approvals", title: "审批记录", url: "/system/intercept/approvals", icon: ClipboardList },
      { id: "dev-loop", title: "二开审批审计", url: "/system/dev-loop", icon: GitBranch },
      { id: "sandbox", title: "沙箱容器", url: "/system/sandbox", icon: Box },
      { id: "proxy", title: "代理与出口", url: "/system/proxy", icon: Radio },
      { id: "logs", title: "日志", url: "/system/logs", icon: ScrollText },
      { id: "rbac", title: "平台权限", url: "/system/rbac", icon: ShieldCheck },
      { id: "discipline", title: "纪律机制", url: "/system/discipline", icon: Fingerprint },
      { id: "settings", title: "系统配置", url: "/system/settings", icon: Settings2 },
    ],
  },
];

// Rebuild display labels when the active language changes; IDs and URLs stay stable.
export function getSidebarItems(t: (key: string) => string): NavGroup[] {
  return sidebarItems.map((group) => ({
    ...group,
    label: group.labelKey ? t(group.labelKey) : group.label,
    items: group.items.map((item) => ({
      ...item,
      title: t(`nav.${item.id}`),
      ...(item.subItems ? { subItems: item.subItems.map((sub) => ({ ...sub, title: t(`nav.${sub.id}`) })) } : {}),
    })),
  }));
}
