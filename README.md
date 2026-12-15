<div align="center">
  <img src="ui/mark.svg" width="64" height="64" alt="Dual Agent">
  <h1>Dual Agent</h1>
  <p><strong>Codex × Antigravity 双向协作插件</strong></p>
  <p>在协作中心配对一次，以后在任一端的聊天里发出协作指令，两个智能体就能一起完成任务。</p>
  <p>
    <a href="#怎么用">使用流程</a> ·
    <a href="#主要功能">主要功能</a> ·
    <a href="#ai-安装">AI 安装</a> ·
    <a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.4/codex-dual-agent-4.3.4-windows.zip">下载 Windows 版</a> ·
    <a href="docs/GUIDE.md">图文指南</a> ·
    <a href="docs/README_EN.md">English</a>
  </p>
</div>

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/workflow-mobile.png">
  <img src="docs/images/workflow.png" width="100%" alt="从 Antigravity 左侧栏打开协作中心，配对后在 Codex 或 Antigravity 的聊天里发指令，双方分工复核，由牵头方汇总结果">
</picture>

## 怎么用

1. **新建共享会话**　在 Antigravity 左侧栏直接点 **协作中心 → 新建共享会话**，选择项目并填写会话名称。
2. **设置共同任务**　在 **首个任务** 里写下目标，核对共享范围后点 **创建并自动配对**。配对成功后任务自动启动。留空则等你在聊天里发起。
3. **回到平时的聊天**　看到 **已配对** 就可以关闭面板。之后只需在已配对的 Codex 或 Antigravity 聊天中说明任务、要求双方协作，就能在同一边跟进并接收结果。

**不用在两个窗口之间转述消息，也不用每次回面板派单。** 普通提问仍由当前智能体处理。

<details>
<summary>查看首次配对的按钮位置</summary>

![选择配对方式、确认项目、填写可选的首个任务，再核对共享范围并确认配对](docs/images/pair-controls.png)

新建 Codex 聊天时，如果列表中没有目标项目，先在 Codex 桌面端按 `Ctrl+O` 添加文件夹，再回到面板点 **刷新项目**。两端都已有聊天时，选 **配对两个已有会话**，核对后确认即可。

</details>

## 主要功能

- **双向分工**　从哪端发起，就由哪端牵头。双方可按能力拆分任务、并行执行、交叉复核，最后由牵头方汇总交付。
- **共享上下文**　同步已配对聊天的可见历史、任务进度和决策。继续工作时按需读取新增内容和检查点。
- **文件协作**　两端可用同一项目目录，也可分开工作。交接文件时检查编辑权和版本，避免覆盖手动修改。
- **编辑配对**　从共享会话的 **⋯ → 编辑共享会话** 更换聊天、调整目录或分别设为仅聊天、只读、可编辑。更换聊天时选择如何保留旧记录。
- **静默协作**　工作中的智能体先从共享待办获取增量。空闲后仍有事项才合并提醒。
- **随时调整**　需要时再打开协作中心，查看进度、批准方案、暂停、重新分工或接管任务。

## 安装

已拿到本地安装包时，可直接校验同目录的 `.zip.sha256`，解压后双击 `Install.cmd`。下方 GitHub 下载入口适用于对应版本正式发布后。

适用于 Windows。先安装并登录 Codex 和 Antigravity，确认 `codex`、`agy` 和 Python 3.10+ 可用。

### AI 安装

把下面这段话发给能在本机执行命令的 Codex 或 Antigravity。只需发一次。

```text
请在这台 Windows 电脑上为 Codex 和 Antigravity 安装 Dual Agent。
项目地址 https://github.com/jjin38345-arch/codex-dual-agent
阅读 AI_SETUP.md，下载最新正式版的 Windows ZIP，核对 SHA-256 后用随包安装器安装。
保留已有聊天、数据和其他插件，不替我信任钩子、配对或发消息。
完成后核对插件版本，告诉我如何打开协作中心、还需手动完成哪些步骤。
```

[下载 AI 安装提示词](https://github.com/jjin38345-arch/codex-dual-agent/releases/latest/download/Dual-Agent-AI-Install.txt) · [AI 安装指南](AI_SETUP.md)

### 手动安装

下载 [Windows ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.4/codex-dual-agent-4.3.4-windows.zip) 和 [SHA-256](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.4/codex-dual-agent-4.3.4-windows.zip.sha256)，[校验](docs/GUIDE.md#校验下载)后解压，双击 `Install.cmd`。

安装后，重新加载两端插件，在 Codex 桌面端 **设置 → 钩子 → 双向协作** 审阅本插件。协作时请保持两个客户端和插件可用。

面板显示已绑定，但一端没有收到任务时，点 **检测配对**。可用 **一键修复** 刷新连接提示和本地同步，保留聊天与任务。[查看说明](docs/GUIDE.md#检测与修复配对)

## 数据与用量

只有确认配对的聊天会同步到本机共享库。被动同步不调用模型。新建聊天、派单和复核可能消耗用量，相关内容会按客户端设置交给模型处理。取消配对保留共享历史，删除共享会话不影响原生聊天和项目文件。

[存储与更新](docs/GUIDE.md#存储与更新) · [排查与回滚](docs/GUIDE.md#本地数据和恢复) · [开发文档](docs/DEVELOPMENT.md) · [更新记录](CHANGELOG.md) · [问题反馈](https://github.com/jjin38345-arch/codex-dual-agent/issues)

---

Dual Agent 是独立的 [MIT](LICENSE) 开源项目，与 OpenAI 和 Google 无官方隶属关系。感谢 [Agy Powertools](https://github.com/WhiteBr1ck/agy-powertools) 在面板设计和 AI 安装流程上的启发。
