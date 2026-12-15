<div align="center">
  <img src="../ui/mark.svg" width="64" height="64" alt="Dual Agent">
  <h1>Dual Agent</h1>
  <p><strong>Two-way collaboration for Codex and Antigravity</strong></p>
  <p>Pair two chats once. Ask both agents to work together from either native chat.</p>
  <p>
    <a href="#how-it-works">How it works</a> ·
    <a href="#features">Features</a> ·
    <a href="#install-with-an-agent">AI installation</a> ·
    <a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.5/codex-dual-agent-4.3.5-windows.zip">Windows ZIP</a> ·
    <a href="GUIDE.md">Guide (中文)</a> ·
    <a href="../README.md">简体中文</a>
  </p>
</div>

<picture>
  <source media="(max-width: 600px)" srcset="images/workflow-mobile-en.png">
  <img src="images/workflow-en.png" width="100%" alt="Pair the chats in the Antigravity sidebar, give instructions from either chat, and receive one reviewed result">
</picture>

## How it works

1. **Open the panel.** Click **协作中心** (Collaboration Center) directly in the Antigravity left sidebar. Select **新建共享会话** (New shared chat).
2. **Set up the shared task.** Choose a project, name the shared chat and enter the optional first task. Review the sharing scope and select **创建并自动配对** (Create and pair).
3. **Continue in either native chat.** Once you see **已配对** (Paired), you can close the panel. If you entered a task, it starts automatically. Otherwise, describe the goal and ask both agents to collaborate in either paired chat. Follow up and receive the result there.

**You can leave the panel closed.** The agents relay updates to each other. Ordinary questions stay with the agent you address.

<details>
<summary>See the pairing controls in the Chinese interface</summary>

![Pairing options, project selection, first task and confirmation controls](images/pair-controls.png)

If your project is missing, add its folder in Codex Desktop with `Ctrl+O` and click **刷新项目** (Refresh projects) in the panel. To keep both existing chats, select **配对两个已有会话** and confirm the pair.

</details>

## Features

- **Two-way delegation.** The initiating agent coordinates the work. Both agents can split tasks by capability, run independent steps in parallel and review each other’s work. The lead delivers the result.
- **Shared context.** The plugin syncs visible history, decisions and progress for paired chats. Agents can retrieve updates and checkpoints as needed.
- **File handoff.** Use one project directory or two. The plugin checks ownership and file versions during handoff to catch conflicts.
- **Edit a pair.** Use the shared chat menu to switch chats, edit directories, or set chat-only, read-only and edit permissions separately. When replacing chats, choose whether to archive or delete the old shared record.
- **Quiet delivery.** Each agent can check incoming work in its current turn. Only outstanding work needs a notification after the agent becomes idle.
- **User controls.** Open the panel whenever you want to inspect progress, approve a plan, pause, reassign or take over.

## Installation

For a local release bundle, verify its adjacent checksum and run `Install.cmd` after extraction. Versioned GitHub links become available at publication.

On Windows, install and sign in to Codex and Antigravity. Make sure `codex`, `agy` and Python 3.10+ are available.

### Install with an agent

Send this once to either agent with permission to run local commands.

```text
Install Dual Agent for Codex and Antigravity on this Windows PC.
Read AI_SETUP.md at https://github.com/jjin38345-arch/codex-dual-agent.
Get the latest stable Windows ZIP, verify its SHA-256, and run the bundled installer.
Keep my chats, data and other plugins intact. Leave hook trust, pairing and sending messages to me.
Check both plugin versions and explain how to open the panel and finish any pending steps.
```

### Manual installation

Download the [Windows ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.5/codex-dual-agent-4.3.5-windows.zip) and [checksum](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.3.5/codex-dual-agent-4.3.5-windows.zip.sha256). Check the SHA-256 with `Get-FileHash`, extract the verified ZIP and double-click `Install.cmd`.

After either installation method, reload both plugins and review the plugin under **Settings → Hooks** in the Codex desktop app. The terminal client uses `/hooks`. Keep both clients and plugins available. Open **协作中心** in the Antigravity sidebar.

The paired plugins check their connection locally. Checking or repairing the connection does not post test messages to native chats. A plugin heartbeat and a model reading a task have separate indicators.

## Data and usage

Only confirmed chat pairs sync to the local archive. Passive sync makes no model calls. Chat creation, task delivery and review may use your quota and send relevant content to the configured model providers. Unpairing keeps the archive. Deleting a shared chat leaves native chats and project files intact.

[Storage and updates (中文)](GUIDE.md#存储与更新) · [Troubleshooting (中文)](GUIDE.md#本地数据和恢复) · [Development (中文)](DEVELOPMENT.md) · [Changelog (中文)](../CHANGELOG.md) · [Issues](https://github.com/jjin38345-arch/codex-dual-agent/issues)

---

Dual Agent is an independent [MIT](../LICENSE) project unaffiliated with OpenAI or Google. Thanks to [Agy Powertools](https://github.com/WhiteBr1ck/agy-powertools) for inspiration on the panel and agent-assisted setup.
