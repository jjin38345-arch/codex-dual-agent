# 用 AI 安装 Dual Agent

[返回首页](README.md) · [正式版下载](https://github.com/jjin38345-arch/codex-dual-agent/releases/latest) · [图文指南](docs/GUIDE.md)

把这一段发送给能在 **本机 Windows** 执行命令的助手。安装只需一端运行一次。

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

已下载发行包时，可以在请求中补充 ZIP 和校验文件的位置。只想检查当前安装时，要求助手仅执行下方的[验证步骤](#验证结果)。

## 安装前检查

1. 只处理 `jjin38345-arch/codex-dual-agent`。安装目标是当前用户的两个插件。检查两个桌面客户端是否已安装，在用户本人登录的环境中运行。
2. 在 PowerShell 中确认以下命令成功。安装器会自动查找桌面端附带的 Codex，无需先把 `codex` 加入 PATH。缺少客户端或依赖时，指出缺少的项目，保留现有配置。安装器使用 Python 标准库，会单独创建虚拟环境。
3. 如果已经装好目标版本，只做验证。已有更新版本时保留新版。升级前只读检查配对、任务、租约、待发消息、编辑和创建进度，沿用现有存储位置。存在在途工作时先交付安装包，不自行暂停或重发。

```powershell
agy --version
python -B -X utf8 -c "import sys, sqlite3, venv; assert sys.version_info >= (3, 10); sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE docs USING fts5(body)'); print(sys.version.split()[0], sqlite3.sqlite_version)"
```

## 获取安装包

- **从 GitHub 安装**　从[最新正式版](https://github.com/jjin38345-arch/codex-dual-agent/releases/latest)或 [Releases API](https://api.github.com/repos/jjin38345-arch/codex-dual-agent/releases/latest) 确认正式标签 `vX.Y.Z`。取同一版本的 `codex-dual-agent-X.Y.Z-windows.zip` 和 `.zip.sha256`。不要选 GitHub 自动生成的源码压缩包。
- **使用本地包**　使用用户指定的 Windows ZIP 和可信摘要。已有解压目录时，仍要核实来源和版本。若不能确认内容，重新从已校验的压缩包解压。
- **核对文件**　按[校验下载](docs/GUIDE.md#校验下载)计算 SHA-256。与校验文件及发布 API 中可用的 `digest` 对照。来源或校验不符就停止。解压到独立的新目录，避免覆盖旧文件。
- **核对版本**　进入包含 `Install.cmd` 的目录。`VERSION` 和 `plugins/codex/plugin.json`、`plugins/antigravity/plugin.json` 中的版本应与标签去掉 `v` 后相同，两个清单的 `name` 均应为 `codex-dual-agent`。核对本包中的 `AI_SETUP.md` 适用于当前版本。

## 安装两个插件

在解压后的项目根目录执行一次，检查退出码和返回的版本。双击 `Install.cmd` 或执行 `.\install.ps1` 也会调用这个安装器，任选其一即可。

```powershell
python -B -X utf8 scripts/deploy.py install
```

首次安装时，只有用户指定了位置才追加 `--data "E:\MySharedRooms"`。示例中的文件夹必须独立于项目和源码。升级后要移动历史，使用 **设置 → 本地存储 → 更改位置**。

安装器注册 Codex 本地插件和 Antigravity 插件及 Sidecar。默认运行环境、安装记录和插件程序备份保存在 `%USERPROFILE%\.codex-dual-agent`。共享库快照默认保存在共享库下的 backups 目录，可在「设置 → 本地存储」更改。记录返回的备份位置和共享库位置，避免把本机路径或记录发到公开渠道。

### 保留已暂停的进度

如果本机由随包安装器管理，旧版为 v4.3.7、v4.3.8 或兼容的 v4.4.x，且用户已暂停所有未完成的协作并确认原生操作已停止，可使用下面的命令替代普通安装。该路径在切换前检查共享库结构，备份程序和共享库，跳过升级时的历史补录。不要修改 installed.json、版本文件、任务状态或信任设置来绕过检查。

```powershell
python -B -X utf8 scripts/deploy.py install --plugin-only
```

保留暂停状态。重新加载后，由用户确认何时恢复。若存在未核实的投递、文件占用、待应用编辑或安装文件被手动修改，先处理具体阻塞项。

## 验证结果

打开已有共享会话的「检测配对」查看插件在线状态。无需主动发送测试消息或检查口令。待机时模型上下文可以显示“按需获取”。心跳仅核对插件通道，不能据此宣称模型已收到具体任务。

在同一目录执行以下命令。安装后若宿主尚未加载，先说明哪些检查等待重载。

```powershell
python -B -X utf8 -m core doctor
python -B -X utf8 scripts/verify_host.py
```

| 检查项 | 如何判断 |
| --- | --- |
| 安装版本 | `doctor` 的 `codexInstalled` 为真，`agyVersion` 与目标版本一致。`verify_host.py` 返回的 `version` 也应匹配 |
| Codex | `enabled` 为真，`mcp` 含 `dual_room`。v4.4.1 应识别 8 个钩子和 8 个核心协作工具。支持内嵌面板的宿主可另列出界面入口。请用户自行在桌面端「设置 → 钩子」或终端版 `/hooks` 审阅 `codex-dual-agent@dual-agent-local` |
| Antigravity | `sidecarConfigured` 表示已配置。`sidecarOnline`、`agentapi` 表示当前连接情况。未就绪时提示用户重新加载插件，检查 **配对与权限 → 连接诊断** |
| 面板 | 提示用户直接点击 Antigravity 左侧栏的 **协作中心**。备用入口为随包的 `Open-Panel.cmd` |

`doctor` 的 `zstd` 指示本地压缩分卷解码能力。`unavailable` 时保留原历史，检查宿主回读和同步提示。不擅自安装外部工具。

分别汇报安装、加载和连接结果。说明用户可在 **协作中心 → 新建共享会话** 配对并填写首个任务，后续可直接在任一已配对聊天中要求双方协作。没有成功回执就不宣称已经实测双向投递。用户未指定测试聊天时，不创建或配对会话，不发送待命或测试消息。

## 权限和恢复

- 不改客户端程序、原生聊天记录、全局规则或其他插件。不自动授予钩子信任，不强制退出客户端。
- 安装出错时保留错误摘要，核对安装器是否已经回滚。不要在失败后盲目再次卸载，以免回退到更早的版本。
- 用户明确要求回退时，从同版本的解压目录执行 `python -B -X utf8 scripts/deploy.py uninstall`。这会撤回**最近一次安装**，保留共享库。随后重新加载插件并复查。
