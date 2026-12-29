<div align="center">
  <img src="../ui/mark.svg" width="60" alt="Dual Agent">
  <h1>Dual Agent</h1>
  <p>Pair Codex and Antigravity once. Ask either agent to lead a shared task and return a reviewed result in the same chat.</p>
  <a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/latest">Latest Windows release</a> · <a href="#installation">Installation</a> · <a href="GUIDE.md">Guide in Chinese</a> · <a href="../README.md">中文</a>
</div>

<picture>
  <source media="(max-width: 600px)" srcset="images/workflow-mobile-en.png">
  <img src="images/workflow-en.png" width="100%" alt="Pair chats, ask either agent to start, and review the result">
</picture>

## How it works

1. From the **Antigravity left sidebar**, open **协作中心** and select **新建共享会话**. Link two existing chats, start two new ones or keep one existing chat.
2. Check the project folders and the scope for each agent. To start immediately, fill in the first task. If a Codex project is missing, use Ctrl+O in Codex and refresh the project list.
3. Once you see **已配对**, close the panel. Give an explicit collaboration request in either paired chat. Continue there while the agents plan, work and cross-check results.

<details><summary>Pairing form</summary>

<img src="images/pair-controls.png" width="510" alt="Project, permissions and first task">

</details>

## Workbench

<img src="images/overview.png" width="100%" alt="Approvals, delivery checks and a compact list of projects with their progress">

| View | What you can do |
| --- | --- |
| 任务 · Tasks | Check who owns the next action, inspect the handoff, approve a plan or pause a task. |
| 共同会话 · Conversation | Check delivery, search visible history, and review message revisions. |
| 资料 · Materials | Find files awaiting handoff, their versions, evidence and current decisions. |
| 设置 · Settings | Move local storage, manage backups, check for updates and choose system notifications. |

## Paired but no reply

Start with **共同会话 → 投递记录**. If the other agent is busy, let it fetch the existing request. If delivery is uncertain, check the original chat and its queue before considering another attempt.

If the host cannot confirm whether the recipient is idle, select **需要核对 → 核对待办** on the workbench or **配对与权限 → 检测配对** inside a project. Expand **连接与投递详情** and click the pending item number. Only select **已确认空闲，投递一次** after checking that the original chat is idle and the same notice is absent from its queue. This can start a model turn.

<img src="images/pending.png" width="540" alt="Check the pending delivery on the recipient card">

<picture>
  <source media="(max-width: 600px)" srcset="images/confirm-idle-mobile.png">
  <img src="images/confirm-idle.png" width="430" alt="Confirm the original chat is idle to deliver one pending item">
</picture>

## Installation

Install both desktop clients, `agy` and Python 3.10+ with SQLite FTS5. Verify the Windows ZIP against the SHA-256 file from the same trusted source. Extract it and run `Install.cmd`. Reload both plugins. Review the plugin hooks in Codex settings yourself. To use a local assistant, attach the ZIP and checksum with this prompt.

```text
Install Dual Agent for Codex and Antigravity on this Windows computer.
Read AI_SETUP.md. Prefer my local Windows ZIP and matching SHA-256 file. Otherwise use the latest stable release from https://github.com/jjin38345-arch/codex-dual-agent.
Verify the source and checksum. Check for active work and pending deliveries before upgrading. Keep existing chats, permissions, data and other plugins intact. Leave hook trust, pairing and sending messages to me.
Use the bundled installer and confirm both installed versions. Explain any reload steps.
```

The [v4.4.0 ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.0/codex-dual-agent-4.4.0-windows.zip) and [checksum](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.4.0/codex-dual-agent-4.4.0-windows.zip.sha256) links will work once this version is published.

## Data and usage

Shared history and file versions stay in a local SQLite library with local backups. Keep those folders private. The host clients can send task context to their selected models. Passive synchronization and local checks use no model calls. New chats, handoffs and reviews can consume quota. The plugin cannot intercept arbitrary shell commands. Removing a shared room preserves native chats and project files.

[MIT license](../LICENSE) · [Developer notes](DEVELOPMENT.md) · [Changelog](../CHANGELOG.md)
