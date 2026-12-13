# 开发与验收

## 结构

`core` 是共享的 Python 运行库。`ui` 存放无需编译的面板。`plugins` 包含两个宿主的清单模板及共用技能。`scripts/assemble.py` 绑定安装路径，并将本地 stdio MCP、生命周期钩子、技能和界面装入各自包。构建过程不从用户正在使用的插件目录取文件。

Antigravity 使用 [MCP Apps](https://antigravity.google/docs/mcp-apps/) 的 global 和 aux_pane 入口，配合同一插件的 [Sidecar](https://antigravity.google/docs/sidecars/) 向指定聊天发送通知。应用视图握手后通过同一 MCP 进程取回界面数据。官方侧边栏插件菜单和聊天面板是两种不同入口。宿主没有承诺为每个插件创建单独固定的左栏按钮。

Codex 适配 [本地插件](https://developers.openai.com/plugins/build/plugins)、[Hooks](https://learn.chatgpt.com/docs/hooks)、[App Server](https://learn.chatgpt.com/docs/app-server) 和 [queue](https://learn.chatgpt.com/docs/developer-commands)。在 Codex CLI 0.177.1 上，构建器使用兼容的 `.codex-plugin/plugin.json` 与 `.mcp.json`，以便本地 stdio 服务能被实际发现。不要同时注册两套钩子。用户必须自行信任钩子。

## 接口与数据

配对管理由面板读取当前注册表和 v3 的配对元数据。取消配对须匹配房间、版本、双方聊天编号及确认状态，保留本地共享历史。旧记录删除单独使用插件的 state.json.lock 并校验记录摘要，仅删除 sessions 里的指定条目，保留 threads、其他条目及新版房间。两项操作都没有新增面向模型的工具。

共享会话管理只通过认证面板开放。spaceChange 处理名称、置顶、未读和归档状态，不添加面向模型的删除工具。deletePreview 记录会话标识、代次、序号和当前记录数量，deleteSpace 要求单独确认并校验预览标记。只清理插件已登记的会话子目录和允许的本地文件。拒绝路径重定向、硬链接和未知文件。系统占用造成部分清理时，在列表中保留重试入口。

新显示属性存储在单间数据库的 display 元数据中。已有数据库缺少该键时使用默认值。归档撤回旧通知、租约和配对，不请求任何宿主会话修改。若回退旧插件，先核对归档状态，旧版没有归档管理入口。

<img src="images/drawer.png" width="320" alt="窄屏共享会话抽屉">

| 操作 | 作用 |
|---|---|
| room_pair | 查看状态、生成配对码、打开面板 |
| room_context | 消费指定有效通知，恢复检查点或获取增量 |
| room_search | 按来源、任务、时间、关键词、版本、编号或证据引用查询 |
| room_send | 更新、定向提问、回复和复核请求 |
| room_task | 创建、状态、分工、接管、转交、取消、重新协商 |
| room_claim | 查看、领取、续约、释放和提交文件版本 |
| room_report | 独立意见、综合提案、执行进度、阻塞、交付、复核 |
| room_control | 状态、能力、决策、撤回和暂停 |

普通连接还保留 8 个 `codex_*` 名称。只有协商了 Apps 协议的宿主才额外注册 `room_center` 和仅应用可见的 `room_ui`。人类确认类动作经本机面板或受限视图执行。不要从聊天文本推定已获确认。

每个房间绑定两个唯一会话。钩子仅向匹配的当前会话提供房间地址。新任务通知仅含不可预测的编号。变更时核对 epoch 和任务 rev，同一次重试带相同 requestId。暂停、转交和范围变化让旧通知过期。已排队且未收到回执的任务不会自动再投。投递协议不承诺网络或宿主的严格一次执行。

SQLite 使用 WAL。每个来源消息保持独立序号和修订版本，原始记录与待发队列分开。Codex 首次读取尝试分页 App Server，再用选定线程的本地日志增量校对。Antigravity 只导入 USER_INPUT 与 PLANNER_RESPONSE 的可见正文。大工具输出仅索引已知会话目录中的文件证据。系统事件最多用于识别已存在的通知编号。

文件锁定覆盖配对工作区内的相对路径。编辑钩子只覆盖宿主提供具体路径的工具，不能把插件当成操作系统沙箱。上传本机归档前请自行确认数据适合公开。示例窄屏采用合成记录。

<img src="images/small.png" width="330" alt="窄屏协作中心">

## 本地命令

```powershell
python -B -X utf8 -m unittest discover -v
python -B -X utf8 -m core doctor
python -B -X utf8 -m core --help
python -B -X utf8 scripts/deploy.py install --lab "$env:TEMP\DualAgentLab"
python -B -X utf8 scripts/deploy.py uninstall --lab "$env:TEMP\DualAgentLab"
python -B -X utf8 scripts/verify_host.py
```

实验安装将 Codex 注册写入隔离目录，并使用真实的 Antigravity CLI 验证清单。`verify_host.py --mcp` 会请求宿主列举工具，可能激活其他 MCP 服务，只在已了解当前环境时使用。

`scripts/check_pair.py` 只能用于用户明确选定的已有测试聊天。传入 `--codex`、`--agy` 与 `--confirm` 可建立仅限会话的本地测试空间。只有额外指定 `--send both` 才请求两个客户端回复，首次每端各一条，默认不重发。不要用科研工作聊天做冒烟测试。

v3 CLI 入口在 `skills/codex-dual-agent/scripts/codex_bridge.py`，保留 doctor、probe、session、guard、sync、dispatch、watch、peek。使用当前房间与白名单。绑定和解绑由面板核对，旧派单映射到 v4 任务，旧回执保留在原目录。兼容参数不会绕过新版保护，例如同步始终保留备份，旧 force 不能重复派单。guard 的清单按指定名称映射到私有目录。

## 发布

1. 在 `VERSION`、`core/__init__.py`、两份清单、`ui/embed.js` 与更新日志对齐新版本。对照源文件白名单检查新增内容。
2. 执行 `.\scripts\publish.ps1` 做本地演练。工具先运行测试，再检查清单、隐私标记、版本、语法、可解包性和哈希。人工检查图片、文档与 Git 暂存内容。
3. Windows ZIP 含可安装运行库，source ZIP 另含自动测试与开发发布工具。两个文件都有独立 SHA-256 校验文件。更新器只接受项目仓库提供摘要的 Windows ZIP，或用户明确选定的本地可信发布包。
4. 仅在明确获准发布后，将审查过的提交和对应标签推送到目标仓库，再用 `.\scripts\publish.ps1 -Publish`。默认命令不会创建远程仓库、上传或发布。

参考 [GitHub Releases API](https://docs.github.com/en/rest/releases/releases)。
