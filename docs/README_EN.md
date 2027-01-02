<div align="center">
  <img src="../ui/mark.svg" width="64" height="64" alt="Dual Agent">
  <h1>Dual Agent</h1>
  <p><strong>Pair a Codex chat with an Antigravity chat. Start a shared task in either one.</strong><br>
  The agents split the work, review each other’s results and report back where you started.</p>
  <p>
    <a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.2/codex-dual-agent-4.4.2-windows.zip"><strong>Windows v4.4.2</strong></a> ·
    <a href="#installation">Install</a> ·
    <a href="#how-it-works">How it works</a> ·
    <a href="#paired-but-no-reply">Delivery help</a> ·
    <a href="../CHANGELOG.md">Changelog</a> ·
    <a href="../README.md">简体中文</a>
  </p>
</div>

<picture>
  <source media="(max-width: 600px)" srcset="images/workflow-mobile-en.png">
  <img src="images/workflow-en.png" width="100%" alt="Pair chats, start a task in either one and receive a reviewed result">
</picture>

## How it works

1. **Pair the chats.** From the **Antigravity left sidebar**, open **协作中心** and select **新建共享会话**. You can create both chats, reuse both, or keep one and create the other.
2. **Choose the scope.** Select each project folder and set each agent’s permissions. Fill in **首个任务** to start as soon as the chats are paired, or leave it blank for later.
3. **Work in the original chat.** Once you see **已配对**, close the panel. Ask either agent to collaborate, then use that same chat for follow-ups and the final result.

Keep the pair for future tasks. Ordinary questions stay with the current agent. For shared work you can ask to approve a plan first, proceed within existing permissions or have the other agent review a result.

<details>
<summary>Pairing form and project folders</summary>

<p align="center"><img src="images/pair-controls.png" width="500" alt="Project folders, separate permissions and optional first task"></p>

- The agents can share a folder or use separate ones. Existing chats default to chat only. Select folders and grant access to collaborate on files.
- If a project is missing, open its folder with `Ctrl+O` in Codex, then select **刷新项目** in the form.
- [Edit a pair](GUIDE.md#编辑共享会话) to change folders or permissions without losing task progress.

</details>

## Workbench

Check **等你决定** for pending decisions and **需要核对** for issues that need your attention. Open a project to see its tasks, or use **共同会话** beside the original Antigravity chat to see both sides of the conversation.

<picture>
  <source media="(max-width: 600px)" srcset="images/small.png">
  <img src="images/overview.png" width="100%" alt="A pending approval above a compact project list with owners and progress. Demo data.">
</picture>

| View | What you can do |
| --- | --- |
| 任务 · Tasks | Inspect dependencies and review evidence, approve a plan, reassign a step or take over. |
| 共同会话 · Conversation | Search messages and delivery receipts. Each project keeps its own draft and recipient. |
| 资料 · Materials | Check decisions, compare file versions and find files awaiting handoff. |
| 设置 → 智能提醒 · Notifications | Enable Windows alerts for decisions, issues that need intervention and the first acceptance of a main task. |

If an approved step is blocked by a capability mismatch, use **一键修复** to recheck the assignment without waking either agent. **一键执行** checks and dispatches in one action. For a paused conversation, **恢复并执行** resumes only the selected task. [Details in Chinese](GUIDE.md#任务卡住时)

## Installation

You’ll need Windows, both desktop apps, a working `agy` command and Python 3.10+ with SQLite FTS5. Run the installer once for both clients.

**With a local assistant**, copy the following prompt. Include any local installer and checksum paths.

```text
Install or update Dual Agent for Codex and Antigravity on this Windows computer.
Read AI_SETUP.md in https://github.com/jjin38345-arch/codex-dual-agent and check both clients.
Prefer my local package. Otherwise get the latest stable Windows ZIP and matching SHA-256 file.
Verify the source and checksum. If this version or a newer one is installed, run diagnostics only.
If any work, deliveries or file handoffs are pending, leave everything in place and tell me.
Use the bundled installer to back up and install. Preserve pairings, history, other plugins and host settings.
Leave hook trust and pairing changes to me. Do not send test messages.
Report installed versions, tool availability, connection status and any reload steps.
```

**To install manually**, download the [Windows ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.2/codex-dual-agent-4.4.2-windows.zip) and [SHA-256 file](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.2/codex-dual-agent-4.4.2-windows.zip.sha256). [Verify the checksum](GUIDE.md#校验下载), extract the archive and run `Install.cmd`. Reload both plugins and review the Dual Agent hooks in Codex settings.

**To upgrade**, finish ongoing work and file handoffs first. Open **设置 → 版本与更新** to check for updates. Existing pairs carry over. [All releases](https://github.com/jjin38345-arch/codex-dual-agent/releases)

## Paired but no reply

Check **共同会话 → 投递记录**. **插件在线** means the channel is available. **模型已取件** means the model fetched the request.

| Status | Next step |
| --- | --- |
| 本轮合并 | Let the busy agent fetch the request during its current turn. |
| 回执待核对 | Check the original chat and its queue. Avoid resending while delivery is uncertain. |
| 待确认空闲 | Open **需要核对 → 核对待办** on the workbench and follow the steps below. |

<details>
<summary>Check an idle chat and allow one delivery</summary>

From the project, open **配对与权限 → 检测配对**. Expand **连接与投递详情** and select **核对待办 #编号** on the recipient card.

<img src="images/pending.png" width="555" alt="Find the pending item number on the recipient card">

Only click **已确认空闲，投递一次** after confirming the original chat is idle and the same notice is absent from its queue. This can start one model turn.

<picture>
  <source media="(max-width: 600px)" srcset="images/confirm-idle-mobile.png">
  <img src="images/confirm-idle.png" width="480" alt="Confirm the item number and allow a single delivery">
</picture>

</details>

**一键修复** rechecks the connection and local sync without sending a test message. [Troubleshooting guide in Chinese](GUIDE.md#检测与修复配对)

## Data and usage

Only visible history from paired chats is synced. You choose local folders for shared history and backups. Deleting a shared conversation keeps the original chats and project files.

Grant chat-only, read-only or edit access separately. File tools verify versions and permissions. Direct shell commands remain subject to the host and operating system.

Keep both clients and plugins available. Passive sync and connection checks use no model calls. Creating chats, assigning work and requesting reviews can use quota. The clients can send task context to their selected models.

[User guide in Chinese](GUIDE.md) · [Developer notes](DEVELOPMENT.md) · [Report an issue](https://github.com/jjin38345-arch/codex-dual-agent/issues)

---

Dual Agent is an independent [MIT-licensed](../LICENSE) project unaffiliated with OpenAI or Google. Thanks to [Agy Powertools](https://github.com/WhiteBr1ck/agy-powertools), [FlClash](https://github.com/concord-net/FlClash) and [cc-switch](https://github.com/farion1231/cc-switch) for design inspiration.

## Local storage

Use Settings → Local storage to review space by project and type. Smart compaction runs when idle and keeps the version, size and SHA-256 for verified project outputs. Turn it off for manual cleanup. A hash cannot recover a changed or deleted file. Upgrade snapshots have separate retention.
