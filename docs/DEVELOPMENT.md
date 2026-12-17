# 开发与验收

[首页](../README.md) · [使用指南](GUIDE.md) · [AI 安装说明](../AI_SETUP.md) · [发布流程](#发布)

## 结构

`core` 是共享的 Python 运行库。`ui` 存放无需编译的面板。`plugins` 包含两个宿主的清单模板及共用技能。`scripts/assemble.py` 绑定安装路径，并将本地 stdio MCP、生命周期钩子、技能和界面装入各自包。构建过程不从用户正在使用的插件目录取文件。

Antigravity 使用 [MCP Apps](https://antigravity.google/docs/mcp-apps/) 的 global 和 aux_pane 入口，配合同一插件的 [Sidecar](https://antigravity.google/docs/sidecars/) 向指定聊天发送通知。应用视图握手后通过同一 MCP 进程取回界面数据。`global` 在 Antigravity 左侧栏显示为 **协作中心**，点击即可进入。`aux_pane` 在聊天旁显示为 **共同会话**。配对后的原生聊天通过钩子和 MCP 发起任务，日常协作无需保持面板打开。

Codex 适配 [本地插件](https://developers.openai.com/plugins/build/plugins)、[Hooks](https://learn.chatgpt.com/docs/hooks)、[App Server](https://learn.chatgpt.com/docs/app-server) 和 [queue](https://learn.chatgpt.com/docs/developer-commands)。在 Codex CLI 0.177.1 上，构建器使用兼容的 `.codex-plugin/plugin.json` 与 `.mcp.json`，以便本地 stdio 服务能被实际发现。不要同时注册两套钩子。用户必须自行信任钩子。

## 接口与数据

配对管理由面板读取当前注册表和 v3 的配对元数据。取消配对须匹配房间、版本、双方聊天编号及确认状态，保留本地共享历史。旧记录删除单独使用插件的 state.json.lock 并校验记录摘要，仅删除 sessions 里的指定条目，保留 threads、其他条目及新版房间。两项操作都没有新增面向模型的工具。

共享会话管理只通过认证面板开放。spaceChange 处理名称、置顶、未读和归档状态，不添加面向模型的删除工具。deletePreview 记录会话标识、代次、序号和当前记录数量，deleteSpace 要求单独确认并校验预览标记。只清理插件已登记的会话子目录和允许的本地文件。拒绝路径重定向、硬链接和未知文件。系统占用造成部分清理时，在列表中保留重试入口。

会话显示设置保存在各自数据库的 `display` 元数据中。已有数据库缺少该键时使用默认值。归档撤回旧通知、租约和配对，不请求任何宿主会话修改。若回退旧插件，先核对归档状态，旧版没有归档管理入口。

<img src="images/drawer.png" width="320" alt="窄屏共享会话抽屉">

| 操作 | 作用 |
|---|---|
| room_pair | 查看状态、生成配对码、打开面板 |
| room_context | 读取并确认有效通知，恢复检查点或获取增量 |
| room_search | 按来源、任务、时间、关键词、版本、编号或证据引用查询 |
| room_send | 更新、定向提问、回复和复核请求 |
| room_task | 创建、状态、分工、接管、转交、取消、重新协商 |
| room_claim | 查看、领取、续约、释放和提交文件版本 |
| room_report | 独立意见、综合提案、执行进度、阻塞、交付、复核 |
| room_control | 状态、能力、决策、撤回和暂停 |

普通连接只注册上表中的 8 个工具。只有协商了 Apps 协议的宿主才额外注册 `room_center` 和仅应用可见的 `room_ui`。人类确认类动作经本机面板或受限视图执行。不要从聊天文本推定已获确认。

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

当前命令行入口为 `python -B -X utf8 -m core`。用 `--help` 查看命令，`doctor` 只执行新版插件诊断。旧版命令行脚本与单向派单接口已移除。旧配对数据仍可由用户决定是否导入。

## 4.3.7 投递与面板连接

- `relay.py` 在 Sidecar 内以聊天编号读取元数据，核对原聊天和已有项目绑定，显式传递宿主返回的项目。只对明确未发送的短暂读取故障进行有限重试。发送结果不明时等待原聊天取件或用户确认，避免重复唤醒。
- 当前会话有真实身份时，`room_context recover=true` 可以恢复本会话的上下文。未提供身份时由原聊天的工具钩子重新给出必要提示，旧凭据和任务修订不能用于写入。
- 面板授权采用 12 小时空闲期限。已认证的可见请求续期。MCP 内嵌视图通过协商过的宿主申请新视图，独立浏览器的过期授权不能自行恢复。断线不重放写入，消息重试保持请求编号。
- 隔离回归测试见 `tests/test_reliability.py`。运行时不记录命令行、环境变量、原始错误或用户文本到诊断字段。

## 4.3.6 长任务与静默进度

- `core/background.py` 仅处理已核验日志的新尾部。开始或领取会关联唯一执行步骤，恢复只重建关联。工作信号来自当前轮次的普通命令、编辑和可见进度。心跳、协作查询、历史导入及旧轮次不提供工作证据。
- 租约有效期 30 分钟。剩余不超过 10 分钟且近 15 分钟有执行证据时，后台复核当前会话、任务版本、权限、原件与可交接副本。哈希校验在写事务外进行，提交续期前再核对文件标识和授权。仅更新有效租约的到期时间。
- 最新可见进度只引用已归档的消息编号。阶段检查点和恢复摘要单独标记来源，不触发审批、投递、已读或验收。显式 `progress`、`renew` 接口保留。
- `python -B -X utf8 -m unittest tests.test_background` 使用隔离数据和模拟时钟回放长任务、停止、重复记录及文件冲突。

## 4.3.5 本机静默握手

- Codex MCP 完成初始化后，和 Antigravity 原生 Sidecar 分别通过现有本机服务的受验证接口参与校验。面板不能代任一端确认。每端独立核对有效配对索引和两端聊天编号。使用共享库位置、会话标识、配对代次和插件版本的摘要隔离不同连接。
- 两端各自应答一次性随机校验值。在同一个周期内收到两份匹配回执才确认双端通道。默认每 5 秒联系服务，15 秒轮换校验值，超过 27 秒未刷新则不再判为在线。状态仅存内存，不写入共享历史，不作为文件或任务授权。
- `pairLink` 仅向面板提供状态。插件心跳不修改忙闲、已读位置或通知回执。检测和修复不创建模型测试回合。仅有真实待办时才查询宿主忙闲，首次、间隔 6 秒、再间隔 12 秒，三次仍未知则在面板提供用户确认入口。检测到新的忙碌信号、通知已取走或配对已变更时不采用过时结果。

## 4.3.4 配对检测

- 面板的 `pairCheck` 只读核对登记表、两端聊天、日志分卷、Codex 项目钩子、Sidecar 心跳、上下文代次及通知回执。MCP 的 `room_pair status` 只返回本端状态，缺少可验证身份返回 `paired: null`。工具参数里的 session 不能授予访问权。
- `pairRepair` 要求当前面板确认和有效检测摘要。仅对活跃配对刷新归档与后续提示，不更新任务版本或上下文已读位置。没有改动数据库结构。
- `pairDeliver` 仅为用户确认空闲的既有未投递请求签发一次短时许可。按当前目标、代次和通知核对。队列变化、忙碌、未确认回执及过期许可均会阻止额外发送。

## 4.3.3 升级备份

- `backup-settings.json` 固定本机备份目录、库标识和保留数。默认位置为共享库下的 `backups`，共享库迁移不复制该目录。
- `dual-agent-v1/catalog.json` 保存文件到 SHA-256 对象的映射与完整性摘要。SQLite 使用在线备份和完整性检查。安装记录中的 `library.json` 绑定对应快照。旧版清单仍可从原目录恢复。
- 升级成功后按引用清理。先保留当前安装的回滚点，再按时间保留其他快照。删除对象前先提交缩减后的清单，未完成的删除可在下一次清理时继续。
- 只有面板可以请求更改位置和清理，需确认并带上最新预览凭据。升级期间互斥。暂存文件按本次安装清单核对，跳过外部改动和链接。

## 发布

1. 统一 `VERSION`、`core/__init__.py`、两份清单和 `ui/embed.js` 的版本。更新中英文首页的版本与下载链接、指南中的示例、[安装说明和下载链接](RELEASE.md)。在[更新记录](../CHANGELOG.md)中使用 `## 版本号`，在 `### 新增功能` 和 `### 问题修复` 下各写几条简短变化。每条说明一个用户能看到的变化。只有一类变化时省略另一栏。技术细节放在 `### 其他改进`。在 `scripts/release.py` 的白名单中登记新增文件。
2. 执行 `.\scripts\publish.ps1` 做本地演练。工具先运行测试，再检查清单、隐私标记、版本、语法、可解包性和哈希。脚本会提取当前版本的新增功能和问题修复，生成 `dist/RELEASE.md`。核对这份发布预览、图片、文档与 Git 暂存内容。
3. Windows ZIP 含可安装运行库，source ZIP 另含自动测试与开发发布工具。两个文件都有独立 SHA-256 校验文件。`Dual-Agent-AI-Install.txt` 来自 `docs/INSTALL_PROMPT.txt`，和首页、AI 安装说明、发布说明的可复制文本保持一致。更新器只接受项目仓库提供摘要的 Windows ZIP，或用户明确选定的本地可信发布包。
4. 仅在明确获准发布后，将审查过的提交和对应标签推送到目标仓库，再用 `.\scripts\publish.ps1 -Publish`。默认命令不会创建远程仓库、上传或发布。发布后检查正式标签指向、附件名称和 GitHub 的 SHA-256 摘要，再从公开链接下载并在隔离目录验证安装和回滚。

参考 [GitHub Releases API](https://docs.github.com/en/rest/releases/releases)。

## 目录建议

项目列表由对应客户端的项目清单与实际存在、可访问的本地目录共同决定。最近使用和配对历史只参与预填，不能恢复已移除的项目。刷新使用同一批目录数据更新两个下拉框和路径补全。提交前核实已有选择，避免误建已删除的目录。目录暂时离线时保留历史，下次可用后再判断。

## v4.2 创建和调度

- creation.py 将人类界面的创建请求写入插件 registry.db。两端工作线程使用事务领取各自的操作。先验证已有聊天，每一步拿到原生 ID 就立即保存。未确认的请求保留进度，禁止无条件重发。完成后只保留幂等键与配对回执。
- native.py 先通过安装版本的实验性 project/list 和 project/read 验证项目。新建 Codex 聊天前必须匹配已有项目。缺少项目时等待用户在桌面客户端添加目录，禁止自动降级到未分组聊天。thread/start 携带已核实的 projectId。桌面客户端使用另一套本地 ID，不能直接传给项目接口。Codex App Server 继续使用最小 turn/start、thread/name/set 和新连接的 thread/read、thread/list。Antigravity 由宿主 Sidecar 使用 agentapi new-conversation、get-conversation-metadata。项目注册使用 agy --new-project 和空输入流，重新读取项目目录映射。任何接口都不代替用户授予权限。
- intent.py 仅接收新的原生提交和面板输入。agenda.py 以主任务和一组子任务表示有向无环图。依赖引用步骤 key，落库后使用不可复用的任务 ID。task 的 spec 保存能力、交接、评审和版本证据，原有手工任务保持兼容。
- room_task 新增 collaborate、decompose、recover。room_control profile 上报工具、环境、技能和负载。room_report 的 assess 必须早于 accept 或 rework。模型在执行阶段先读 room_context.next，处理本人可执行步骤。同一轮内的连续步骤不产生自我通知。
- 回滚使用安装器上次的完整插件备份，数据目录保持当前值。回滚前暂停未完成任务，保留新版本数据。旧版本不具备新建队列和任务图调度能力，重新安装新版后再恢复。
- 开发验收使用临时目录、合成原生 ID 与宿主替身。安装验证使用 scripts/deploy.py install --lab 和对应的 uninstall --lab。严格校验与打包命令为 python -B -X utf8 scripts/release.py。真实测试必须使用用户指定的专用会话和明确调用预算。

## 4.3.2 工具与上下文

- `core/mcp.py` 只声明双向协作工具。旧开关和旧请求不再生效。内嵌视图按宿主能力协商。
- `room_context` 的正文按任务负载、复核、续读与恢复动态裁剪。保留原来的游标、未展示内容的偏移、权限及独立验收。预算是本地估算值，不等于整次模型请求的计费量。
- 已安装相同主次版本且数据库结构相同时，可用 `python -B -X utf8 scripts/deploy.py install --plugin-only` 备份并切换本插件，跳过历史补录。若有活动租约、待投递消息或未完成的编辑则停止。进行中的任务须先在共享面板暂停会话，单凭宿主空闲或租约超时不能替代暂停。普通更新与迁移仍在任务完成后进行。
- 用 `python -B -m unittest tests.test_lean` 验证工具清单、旧请求拒绝、命令行诊断、通知去重、历史续读和预算。

## 4.3 兼容与恢复

- 面板独占 editGet、editPreview、editSave、editCancel。预览返回配置校验值，保存需带原始版本、预览摘要、请求号和用户确认。替换配对先通过已有创建任务验证两端，新数据库在索引之外初始化。切换日志支持恢复意外退出。删除只复用已有插件目录校验逻辑。
- 归档支持按聊天编号验证原始分卷与带附加编号的分卷。已配对会话中的历史补录不发提醒。普通增量通过 room_context 返回 nextPage、remaining、notices 和 continuations，room_send 可用 replyTo 指明原问题。短提醒不携带正文或授权。
- room_claim 兼容原单件接口。批量调用传 action=batch 和 items，可使用 operation 统一给出操作。每项含相对路径和必要的动作参数，回执按输入顺序返回 ok、结果或冲突原因。单批 1 至 100 项，独立请求号可安全重试。reconcile 只记录已核实的路径变化。
- 版本切换分别保留插件程序和共享库快照。升级只向现有 SQLite 结构增加私有元数据及编辑日志。回滚前先确认没有正在执行的协作，解除待应用的草稿。用 uninstall --restore-library 回退插件并启用恢复副本。保留原路径和升级后的数据，回滚后重新检查权限与插件加载状态。
- 测试只使用合成任务和独立配置。主发布脚本运行离线测试、清单校验、隐私扫描和可复现打包。
