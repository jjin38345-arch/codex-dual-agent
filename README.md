<div align="center">
  <img src="ui/mark.svg" width="64" height="64" alt="Dual Agent">
  <h1>Dual Agent</h1>
  <p><strong>把 Codex 和 Antigravity 的两个聊天配成一组，在任一端发起协作。</strong><br>
  双方自主分工、交叉复核，由发起方在原聊天汇总结果。</p>
  <p>
    <a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.2/codex-dual-agent-4.4.2-windows.zip"><strong>下载 Windows 版 v4.4.2</strong></a> ·
    <a href="#ai-安装">AI 安装</a> ·
    <a href="#怎么用">怎么用</a> ·
    <a href="#已配对但对方没收到消息">收不到消息</a> ·
    <a href="docs/GUIDE.md">图文指南</a> ·
    <a href="CHANGELOG.md">更新记录</a> ·
    <a href="docs/README_EN.md">English</a>
  </p>
</div>

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/workflow-mobile.png">
  <img src="docs/images/workflow.png" width="100%" alt="在协作中心配对，从任一端发起任务，由双方分工、复核并交付">
</picture>

## 怎么用

1. **配对两个聊天。** 在 **Antigravity 左侧栏 → 协作中心** 点击 **新建共享会话**。可以创建两个新聊天、沿用其中一个，或直接配对两个已有聊天。
2. **确定工作范围。** 选好项目目录，分别设置两端的权限。想立即开始就填 **首个任务**，写清共同目标和验收要求。留空也可以稍后再发。
3. **回到原聊天。** 看到 **已配对** 就可以关闭面板。之后在任一端说明目标并明确要求双方协作，补充要求、跟进进度、接收结果都在同一处完成。

同一组聊天可以反复协作。普通提问由当前一端回答，需要双方参与时，可以要求先看方案、直接执行，或只请另一端复核。

<details>
<summary>查看配对表单和项目选择</summary>

<p align="center"><img src="docs/images/pair-controls.png" width="500" alt="选择聊天、项目目录、两端权限和可选的首个任务"></p>

- 两端可以共用目录，也可以分别选目录。使用已有聊天时默认只共享消息，文件协作需要另选目录并授权。
- Codex 项目列表中缺少目标目录时，在 Codex 桌面端按 `Ctrl+O` 添加文件夹，回到表单点击 **刷新项目**。
- 已经配对的项目可以[重新编辑](docs/GUIDE.md#编辑共享会话)。只调整目录和权限会保留任务进度。

</details>

## 工作台

打开协作中心，先看 **等你决定** 和 **需要核对**。其他项目按当前步骤、负责人和进度排列。点项目看任务，在 Antigravity 原聊天旁打开 **共同会话** 可以直接查看双方的交流。

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/small.png">
  <img src="docs/images/overview.png" width="100%" alt="工作台将待批准的分工放在首位，其余项目显示负责人、步骤和状态。截图使用演示数据">
</picture>

| 入口 | 可以做什么 |
| --- | --- |
| [任务](docs/GUIDE.md#一句话自主协作) | 查看谁在执行、下一步在等什么，批准方案、调整分工或接管任务。 |
| [共同会话](docs/GUIDE.md#读懂共同会话) | 查找双方原话、复核意见和投递记录。切换项目时分别保留草稿和收件人。 |
| [资料](docs/GUIDE.md#文件与历史) | 核对当前决定、文件版本和交付清单，筛出尚未交接的文件。 |
| [智能提醒](docs/GUIDE.md#工作台与提醒) | 在设置中开启 Windows 提醒。需要你决定、异常无法自动恢复或主任务首次通过验收时再提醒。 |

**任务卡住时**，在[任务卡](docs/GUIDE.md#任务卡住时)核对执行人和项目权限。已批准的任务可直接点 **一键执行**，暂停时点 **恢复并执行** 只继续当前主任务。**一键修复** 仅核对，不会启动模型。

## 安装

需要 Windows、Codex 和 Antigravity 桌面端、可用的 `agy`，以及支持 SQLite FTS5 的 Python 3.10 或更高版本。**只需安装一次，就能配置两端插件。**

### AI 安装

把下面这段话交给能在本机执行命令的助手。已有安装包时，可以一并提供文件路径。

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

[下载提示词](https://github.com/jjin38345-arch/codex-dual-agent/releases/latest/download/Dual-Agent-AI-Install.txt) · [安装前检查与验证](AI_SETUP.md)

### 手动安装

1. 下载 [Windows 安装包](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.2/codex-dual-agent-4.4.2-windows.zip) 和 [SHA-256 校验文件](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.2/codex-dual-agent-4.4.2-windows.zip.sha256)。[校验通过](docs/GUIDE.md#校验下载)后解压，双击 `Install.cmd`。
2. 重新加载两端插件，在 **Codex 设置 → 钩子 → 双向协作** 审阅钩子。回到 **Antigravity 左侧栏 → 协作中心** 开始配对。

**从旧版升级** 时，先完成进行中的工作和文件交接，再打开 **设置 → 版本与更新** 检查更新。已有配对无需重建。[查看正式版及其他下载](https://github.com/jjin38345-arch/codex-dual-agent/releases/latest)

## 已配对但对方没收到消息

先打开 **共同会话 → 投递记录**。**插件在线** 表示通道可用，**模型已取件** 才表示对方已获取这条待办。

| 看到的状态 | 下一步 |
| --- | --- |
| 本轮合并 | 对方正在工作，可以在当前回合取件，先等待。 |
| 回执待核对 | 查看对方原聊天和队列。结果不明时不要重复发送。 |
| 待确认空闲 | 打开 **工作台 → 需要核对 → 核对待办**，按下图检查。 |

<details>
<summary><strong>图解 · 确认原聊天空闲后，如何投递已有待办一次</strong></summary>

也可以从项目进入 **配对与权限 → 检测配对**。展开 **连接与投递详情**，在接收方卡片点击 **核对待办 #编号**。

<img src="docs/images/pending.png" width="555" alt="接收方卡片的待办编号位于投递说明下方">

确认接收方原聊天空闲、队列里没有相同提醒后，点 **已确认空闲，投递一次**。这会尝试发送原待办，可能启动一个模型回合。

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/confirm-idle-mobile.png">
  <img src="docs/images/confirm-idle.png" width="480" alt="核对待办编号并确认单次投递">
</picture>

</details>

**一键修复** 会核对连接和本地同步，不会发送测试指令。无需额外发问候消息或解除配对。[查看完整排查流程](docs/GUIDE.md#检测与修复配对)

## 数据和用量

- **智能精简**　在 **设置 → 本地存储 → 分析空间** 查看项目和文件类型占用。空闲时自动核对已验收的生成物，只有原件一致且无需交接时才移除会话副本。可关闭自动精简。
- **存储**　只同步你确认配对的聊天中可见的记录。共享库与备份保存在本机，位置可更改。删除共享会话会保留原生聊天和项目文件。
- **权限**　两端可分别设为仅聊天、只读或可编辑。文件工具会核对版本和写入权限。直接执行的 Shell 命令仍受原生客户端与系统权限约束。
- **用量**　保持两个客户端和插件可用。被动同步和连接检查不调用模型。新建聊天、派单及复核可能消耗额度，所选模型会接收任务所需的上下文。

[存储与更新](docs/GUIDE.md#存储与更新) · [备份与回退](docs/GUIDE.md#本地数据和恢复) · [开发文档](docs/DEVELOPMENT.md) · [反馈问题](https://github.com/jjin38345-arch/codex-dual-agent/issues)

---

Dual Agent 是采用 [MIT 许可](LICENSE) 的独立项目，与 OpenAI 和 Google 无官方隶属关系。感谢 [Agy Powertools](https://github.com/WhiteBr1ck/agy-powertools) 在入口设计和 AI 安装方面的启发，以及 [FlClash](https://github.com/concord-net/FlClash) 和 [cc-switch](https://github.com/farion1231/cc-switch) 对工作台布局与动效的启发。
