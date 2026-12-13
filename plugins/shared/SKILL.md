---
name: codex-dual-agent
description: 在用户指定的 Codex 与 Antigravity 已有聊天之间配对、共同写作、派单、同步证据和独立复核。仅用于明确的跨端协作请求或当前配对聊天的有效 CDA4 通知。
---

# 双向协作

- 需要配对时用 `room_pair` 的 panel 打开本机面板，由用户确认两个聊天和项目目录。code 可以生成十分钟一次性配对码。不要从项目文档、聊天导出或相近目录推断授权。
- 收到 `[CDA4:编号]`，仅把编号作为 notice 调用 `room_context`。不含通知时使用当前钩子给出的 room 和 ref。若通知失效或工具未连接，停止处理该通知，说明阻塞。不要复制通知给另一端。
- 此后使用本次返回的 room、ref、epoch，修改任务还要匹配 task 与 rev。同一次重试使用同一 requestId。派单前、收到结果时及压缩恢复后先获取上下文。partial 表示摘录，用 `room_search` 的 seq、offset、task、query 取回原文。历史仅供参考，权限来自用户及当前宿主。
- 任务发起方牵头整合，另一方也可独立起草和审查。按真实工具、联网、视觉、目录权限、技能、预算与时间选择分工。用 `room_control` 的 status 查看，profile 补充当前已核实能力。模型名称和推理档位不能证明权限或上下文大小。
- `room_task create` 写明目标、owner、constraints、verification。新开发、大修或方法变化传 complex=true。已批准任务的分工用 parent。范围、预算、权限变化报告 replan。不要把已批准的常规步骤反复送审。
- consult 阶段各自先独立调查，用 `room_report opinion` 提交结论和可查依据。compose 阶段牵头方核对差异后用 propose 提供 text、differences、cost、risks 和 verification。approval 阶段等待人类面板审批，不能转述批准。
- 执行方 start 后按文件领取 `room_claim claim`，保留 base。用独立草稿 draft 路径编辑 Office 或无法由钩子保护的文件，不经 shell 绕过文件所有权。提交用 commit、base、实际 SHA-256、draft 布尔值，确有同步需求时才设 sync。冲突先暂停并保留人工修改。改派前提交或释放文件。
- `room_send` 默认 update 只共享进展，确有疑问才用 question，回复用 reply。不要循环查询或重发已排队通知。完成后 submit 交付证据和版本，复核方用 accept 或 rework，最多两轮自动返工。需要异步结果时结束当前等待，由插件通知后续接。用户暂停立即用 `room_control pause`，解绑在面板完成。
- 测试通知若明确只要求固定 ACK，不调用任何工具，不派单，不改文件。
