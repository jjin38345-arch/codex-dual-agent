<div align="center">
  <img src="ui/mark.svg" width="64" height="64" alt="Dual Agent">
  <h1>Dual Agent</h1>
  <p><strong>让 Codex 和 Antigravity 在各自的聊天里，协作完成同一个任务。</strong></p>
  <p>
    <a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/latest">Windows 正式版</a> ·
    <a href="#ai-安装">AI 安装</a> ·
    <a href="#怎么用">使用流程</a> ·
    <a href="#已配对但对方没收到消息">收不到消息</a> ·
    <a href="docs/GUIDE.md">图文指南</a> ·
    <a href="CHANGELOG.md">更新记录</a> ·
    <a href="docs/README_EN.md">English</a>
  </p>
</div>

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/workflow-mobile.png">
  <img src="docs/images/workflow.png" width="100%" alt="在 Antigravity 左侧栏配对，从任一端发起任务，双方分工复核后交付">
</picture>

## 怎么用

1. 在 **Antigravity 左侧栏 → 协作中心** 点 **新建共享会话**。可以新建两个聊天，也可以选用一端或两端的已有聊天。
2. 选项目目录、核对两端权限。把共同目标写进 **首个任务**，也可以先留空。确认配对后，已填写的任务会自动启动。
3. 看到 **已配对** 后就可以关掉面板。在任一已配对的原生聊天里明确要求双方协作，之后在同一处补充要求、跟进进度、接收结果。普通提问仍由当前一端回答。

<details>
<summary>查看配对表单及项目选择</summary>

<img src="docs/images/pair-controls.png" width="522" alt="新建共享会话，选择项目、核对权限并填写首个任务">

如果 Codex 的项目列表没有目标目录，在 Codex 桌面端按 `Ctrl+O` 添加文件夹，再回到表单点 **刷新项目**。两个已有聊天默认仅共享消息，文件协作需要另选目录和权限。

</details>

## 工作台

工作台把等你批准的方案、需要核对的异常和双方正在处理的任务分开。平时让双方自主推进，需要做决定时再回来。

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/small.png">
  <img src="docs/images/overview.png" width="100%" alt="工作台聚焦当前分工与投递核对，其余项目按进度排列。截图使用模拟数据">
</picture>

| 你想了解什么 | 打开哪里 |
| --- | --- |
| 谁在做，谁在等 | **任务** 里查看分工、依赖、交接原话和复核进度。可以暂停、调整或接管。 |
| 双方具体说了什么 | **共同会话** 里检索原话、旧版本和投递回执。不同项目分别保存收件人和草稿。 |
| 哪份文件和决定有效 | **资料** 里查文件版本、证据与决策。批量交付可筛选待交接文件。 |
| 哪些事值得打断我 | **设置 → 智能提醒** 控制系统提示。需要决定、异常无法自动恢复、主任务首次验收完成时才提醒。 |

[查看任务与复核](docs/GUIDE.md#一句话自主协作) · [文件与历史](docs/GUIDE.md#文件与历史) · [管理配对](docs/GUIDE.md#管理共享会话)

## 已配对但对方没收到消息

**先看共同会话的「投递记录」。** 插件在线只说明连接状态。看到「本轮合并」时，对方可在当前回合取件。看到「回执待核对」时，先看原聊天和队列，避免重复发送。

若工作台列出 **待确认空闲**，点 **需要核对 → 核对待办**。也可以在项目内点 **配对与权限 → 检测配对**。

1. 展开 **连接与投递详情**，在接收方卡片点击 **核对待办 #编号**。
2. 确认原聊天空闲、没有同一条排队提醒，再点 **已确认空闲，投递一次**。这会尝试发送原待办，可能启动一次模型调用。

<img src="docs/images/pending.png" width="545" alt="待确认空闲时在接收方卡片中查找核对待办按钮">

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/confirm-idle-mobile.png">
  <img src="docs/images/confirm-idle.png" width="430" alt="核对原聊天后，允许投递已有待办一次">
</picture>

**一键修复** 只核对连接和同步，不会发测试消息。无需用问候唤醒另一端，也无需取消配对。[其他情况和恢复方法](docs/GUIDE.md#检测与修复配对)

## 安装

需要 Windows、Codex、Antigravity、可用的 `agy` 和带 SQLite FTS5 的 Python 3.10+。安装器会创建独立的 Python 环境。

### AI 安装

把下面一段交给能在本机执行命令的助手。已有本地包时附上文件路径。

```text
请在本机 Windows 上为 Codex 和 Antigravity 安装 Dual Agent。
项目地址 https://github.com/jjin38345-arch/codex-dual-agent
先读 AI_SETUP.md。优先使用我指定的本地 Windows ZIP 和同版 SHA-256 校验文件。没有指定时，从项目的最新正式版获取，不降级。
先核对来源、校验值和现有安装，检查未完成的操作。有任务运行、待发消息或未交接文件时，保留原状并告诉我。
用随包安装器完成备份和安装。保留配对、历史、其他插件及原生设置，不代我信任钩子，不发测试消息。
运行本机诊断，分别报告版本、工具发现和实际连接状态，说明还需我做的重载步骤。
```

[随包提示词](docs/INSTALL_PROMPT.txt) · [正式版提示词](https://github.com/jjin38345-arch/codex-dual-agent/releases/latest/download/Dual-Agent-AI-Install.txt) · [AI 安装指南](AI_SETUP.md)

### 手动安装

从[正式版下载页](https://github.com/jjin38345-arch/codex-dual-agent/releases/latest)获取 Windows ZIP 和同版校验文件，也可以使用维护者提供的本地包。[校验下载](docs/GUIDE.md#校验下载)后解压，双击 `Install.cmd`。升级前请先收好进行中的工作。重新加载两端插件，在 Codex **设置 → 钩子 → 双向协作** 审阅变更。

<details>
<summary>v4.4.0 指定版本链接，正式发布后可用</summary>

[Windows ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.0/codex-dual-agent-4.4.0-windows.zip) · [SHA-256](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.0/codex-dual-agent-4.4.0-windows.zip.sha256)

</details>

## 数据和用量

只同步确认配对的聊天中可见的记录。共享库和备份保存在可选的本机目录。取消配对、卸载时保留共享历史，删除共享会话不删除原生聊天和项目文件。插件权限约束协作工具以及宿主能识别的编辑动作，无法全面拦截直接 Shell 操作。

被动同步、连接检查和后台续期不调用模型。派单、复核及部分新建流程会使用客户端额度。保持两端及插件可用，模型才能接续工作。

[存储与更新](docs/GUIDE.md#存储与更新) · [备份与回退](docs/GUIDE.md#本地数据和恢复) · [开发文档](docs/DEVELOPMENT.md) · [反馈问题](https://github.com/jjin38345-arch/codex-dual-agent/issues)

Dual Agent 是独立的 [MIT](LICENSE) 项目，与 OpenAI 和 Google 无官方隶属关系。感谢 [Agy Powertools](https://github.com/WhiteBr1ck/agy-powertools) 在入口设计和 AI 安装流程方面的启发。工作台的信息布局和动效设计也参考了 [FlClash](https://github.com/concord-net/FlClash) 和 [cc-switch](https://github.com/farion1231/cc-switch)。
