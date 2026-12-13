<div align="center">
  <img src="ui/mark.svg" width="72" height="72" alt="Dual Agent">
  <h1>Dual Agent</h1>
  <p><strong>让 Codex 和 Antigravity 在各自的聊天里分工、互查，交付一份结果。</strong></p>
  <p>
    <a href="#ai-安装">AI 安装</a> ·
    <a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.2.3/codex-dual-agent-4.2.3-windows.zip">下载 Windows 版</a> ·
    <a href="#第一次协作">快速上手</a> ·
    <a href="docs/GUIDE.md">图文指南</a> ·
    <a href="https://github.com/jjin38345-arch/codex-dual-agent/issues">反馈</a> ·
    <a href="docs/README_EN.md">English</a>
  </p>
  <p><a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/latest">v4.2.3</a>　·　Windows　·　Python 3.10+　·　<a href="LICENSE">MIT</a></p>
</div>

> 你们一起核对表 2 和图 3，查清样本量为什么不同。

Codex 重算原始数据，Antigravity 核对方法和图注。两边都算出了 116 天。表 2 记录了全部 120 天，图 3 剔除了 4 个缺测日。你在一个面板里就能看到计算依据和修改建议。

![共同会话中，两端核对样本量，并给出修订后的图注](docs/images/chat.png)

<sub>截图来自模拟项目。你可以从任一端发起任务，双方的分工随任务调整。</sub>

## AI 安装

把下面这段话复制给能在本机执行命令的 Codex 或 Antigravity。

```text
请在这台 Windows 电脑上为 Codex 和 Antigravity 安装 Dual Agent。
项目地址 https://github.com/jjin38345-arch/codex-dual-agent
阅读 AI_SETUP.md，下载最新正式版的 Windows ZIP，核对 SHA-256 后用随包安装器安装。
保留已有聊天、数据和其他插件，不替我信任钩子、配对或发消息。
完成后核对插件版本，告诉我如何打开协作中心、还需手动完成哪些步骤。
```

[下载提示词 TXT](https://github.com/jjin38345-arch/codex-dual-agent/releases/latest/download/Dual-Agent-AI-Install.txt) · [查看 AI 安装指南](AI_SETUP.md)

### 手动安装

1. 在 Windows 上安装并登录两个客户端。确认 `codex`、`agy` 和 Python 3.10+ 可用，Python 需支持 `venv` 和 SQLite FTS5。
2. 下载 [Windows ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.2.3/codex-dual-agent-4.2.3-windows.zip) 和 [SHA-256](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.2.3/codex-dual-agent-4.2.3-windows.zip.sha256)，[核对校验值](docs/GUIDE.md#校验下载)后解压，双击 `Install.cmd`。
3. 重新加载两端插件，在 Codex 的 `/hooks` 中审阅本插件的钩子。打开 Antigravity 的 **插件 → 协作中心**，或双击 `Open-Panel.cmd`。

## 第一次协作

1. **选项目。** 要新建 Codex 聊天，先确认项目出现在 Codex 桌面侧栏。新项目按 `Ctrl+O` 添加文件夹，再回到面板点 **刷新项目**。
2. **配对。** 点 **新建共享会话**。可以同时新建两端、只新建一端，或配对两个已有聊天。核对共享范围后确认。
3. **说出目标。** 在任一已配对的聊天里发出协作指令，或在 **自主协作 → 发起协作** 中填写目标。到 **共同会话** 看回复，到 **自主协作** 看谁在做、谁在复核。

| 你想做什么 | 可以这样说 |
| --- | --- |
| 先看方案 | 你们共同研究导入速度慢的原因，先商量好方案给我看。 |
| 直接分工 | 你们协作完成这次修复，直接执行。交付补丁、复现步骤和测试结果。 |
| 独立复核 | 让另一边检查一下，按原始数据重算，列出不一致的行。 |

<details>
<summary>查看配对界面和任务分工</summary>

**创建两个聊天，或复用已有聊天**

![选择已有桌面项目并设置两端名称和工作目录](docs/images/creation.png)

**独立步骤可以并行，有前置条件的步骤等待验收**

![自主协作中的负责人、复核方、等待原因和验收记录](docs/images/autonomy.png)

</details>

## 使用边界

- 只有你确认配对的聊天会同步可见历史。共享库保存在本机，位置可改，未做应用层加密。取消配对会保留共享历史，删除共享会话也会保留原生聊天和项目文件。
- 被动同步不调用模型。新建聊天会发送待命消息，派单、协商和复核也可能消耗客户端用量。协作时相关内容会按各客户端的设置交给模型处理。
- 自动识别和唤醒取决于客户端支持和授权。**已排队** 表示消息还在等待回执。文件交接会检查编辑权和版本，直接在外部修改文件仍可能产生冲突。

## 文档

| 想了解 | 入口 |
| --- | --- |
| 配对、写作、文件交接与历史 | [图文指南](docs/GUIDE.md) · [协作提示词](docs/PROMPTS.md) |
| 暂停、解绑、归档和删除 | [管理共享会话](docs/GUIDE.md#管理共享会话) |
| 迁移、更新或卸载 | [存储与更新](docs/GUIDE.md#存储与更新) · [排查与回滚](docs/GUIDE.md#本地数据和恢复) |
| 接口、构建与发布 | [开发文档](docs/DEVELOPMENT.md) · [更新记录](CHANGELOG.md) · [全部版本](https://github.com/jjin38345-arch/codex-dual-agent/releases) |

## 声明与致谢

Dual Agent 是独立的开源插件，与 OpenAI 和 Google 无官方隶属关系。感谢 [Agy Powertools](https://github.com/WhiteBr1ck/agy-powertools) 在面板设计和 AI 安装流程上的启发。两个项目可独立安装。
