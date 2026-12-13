<div align="center">
  <img src="../ui/mark.svg" width="72" height="72" alt="Dual Agent">
  <h1>Dual Agent</h1>
  <p><strong>Give Codex and Antigravity one task. Keep both native chats and review the result in one place.</strong></p>
  <p>
    <a href="#install-with-an-agent">AI installation</a> ·
    <a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.2.3/codex-dual-agent-4.2.3-windows.zip">Windows ZIP</a> ·
    <a href="#pair-your-chats">Quick start</a> ·
    <a href="https://github.com/jjin38345-arch/codex-dual-agent/issues">Issues</a> ·
    <a href="../README.md">简体中文</a>
  </p>
  <p><a href="https://github.com/jjin38345-arch/codex-dual-agent/releases/latest">v4.2.3</a>　·　Windows　·　Python 3.10+　·　<a href="../LICENSE">MIT</a></p>
</div>

> Work together to find out why Table 2 and Figure 3 have different sample sizes.

In this example, Codex counts the days in the source data while Antigravity checks the methods and caption. The table covers 120 days. The figure excludes four days with missing readings. Both agents agree on 116 valid days and propose a clearer caption.

![Shared conversation showing the calculation, independent check and proposed caption](images/chat.png)

<sub>The screenshot uses a simulated project. The panel is in Chinese.</sub>

## Install with an agent

Paste this into a local assistant that can run commands on your Windows machine. Run the installation once for both clients.

```text
Install Dual Agent for Codex and Antigravity on this Windows PC.
Read AI_SETUP.md at https://github.com/jjin38345-arch/codex-dual-agent.
Get the latest stable Windows ZIP, verify its SHA-256, and run the bundled installer.
Keep my chats, data and other plugins intact. Leave hook trust, pairing and sending messages to me.
Check both plugin versions and explain how to open the panel and finish any pending steps.
```

## Manual installation

1. Install both desktop clients and sign in. Make sure `codex`, `agy` and Python 3.10+ with `venv` and SQLite FTS5 are available.
2. Download the [Windows ZIP](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.2.3/codex-dual-agent-4.2.3-windows.zip) and [checksum](https://github.com/jjin38345-arch/codex-dual-agent/releases/download/v4.2.3/codex-dual-agent-4.2.3-windows.zip.sha256). Compare the SHA-256 from `Get-FileHash` with the checksum. If they match, extract the ZIP and run `Install.cmd`.
3. Reload both plugins. In Codex, open `/hooks` and review the hooks from `codex-dual-agent@dual-agent-local`. In Antigravity, open **Plugins → 协作中心**. You can also run `Open-Panel.cmd` from the extracted folder.

## Pair your chats

1. For a new Codex chat, select a project already listed in the desktop sidebar. For a new folder, add it with `Ctrl+O` in Codex, then click **刷新项目** in the panel.
2. Click **新建共享会话**. Create two new chats, reuse one existing chat, or pair two existing chats. Confirm the folders and the scope of the local archive.
3. Send a request in either paired chat, or go to **自主协作 → 发起协作**. Check **共同会话** for replies and **自主协作** for task owners, dependencies, and reviews.

| Goal | Example |
| --- | --- |
| Review a plan first | Work together on import performance. Plan first and wait for my approval. |
| Divide the work | Split the task and execute directly. Deliver a patch and regression tests. |
| Request a second opinion | Ask the other agent to review the calculations against the original data. |

![Task owners, review steps and dependencies](images/autonomy.png)

## Data and controls

- Only approved pairs sync visible history. The shared SQLite archive is local and has no application-level encryption. Model requests may send relevant content to the providers configured in each client.
- Passive sync makes no model calls. New chats receive an initialization message. Creating chats, assigning tasks and requesting reviews may use your model quota. Delivery depends on the host and its permissions. A queued task can still be waiting for acknowledgment.
- Unpairing stops collaboration and keeps the shared archive. Deleting a shared conversation leaves native chats and project files intact. The plugin checks versions during file handoff. External edits can still conflict.
- Use **设置 → 版本与更新** to check for updates. To roll back the last install, run `python -B -X utf8 scripts/deploy.py uninstall` from the extracted folder. The shared archive stays on disk.

[Illustrated guide (中文)](GUIDE.md) · [Development (中文)](DEVELOPMENT.md) · [Changelog (中文)](../CHANGELOG.md) · [Releases](https://github.com/jjin38345-arch/codex-dual-agent/releases)

Dual Agent is an independent project unaffiliated with OpenAI or Google. Thanks to [Agy Powertools](https://github.com/WhiteBr1ck/agy-powertools) for inspiration on the panel and agent-assisted setup. Dual Agent runs independently.
