**Dual Agent v4.2.3 · Codex × Antigravity 双向协作**

在任一原生聊天里提出任务，让两端分工、互查，在本机面板查看进度和结果。

[下载 Windows ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.2.3/codex-dual-agent-4.2.3-windows.zip) · [SHA-256](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.2.3/codex-dual-agent-4.2.3-windows.zip.sha256) · [下载 AI 安装提示词](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.2.3/Dual-Agent-AI-Install.txt) · [图文指南](https://github.com/jjin38345-arch/codex-dual-agent/blob/v4.2.3/docs/GUIDE.md)

### 让 AI 安装

将这段话发给能在本机执行命令的助手。下面的提示词会选择最新正式版。需要固定安装 v4.2.3 时，请指定上面的 ZIP。

```text
请在这台 Windows 电脑上为 Codex 和 Antigravity 安装 Dual Agent。
项目地址 https://github.com/jjin38345-arch/codex-dual-agent
阅读 AI_SETUP.md，下载最新正式版的 Windows ZIP，核对 SHA-256 后用随包安装器安装。
保留已有聊天、数据和其他插件，不替我信任钩子、配对或发消息。
完成后核对插件版本，告诉我如何打开协作中心、还需手动完成哪些步骤。
```

### 手动安装

1. 使用 Windows、Python 3.10+，确认 `codex` 和 `agy` 可用。
2. 核对 Windows ZIP 的 SHA-256，解压后双击 `Install.cmd`。下方的 source 包供开发使用。
3. 重新加载两个插件，在 Codex 的 `/hooks` 中审阅钩子。从 Antigravity **插件 → 协作中心** 进入，或双击 `Open-Panel.cmd`。

### 这版可以做什么

- 同时创建两个聊天、保留一端新建另一端，或配对已有聊天。新 Codex 项目先按 `Ctrl+O` 添加到桌面侧栏。
- 让两端自主分工、先提交方案或只做独立复核。可以暂停、重新分工或接管。
- 在本机检索共享历史、管理文件版本、迁移存储位置。解绑或删除共享会话会保留原生聊天和项目文件。
- v4.2.3 统一了 Windows 目录的反斜杠显示。取消选择保留原值，已删除的项目目录不再参与推荐。

被动同步不调用模型。新建聊天、派单和复核可能消耗客户端用量。

[更多协作提示词](https://github.com/jjin38345-arch/codex-dual-agent/blob/v4.2.3/docs/PROMPTS.md) · [更新记录](https://github.com/jjin38345-arch/codex-dual-agent/blob/v4.2.3/CHANGELOG.md) · [反馈问题](https://github.com/jjin38345-arch/codex-dual-agent/issues)
