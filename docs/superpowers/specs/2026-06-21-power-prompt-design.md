# VoicePaste Power Prompt 设计

## 目标

VoicePaste 默认始终使用用户提供的 VoiceInk Enhancement System Prompt v4，以质量优先方式处理所有 LLM 语音润色。

## Prompt 来源与装配

权威源继续使用 `prompts/prompt-v4-source.md`。运行时只提取第一个 `xml` 代码块，即 `<role>` 到 `<output_directive>`；不把用法、版本更新表、设计依据或后续建议发送给模型。

源 Prompt 中写死的 `今天 → 2026-05-14` 在加载时替换为程序启动当天，例如 `今天 → 2026-06-21`。源文件保持不变，方便审计。

每次 LLM 请求仍然只有两条消息：

- `system`：动态日期处理后的完整 Power Prompt。
- `user`：`TRANSCRIPT: <Corrected ASR>`。

不附加历史上下文，不打印或记录 API key。

## 质量与失败策略

- `temperature: 0`
- `max_tokens: 1200`
- `timeout_seconds: 15`
- DeepSeek thinking mode 继续关闭。
- SDK 重试继续关闭。
- 超时或网络错误仍回退到 Corrected ASR。

完整 Prompt 会增加输入 token 和潜在延迟，这是质量优先模式的明确取舍。

## 验证

自动测试确认：

- 能从 Markdown 中准确提取 XML。
- 运行时日期是动态值，旧固定日期不再发送。
- system prompt 包含主动润色、精确化、凝练、结构化和不回答请求等核心规则。
- LLM 消息仍然只有 system 与 user。
- 配置使用 1200 输出 token 和 15 秒超时。
