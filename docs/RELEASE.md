### 下载与安装

[Windows 安装包](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.0/codex-dual-agent-4.4.0-windows.zip) · [SHA-256 校验文件](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.0/codex-dual-agent-4.4.0-windows.zip.sha256) · [AI 安装提示词](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.0/Dual-Agent-AI-Install.txt) · [源码包](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.0/codex-dual-agent-4.4.0-source.zip)

- **已有配对**　先完成当前工作和文件交接，再从 **设置 → 版本与更新** 检查更新。升级后保留原配对。
- **首次安装**　准备 Windows、Codex 和 Antigravity 桌面端、`agy` 和 Python 3.10+。下载 Windows 安装包并[核对 SHA-256](https://github.com/jjin38345-arch/codex-dual-agent/blob/v4.4.0/docs/GUIDE.md#校验下载)，解压后双击 `Install.cmd`。
- **安装完成**　重新加载两端插件，在 **Codex 设置 → 钩子 → 双向协作** 审阅变更。若右侧的「共同会话」仍是旧配色，先保存草稿，再关闭并重新打开该面板。

<details>
<summary>用 AI 安装或更新，展开复制提示词</summary>

```text
请在这台 Windows 电脑上为 Codex 和 Antigravity 安装或更新 Dual Agent。
项目地址 https://github.com/jjin38345-arch/codex-dual-agent
先读项目的 AI_SETUP.md，检查两端环境和已安装的版本。
优先用我指定的本地包，否则下载最新正式版的 Windows ZIP 和同版 SHA-256 文件。
核对来源与校验值。已是同版或更高版本时只做诊断，不重复安装或降级。
若有运行中的任务、待发消息或未交接文件，保留现场并告诉我。
用随包安装器备份和安装，保留配对、历史、其他插件及原生设置。
不要代我信任钩子、修改配对或发送测试消息。
最后报告两端版本、工具和连接状态，说明我还需要完成的重载步骤。
```

</details>

### 开始协作

在 **Antigravity 左侧栏 → 协作中心** 点 **新建共享会话**。核对两个聊天、目录和权限后确认配对。可以填好 **首个任务** 立即开始，也可以等到 **已配对** 后关闭面板，直接在任一聊天里要求双方协作。

[图文指南](https://github.com/jjin38345-arch/codex-dual-agent/blob/v4.4.0/docs/GUIDE.md) · [已配对但对方没收到消息](https://github.com/jjin38345-arch/codex-dual-agent/blob/v4.4.0/docs/GUIDE.md#已配对但对方没收到消息) · [更新记录](https://github.com/jjin38345-arch/codex-dual-agent/blob/v4.4.0/CHANGELOG.md) · [反馈问题](https://github.com/jjin38345-arch/codex-dual-agent/issues)
