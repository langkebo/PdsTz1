# DRT 页面 → JS 模块 → 后端 API 速查（自动提取，重写时对照用）

页面数 29，JS 模块 33


## agents-management
- JS: `agents.js`  →  /api/multi-agent/markdown-agents, /api/multi-agent/markdown-agents/

## asset-library
- JS: `assets.js`  →  /api/assets, /api/assets/, /api/assets/batch-delete, /api/assets/bulk, /api/assets/import, /api/assets/merge, /api/assets/project-binding, /api/assets/scan-links, /api/assets/selection, /api/assets/stats, /api/batch-tasks, /api/conversations

## asset-manager
- JS: `assets.js`  →  /api/assets, /api/assets/, /api/assets/batch-delete, /api/assets/bulk, /api/assets/import, /api/assets/merge, /api/assets/project-binding, /api/assets/scan-links, /api/assets/selection, /api/assets/stats, /api/batch-tasks, /api/conversations

## asset-overview
- JS: `assets.js`  →  /api/assets, /api/assets/, /api/assets/batch-delete, /api/assets/bulk, /api/assets/import, /api/assets/merge, /api/assets/project-binding, /api/assets/scan-links, /api/assets/selection, /api/assets/stats, /api/batch-tasks, /api/conversations

## chat
- JS: `chat-files.js`  →  /api/chat-uploads, /api/chat-uploads/content, /api/chat-uploads/download, /api/chat-uploads/export, /api/chat-uploads/mkdir, /api/chat-uploads/path, /api/chat-uploads/rename
- JS: `chat.js`  →  /api/attack-chain/, /api/chat-uploads, /api/config, /api/config/tools, /api/conversations, /api/conversations/, /api/eino-agent/stream, /api/external-mcp, /api/groups, /api/groups/, /api/groups/conversations, /api/groups/mappings
- JS: `wechat-robot.js`  →  /api/robot/wechat/qrcode, /api/robot/wechat/qrcode/status, /api/robot/wechat/qrcode/verify

## chat-files
- JS: `chat-files.js`  →  /api/chat-uploads, /api/chat-uploads/content, /api/chat-uploads/download, /api/chat-uploads/export, /api/chat-uploads/mkdir, /api/chat-uploads/path, /api/chat-uploads/rename
- JS: `chat.js`  →  /api/attack-chain/, /api/chat-uploads, /api/config, /api/config/tools, /api/conversations, /api/conversations/, /api/eino-agent/stream, /api/external-mcp, /api/groups, /api/groups/, /api/groups/conversations, /api/groups/mappings
- JS: `wechat-robot.js`  →  /api/robot/wechat/qrcode, /api/robot/wechat/qrcode/status, /api/robot/wechat/qrcode/verify

## dashboard
- JS: `dashboard.js`  →  /api/agent-loop/tasks, /api/batch-tasks, /api/c2/deshell-stats, /api/config/tools, /api/external-mcp/stats, /api/gsl5/shells, /api/hitl/pending, /api/knowledge/stats, /api/monitor/stats, /api/multi-agent/markdown-agents, /api/notifications/summary, /api/pentest/sessions

## deepseek
- （JS 无同名模块，见 index.html 内联逻辑 / 其它模块）

## deshell-console
- （JS 无同名模块，见 index.html 内联逻辑 / 其它模块）

## drt-mode
- JS: `drt-ui-trim.js`  →  /api/auth/robot-, /api/config, /api/hitl/, /api/terminal/ws

## gsl5
- JS: `gsl5.js`  →  /api/gsl5/shells, /api/gsl5/status, /api/gsl5/tools

## hitl
- JS: `hitl.js`  →  /api/agent-loop/tasks, /api/config, /api/hitl/audit-strategy, /api/hitl/config, /api/hitl/config/, /api/hitl/decision, /api/hitl/default-reviewer, /api/hitl/dismiss, /api/hitl/logs, /api/hitl/logs/, /api/hitl/pending, /api/hitl/tool-whitelist

## info-collect
- JS: `info-collect.js`  →  /api/assets/import, /api/batch-tasks, /api/eino-agent/stream, /api/fofa/parse, /api/fofa/search, /api/projects

## knowledge-management
- JS: `knowledge.js`  →  /api/knowledge/categories, /api/knowledge/index, /api/knowledge/index-status, /api/knowledge/items, /api/knowledge/items/, /api/knowledge/retrieval-logs, /api/knowledge/retrieval-logs/, /api/knowledge/scan

## knowledge-retrieval-logs
- JS: `knowledge.js`  →  /api/knowledge/categories, /api/knowledge/index, /api/knowledge/index-status, /api/knowledge/items, /api/knowledge/items/, /api/knowledge/retrieval-logs, /api/knowledge/retrieval-logs/, /api/knowledge/scan

## mcp-management
- （JS 无同名模块，见 index.html 内联逻辑 / 其它模块）

## mcp-monitor
- （JS 无同名模块，见 index.html 内联逻辑 / 其它模块）

## platform-rbac
- （JS 无同名模块，见 index.html 内联逻辑 / 其它模块）

## projects
- JS: `projects.js`  →  /api/assets, /api/assets/project-binding, /api/conversations/, /api/projects, /api/projects/, /api/vulnerabilities

## roles-management
- JS: `roles.js`  →  /api/config/tools, /api/roles, /api/roles/

## settings
- JS: `settings.js`  →  /api/auth/change-password, /api/config, /api/config/apply, /api/config/list-models, /api/config/test-openai, /api/config/test-vision, /api/config/tools, /api/config/tools/, /api/external-mcp, /api/external-mcp/, /api/license/activate, /api/license/status

## skills-management
- JS: `skills.js`  →  /api/skills, /api/skills/, /api/skills/stats

## skills-monitor
- JS: `skills.js`  →  /api/skills, /api/skills/, /api/skills/stats

## supply-chain
- JS: `supply-chain.js`  →  /api/assets, /api/projects, /api/projects/
- JS: `supply-export.js`  →  /api/assets, /api/projects/
- JS: `supply-network.js`  →  /api/assets, /api/projects, /api/projects/

## supply-network
- JS: `supply-chain.js`  →  /api/assets, /api/projects, /api/projects/
- JS: `supply-export.js`  →  /api/assets, /api/projects/
- JS: `supply-network.js`  →  /api/assets, /api/projects, /api/projects/

## tasks
- JS: `tasks.js`  →  /api/agent-loop/cancel, /api/agent-loop/tasks, /api/agent-loop/tasks/completed, /api/batch-tasks, /api/batch-tasks/, /api/projects

## vuln-view
- JS: `vulnerability.js`  →  /api/projects, /api/projects/, /api/vulnerabilities, /api/vulnerabilities/, /api/vulnerabilities/batch, /api/vulnerabilities/export, /api/vulnerabilities/filter-options, /api/vulnerabilities/stats, /api/vulnerability-alerts/subscription

## vulnerabilities
- JS: `vulnerability.js`  →  /api/projects, /api/projects/, /api/vulnerabilities, /api/vulnerabilities/, /api/vulnerabilities/batch, /api/vulnerabilities/export, /api/vulnerabilities/filter-options, /api/vulnerabilities/stats, /api/vulnerability-alerts/subscription

## workflows
- JS: `workflow-package-client.js`  →  /api/workflow-package-imports, /api/workflow-package-imports/, /api/workflow-package-inspections, /api/workflow-package-inspections/
- JS: `workflows.js`  →  /api/config/tools, /api/workflows, /api/workflows/, /api/workflows/dry-run, /api/workflows/validate