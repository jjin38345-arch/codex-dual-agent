<div align="center">
  <img src="../ui/mark.svg" width="64" height="64" alt="Dual Agent">
  <h1>Dual Agent</h1>
  <p><strong>Two-way collaboration for Codex and Antigravity</strong></p>
  <p>Pair two chats once. Start from either chat and let the agents divide the work, review each other’s results and deliver one answer.</p>
  <p>
    <a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.8/codex-dual-agent-4.3.8-windows.zip">Download for Windows v4.3.8</a> ·
    <a href="#install-with-an-agent">AI installation</a> ·
    <a href="#how-it-works">How it works</a> ·
    <a href="#paired-but-no-reply">No reply?</a> ·
    <a href="#features">Features</a> ·
    <a href="GUIDE.md">Guide (中文)</a> ·
    <a href="../CHANGELOG.md">Changelog (中文)</a> ·
    <a href="../README.md">简体中文</a>
  </p>
</div>

<picture>
  <source media="(max-width: 600px)" srcset="images/workflow-mobile-en.png">
  <img src="images/workflow-en.png" width="100%" alt="Pair chats in the Antigravity sidebar, start in either chat, then receive a reviewed result">
</picture>

## How it works

1. **Pair two chats.** In the Antigravity left sidebar, open **协作中心** (Collaboration Center) and select **新建共享会话** (New shared chat). Create both chats, keep one you already use, or pair two existing chats.
2. **Set a shared goal.** Choose your project and permissions for each side. Review the sharing scope. Enter a first task to start as soon as the chats are paired, or leave it blank to start later.
3. **Continue in either chat.** Once you see **已配对** (Paired), close the panel. Ask both agents to collaborate in either paired chat. Add requirements, follow progress and receive the result in the same window.

Ordinary questions stay with the agent you address. **You can leave the panel closed while the agents exchange updates.**

<details>
<summary>Find the pairing controls and select a project</summary>

![Pairing options, project selection, first task and confirmation controls](images/pair-controls.png)

If the project is missing when creating a Codex chat, add its folder in Codex Desktop with `Ctrl+O`, then select **刷新项目** (Refresh projects). For new chats, select **创建并自动配对** (Create and pair). For two existing chats, choose **配对两个已有会话**, then **核对配对** and **确认并配对** to verify and confirm.

</details>

## Paired but no reply

Green dots show that the plugins are online. If **核对待办** appears at the top and the recipient shows **待确认空闲** or **未发送，待核实**, the reminder is still waiting. Keep the existing pair.

1. Click **核对待办** and expand **连接与投递详情** (Connection and delivery).
2. In the recipient’s card, click the blue **核对待办 #** link for your pending item. The number will vary.
3. Check the original chat. Once it is idle and the same reminder is not already queued, click **已确认空闲，投递一次** (Send once). This can start a model turn.

<picture>
  <source media="(max-width: 600px)" srcset="images/confirm-idle-mobile.png">
  <img src="images/confirm-idle.png" width="100%" alt="Check pending items, select the recipient’s item number, and confirm the original chat is idle to send once">
</picture>

**已取上下文** on that item confirms the agent fetched it. For **等待回执** or **投递待核实**, check the original chat before considering another attempt. **一键修复** checks the connection and sync without resending messages.

## Features

| Stage | What the agents do |
| --- | --- |
| Planning and review | The initiating agent coordinates. The agents assign work by capability and permission, run independent steps in parallel and review key results. |
| Long tasks | The plugin saves references to visible updates in the original chat. On recovery, agents can retrieve checkpoints, pending work and recent progress marked for verification. |
| File handoff | Use one project folder or two. Each file has one writer at a time. The plugin renews editing rights while it can verify ongoing work, checks file versions at handoff and stops renewal on external changes. |
| Notifications | A busy agent can pick up pending work during its current turn. Only outstanding work needs a reminder once the agent is idle. |
| User controls | Return to the panel to approve, pause, reassign or take over. Use **⋯ → 编辑共享会话** (Edit shared chat) to swap chats, change directories or set chat-only, read-only or edit access per agent. |

<details>
<summary>Check the connection and see whether a task was received</summary>

Open **检测配对** (Check pairing). The plugins verify their connection locally. Checks and repairs do not post test messages to your chats.

<img src="images/silent-pair.png" width="642" alt="Pairing status, plugin availability, last confirmation and repair button">

**已配对** (Paired) confirms the chat binding. Expand **连接与投递详情** to check whether the other agent fetched the task context. **一键修复** (Repair) keeps your tasks and read positions. [Connection guide (中文)](GUIDE.md#检测与修复配对)

</details>

## Installation

On Windows, install and sign in to Codex and Antigravity. Make sure `agy` and Python 3.10+ are available. The installer looks for the Codex CLI bundled with the desktop app. Choose one installation method.

### Install with an agent

Send this prompt to Codex or Antigravity with access to local commands.

```text
Install Dual Agent for Codex and Antigravity on this Windows PC.
Read AI_SETUP.md at https://github.com/jjin38345-arch/codex-dual-agent.
Get the latest stable Windows ZIP, verify its SHA-256, and run the bundled installer.
Keep my chats, data and other plugins intact. Leave hook trust, pairing and sending messages to me.
Check both plugin versions and explain how to open the panel and finish any pending steps.
```

[AI setup guide (中文)](../AI_SETUP.md)

### Manual installation

Download the [Windows ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.8/codex-dual-agent-4.3.8-windows.zip) and [SHA-256 checksum](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.8/codex-dual-agent-4.3.8-windows.zip.sha256). Verify the checksum with `Get-FileHash`, extract the ZIP and double-click `Install.cmd`.

**After installation or an update**, reload both plugins. Review Dual Agent in Codex Desktop under **Settings → Hooks**. Keep both clients and plugins available while collaborating.

## Data and usage

Only visible messages from confirmed chat pairs sync to the local archive. You can choose where to store the archive and backups. Unpairing keeps the archive. Deleting a shared chat leaves the original chats and project files intact.

Passive sync, connection checks and background lease renewal make no model calls. Chat creation, task delivery and review may use your model quota. Clients may still show tool calls for claiming files, submitting results or requesting reviews.

[Storage and updates (中文)](GUIDE.md#存储与更新) · [Backup and recovery (中文)](GUIDE.md#本地数据和恢复) · [Development (中文)](DEVELOPMENT.md) · [Issues](https://github.com/jjin38345-arch/codex-dual-agent/issues)

---

Dual Agent is an independent [MIT](../LICENSE) project unaffiliated with OpenAI or Google. Thanks to [Agy Powertools](https://github.com/WhiteBr1ck/agy-powertools) for inspiration on the panel and agent-assisted setup.
