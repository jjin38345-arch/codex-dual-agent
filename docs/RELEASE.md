# Dual Agent v4.4.0

[Windows ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.0/codex-dual-agent-4.4.0-windows.zip) · [SHA-256](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.0/codex-dual-agent-4.4.0-windows.zip.sha256) · [AI 安装提示词](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.0/Dual-Agent-AI-Install.txt) · [图文指南](https://github.com/jjin38345-arch/codex-dual-agent/blob/v4.4.0/docs/GUIDE.md)

上方链接在本版正式发布后可用。使用本地交付版时，从同一目录取同版 Windows ZIP 和校验文件。

### 安装

Windows 需安装 Codex、Antigravity、`agy` 和 Python 3.10+。核对 Windows ZIP 的 SHA-256，解压并双击 `Install.cmd`。也可以让能在本机运行命令的助手安装。

```text
请在本机 Windows 上为 Codex 和 Antigravity 安装 Dual Agent。
项目地址 https://github.com/jjin38345-arch/codex-dual-agent
先读 AI_SETUP.md。优先使用我指定的本地 Windows ZIP 和同版 SHA-256 校验文件。没有指定时，从项目的最新正式版获取，不降级。
先核对来源、校验值和现有安装，检查未完成的操作。有任务运行、待发消息或未交接文件时，保留原状并告诉我。
用随包安装器完成备份和安装。保留配对、历史、其他插件及原生设置，不代我信任钩子，不发测试消息。
运行本机诊断，分别报告版本、工具发现和实际连接状态，说明还需我做的重载步骤。
```

### 使用

重新加载两端插件，在 Codex 桌面端 **设置 → 钩子 → 双向协作** 审阅变更。在 **Antigravity 左侧栏 → 协作中心** 点 **新建共享会话**，选项目并核对权限。填好首个任务，或在看到 **已配对** 后再从任一端发起协作。已有配对无需重建。

**收不到消息时**，在工作台点「需要核对」，或打开项目的「配对与权限 → 检测配对」。只有接收端待确认空闲、原聊天已经空闲且没有同一提醒在排队，才选「核对待办」并允许投递一次。

[更新记录](https://github.com/jjin38345-arch/codex-dual-agent/blob/v4.4.0/CHANGELOG.md) · [反馈问题](https://github.com/jjin38345-arch/codex-dual-agent/issues)
