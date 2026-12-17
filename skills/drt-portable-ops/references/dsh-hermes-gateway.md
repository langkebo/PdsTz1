# dsh → Hermes gateway (8642) 转发实测分析 (2026-08-16)

## 配置位置与内容
- dsh 实例配置目录: `C:\app\drt\platform\03-dsh配置\.dsh`(dsh) / `.dsh-flash`(dsh-flash, 3081)
  > ⚠️ 2026-09-14 复核: 本机已不存在 `03-dsh配置`/`.dsh*` 目录(C:\app\drt\platform 为重组后布局, 仅剩 agents/data/desshell/gsl5/mcp/web)。
  > 使用前请先确认 dsh 实例当前落在哪个路径, 再对照下方 settings.yaml 内容。
- `settings.yaml`:
  ```yaml
  agent-default-model:
    provider: hermes
    model: hermes-agent
  llm-pi-ai:
    providers:
      hermes:
        displayName: Hermes Gateway
        apiKeyEnv: HERMES_API_KEY
        api: openai-completions
        baseURL: http://127.0.0.1:8642/v1
        models:
          - id: hermes-agent
            contextWindow: 120000
            maxTokens: 16384
            compat:
              thinkingFormat: deepseek     # 按 DeepSeek 样式渲染 reasoning_content
              supportsReasoningEffort: false
  ```
- `.credentials.yaml`: HERMES_API_KEY(实测 43 字符, 与平台 hermes-engine key `<REDACTED-PLATFORM-KEY>` 完全一致)

## 实测结果 (POST /v1/chat/completions, model=hermes-agent, stream=true)
- HTTP 200, Content-Type: text/event-stream(OpenAI 兼容 SSE)
- chunk 结构: 先 `delta.reasoning_content`(agent 思考文本), 后 `delta.content`(正文)
- 整轮 ~6.5s(含 agent 思考), 首 token 数秒延迟

## 行为要点(回答"会出现什么奇妙反应")
1. **无状态**: 每个 chat completion 请求 = 全新独立 Hermes agent。dsh 多轮对话若不全量回传历史, Hermes 每轮失忆(上一句"记住这个路径"下一句就不知道)。Hermes 的持久记忆(跨会话注入)认得用户, 但不记得当前 dsh 会话内刚说的。
2. **推理区直播工具动作**: reasoning_content 含 `🔧 正在执行 execute_code` / `✅ 完成` 等; dsh thinkingFormat=deepseek 会渲染成"推理过程"。极简 UI 若假设纯文本对话, 这块渲染怪异(动作刷屏/符号溢出)。
3. **问话背后真执行工具**: 转发的是完整 agent(execute_code/terminal/浏览器/MCP 全量), 不是纯 LLM。用户随口一句"看下磁盘"会真的调工具。
4. **token 线性膨胀**: 历史全量回传时, Hermes 系统提示词 ~20K 起步, 长对话每轮全量重发(坑1e 实测: 16 轮 24K→110K, +356%)。极简模式若不做裁剪, 长对话越来越慢。
5. **并发负载**: 平台 + dsh 同时走 8642, 多个 agent 并发, gateway 排队。

## 适用结论
- 短对话/单轮问答: 没问题
- 长会话/需要状态: 走 Hermes CLI(有压缩+增量)或平台, 别走 dsh 转发
- 认证失败先查: HERMES_API_KEY 是否与平台 hermes-engine key 一致(不一致 401)
- 平台登录接口连续失败会 429 限流(rate limit exceeded, 几分钟自愈) — 勿高频重试登录
