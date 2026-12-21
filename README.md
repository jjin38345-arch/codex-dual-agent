<div align="center">
  <img src="ui/mark.svg" width="64" height="64" alt="Dual Agent">
  <h1>Dual Agent</h1>
  <p><strong>Codex × Antigravity 双向协作插件</strong></p>
  <p>配对一次，之后在任一端发指令。Codex 和 Antigravity 自主分工、交叉复核，由牵头方汇总交付。</p>
  <p>
    <a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.8/codex-dual-agent-4.3.8-windows.zip">下载 Windows 版 v4.3.8</a> ·
    <a href="#ai-安装">AI 安装</a> ·
    <a href="#怎么用">使用流程</a> ·
    <a href="#已配对但对方没收到消息">收不到消息</a> ·
    <a href="#主要功能">主要功能</a> ·
    <a href="docs/GUIDE.md">图文指南</a> ·
    <a href="CHANGELOG.md">更新记录</a> ·
    <a href="docs/README_EN.md">English</a>
  </p>
</div>

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/workflow-mobile.png">
  <img src="docs/images/workflow.png" width="100%" alt="在 Antigravity 左侧栏配对，从任一端发出任务，双方分工复核后交付">
</picture>

## 怎么用

1. **配对两个聊天**　在 Antigravity 左侧栏点 **协作中心 → 新建共享会话**。可以同时新建两个聊天，也可以沿用一端或两端的已有聊天。
2. **设定共同任务**　选好项目和两端权限，核对共享范围。填写 **首个任务**，配对后就会启动。也可以留空，稍后从聊天发起。
3. **回到任一端聊天**　看到 **已配对** 就可以关闭面板。在任一已配对的聊天里明确要求双方协作，之后在同一个窗口补充要求、跟进进度、接收结果。

普通提问仍由当前智能体回答。**无需在两个窗口之间转发消息，也不用每一步都回面板派单。**

<details>
<summary>查看配对按钮和项目选择</summary>

![选择配对方式和项目，填写首个任务，确认共享范围](docs/images/pair-controls.png)

新建 Codex 聊天时，如果项目不在列表里，先在 Codex 桌面端按 `Ctrl+O` 添加文件夹，再回面板点 **刷新项目**。新建聊天选 **创建并自动配对**。保留两个已有聊天时，选 **配对两个已有会话 → 核对配对 → 确认并配对**。

</details>

## 已配对但对方没收到消息

**先看「投递记录」。** 两端绿点表示插件在线。若顶部出现 **核对待办**，且目标端显示 **待确认空闲** 或 **未发送，待核实**，消息还在共享会话里等候。无需重新配对，也不用去原聊天发问候。

1. 点顶部的 **核对待办**，展开 **连接与投递详情**。
2. 在接收方卡片里点蓝色的 **核对待办 #编号**，核对要发的那一条。编号以你的面板为准。
3. 查看对方的原聊天。确认已空闲、没有同一条提醒排队后，点 **已确认空闲，投递一次**。只点一次，可能启动一个模型回合。

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/confirm-idle-mobile.png">
  <img src="docs/images/confirm-idle.png" width="100%" alt="从顶部核对待办进入接收方卡片，点击待办编号，确认原聊天空闲后投递一次">
</picture>

看到该条记录变为 **已取上下文**，就表示对方已读取这条待办。若显示 **等待回执** 或 **投递待核实**，先看原聊天，避免重复发送。**一键修复** 用于核对连接和同步，不会重发消息。[更多排查方法](docs/GUIDE.md#检测与修复配对)

## 主要功能

| 工作环节 | 双方如何协作 |
| --- | --- |
| 分工与复核 | 发起方牵头，按能力和权限分工。独立步骤可并行，关键成果由另一端复核。 |
| 长任务 | 插件自动记录原聊天里的可见进展。恢复时可查看检查点和待办，自动记录标为“待核实”。 |
| 文件协作 | 两端可共用或分别指定目录。同一文件一次只由一端编辑。插件根据工作记录自动续期，发现外部改动时停止续期，交接前核对版本。 |
| 消息提醒 | 对方忙时合并待办，优先在当前轮处理。确认空闲后仍有工作才提醒。 |
| 人工控制 | 随时回到面板批准方案、暂停、重新分工或接管。通过 **⋯ → 编辑共享会话** 更换聊天、调整目录或分别设置仅聊天、只读、可编辑。 |

<details>
<summary>如何确认配对和收件状态</summary>

在协作中心点 **检测配对**。两端插件会在本机确认连接，检查或修复时无需在聊天中发送测试消息。

<img src="docs/images/silent-pair.png" width="642" alt="检测配对面板显示两端在线、上次双端确认时间和一键修复入口">

**已配对** 表示两个聊天已绑定。展开 **连接与投递详情** 可查看对方是否已获取任务上下文。连接异常时可点 **一键修复**，保留现有任务和已读位置。[排查连接问题](docs/GUIDE.md#检测与修复配对)

</details>

## 安装

适用于 Windows。先安装并登录 Codex 和 Antigravity，确认 `agy` 和 Python 3.10+ 可用。安装器会自动查找桌面端附带的 Codex。以下方式任选一种。

### AI 安装

复制下面的提示词，发给能在本机执行命令的 Codex 或 Antigravity。

```text
请在这台 Windows 电脑上为 Codex 和 Antigravity 安装 Dual Agent。
项目地址 https://github.com/jjin38345-arch/codex-dual-agent
阅读 AI_SETUP.md，下载最新正式版的 Windows ZIP，核对 SHA-256 后用随包安装器安装。
保留已有聊天、数据和其他插件，不替我信任钩子、配对或发消息。
完成后核对插件版本，告诉我如何打开协作中心、还需手动完成哪些步骤。
```

[下载 AI 安装提示词](https://github.com/jjin38345-arch/codex-dual-agent/releases/latest/download/Dual-Agent-AI-Install.txt) · [AI 安装指南](AI_SETUP.md)

### 手动安装

下载 [Windows ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.8/codex-dual-agent-4.3.8-windows.zip) 和 [SHA-256](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.8/codex-dual-agent-4.3.8-windows.zip.sha256)，[校验下载](docs/GUIDE.md#校验下载)后解压，双击 `Install.cmd`。

**安装或升级后**，重新加载两端插件，在 Codex 桌面端 **设置 → 钩子 → 双向协作** 审阅本插件。协作期间保持两个客户端和插件可用。

## 数据与用量

插件只同步你确认配对的聊天中可见的消息。共享库和备份保存在本机，可自定义位置。取消配对保留共享历史，删除共享会话不会删除原生聊天和项目文件。

被动同步、连接检查和后台续期不调用模型。新建聊天、派单和复核可能调用所选模型并消耗额度。客户端仍会显示领取文件、提交成果或请求复核等实际工具调用。

[存储与更新](docs/GUIDE.md#存储与更新) · [备份与恢复](docs/GUIDE.md#本地数据和恢复) · [开发文档](docs/DEVELOPMENT.md) · [问题反馈](https://github.com/jjin38345-arch/codex-dual-agent/issues)

---

Dual Agent 是独立的 [MIT](LICENSE) 开源项目，与 OpenAI 和 Google 无官方隶属关系。感谢 [Agy Powertools](https://github.com/WhiteBr1ck/agy-powertools) 在面板设计和 AI 安装流程上的启发。
