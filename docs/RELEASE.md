[下载 Windows ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.8/codex-dual-agent-4.3.8-windows.zip) · [SHA-256](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.8/codex-dual-agent-4.3.8-windows.zip.sha256) · [下载 AI 安装提示词](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.8/Dual-Agent-AI-Install.txt) · [图文指南](https://github.com/jjin38345-arch/codex-dual-agent/blob/main/docs/GUIDE.md)

<details>
<summary>安装与首次配对</summary>

### 让 AI 安装

将这段话发给能在本机执行命令的助手。下面的提示词会选择最新正式版。需要固定安装 v4.3.8 时，请指定上面的 ZIP。

```text
请在这台 Windows 电脑上为 Codex 和 Antigravity 安装 Dual Agent。
项目地址 https://github.com/jjin38345-arch/codex-dual-agent
阅读 AI_SETUP.md，下载最新正式版的 Windows ZIP，核对 SHA-256 后用随包安装器安装。
保留已有聊天、数据和其他插件，不替我信任钩子、配对或发消息。
完成后核对插件版本，告诉我如何打开协作中心、还需手动完成哪些步骤。
```

### 手动安装

1. 在 Windows 上安装两个桌面客户端，确认 Python 3.10+ 和 `agy` 可用。安装器会自动查找 Codex。
2. 核对 Windows ZIP 的 SHA-256，解压后双击 `Install.cmd`。下方的 source 包供开发使用。
3. 重新加载两个插件，在 Codex 桌面端「设置 → 钩子」审阅双向协作插件。

### 开始协作

1. 直接点击 Antigravity 左侧栏的 **协作中心**，选择 **新建共享会话**。
2. 选项目、填名称，在 **首个任务** 中填写共同目标，确认共享范围并配对。也可以留空，之后从聊天发起。
3. 看到 **已配对** 就可以关闭面板。如果填写了首个任务，配对成功后会自动启动。日常只需在任一已配对聊天里要求双方协作。

</details>

[更多协作提示词](https://github.com/jjin38345-arch/codex-dual-agent/blob/v4.3.8/docs/PROMPTS.md) · [更新记录](https://github.com/jjin38345-arch/codex-dual-agent/blob/v4.3.8/CHANGELOG.md) · [反馈问题](https://github.com/jjin38345-arch/codex-dual-agent/issues)
