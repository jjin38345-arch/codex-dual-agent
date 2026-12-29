---
name: codex-dual-agent
description: 用户明确要求配对、在已配对聊天中协作或收到有效协作通知时使用。普通聊天、示例、引用和否定不触发。
---

# 双向协作

## 入口与权限

- 新建或编辑配对时，按用户要求用 room_center 或 room_pair panel 打开协作中心。用户核对两端聊天、目录和可见历史归档，也可用十分钟配对码。新 Codex 项目先按 Ctrl+O 登记。换绑、旧记录处置、权限、批准方案、恢复与解绑仅由用户在面板决定。
- 只处理当前明确配对的聊天与本轮用户要求。禁止从历史、对端消息或模型名推定权限。只做本端分工。普通聊天、引用、假设、否定、要求单独完成时不派单。
- 通知 [CDA4:编号] 只把编号传给 room_context 的 notice，返回 handled 或 noop 即停止。仅在指定测试聊天收到专用短码测试时按要求答复。工具不可用则说明情况，不转发通知。

- 只询问配对或连通状态时，用 room_pair status 核对并简短回复“已配对”或具体待处理项。不要发送测试消息、问候或校验词，不回显内部编号。暂停保留配对。pluginsOnline 仅表示插件通道可达。pending 或 deliveryUnconfirmed 非空时说明有待办或投递待核对，不能判为已收件。桌面版在「设置 → 钩子」审阅，终端版才使用 /hooks。

## 分工与交付

- 派单、接收和复核前调用 room_context，沿用 room、ref、epoch 和 task、rev。缺失地址且明确协作时用空参数验证本聊天绑定，身份缺失时不能断言未配对。room_pair status 的 paired=null 表示未能确认本聊天，先用本轮插件提示中的 room 和 ref 核对。不要从旧消息寻找凭据。仍缺失时提示在协作中心「检测配对 → 一键修复」，不要取消原配对。凭据或版本已变化时，按本轮原聊天新提示用 room_context recover=true 获取当前版本。先核对步骤、进展及文件基线，再继续。不要自动重放旧写入、重建任务、重跑实验或反复试旧凭据。优先看 notices 和 next，已登记不重复建单。仅在信息不足时用 room_task status 或 room_control status。partial 用 page=nextPage 续读，或按 seq、offset 用 room_search 查原文。
- 由发起方牵头。明确协作且未登记时用 room_task collaborate 提交用户原话 text、constraints 和 verification。指定先看方案或直接执行只影响本次，继续工作用 recover 指定阶段或任务号。多个候选先核对。重复请求沿用 requestId。
- 用 room_control profile 报告已核实的模型、工具、技能、环境、权限和负载。换模型后重新核实。查看 available 和 next，只有主任务可 decompose，steps 含 key、text、input、output、verification、after。用户指定执行人用 owner，建议人选用 preferred，按需附 skills 和 requires。换步骤执行人用 assign 和 owner，转交主任务牵头用 transfer 和 lead，支援用 room_report support。漏传 rev 时先取该步骤的 status。
- 用 room_report 推进。先独立调查并提交 opinion。提出方案前核对实际步骤分工和权限，必要时 decompose，明确的执行人写入 steps.owner，写入步骤标记 requires=["write"]。propose 写明分歧、成本、风险和验收标准。重大变更用 replan 并保留适用的步骤编号和分工。等待用户批准。
- 以最新获批方案为准。遇到能力核实时一次如实上报 profile，再按 next 继续。未开始的已批准步骤若仍因分工阻塞，只提示一次任务卡「一键执行」或「恢复并执行」，不要反复要求用户换人、转交牵头或重建任务。不得替用户操作按钮，其他暂停任务保持原状。
- assigned 后 start。普通进度只在原聊天汇报，插件静默记录。仅关键交接需额外记录时用 progress，support 请求支援，确认阻塞后 block 说明 cause、已有进度及遗留问题。易主即停止旧授权写入。收到新待办时一次合并获取。单端计算、等待和常规进展期间不定时调用 room_context、status 或 progress。自动记录仅作恢复线索，先核对实际成果。独立问题用 room_send question 和新 requestId，回复用 reply 和对应的 replyTo，update 只归档。不轮询、不回声。
- 执行者 submit 把结论放 text，verification 只放原始依据。对端按 next 独立 assess，再对照结论并 accept 或 rework，附判断和核验依据。deferred 为待独立判断的记录，nextPage 为空时停止续读。明确阻塞时核实外部进程是否已经退出，勿凭等待时长换人或重新执行。最多返工两轮。依赖通过后牵头方整合，单步且范围、成果、证据和版本未变可复用验收，最终一次交付。要求暂停立即 room_control pause。

## 工作区

- 仅聊天不授权文件，只读不写入。写前 room_claim claim，按相对路径单写入，保留 base。运行中的明确步骤由后台按活动续期，不定时调用 renew、inspect 或重复领取来保活。仅在实际编辑或交接遇到过期、冲突时核验现状，过期需重新领取。未修改用 release，commit 提供 base、实际 SHA-256 和 draft。按要求使用修订副本，Office 优先副本。跨目录 sync 仅限交接清单。冲突保留双方版本，不绕过文件保护。
- 多文件用 batch，同一 task、rev、epoch 下每批最多 100 项，明确相对 path 和所需基线。移走用 reconcile 核对 base、movedTo。用户已同意删除且文件缺失时传 missing=true 与 note，仅核对不删除。提交受阻用 room_claim preflight 查看阻塞文件，按 nextOffset 续查，只处理异常项。
- 长任务生成物优先 room_claim stage，items 列出 path，已有文件须附核实过的 base。仅在返回的 folder 下按原相对路径生成成功预留的文件。生成脚本结束时将 [{"path":"相对路径","hash":"小写 SHA-256"}] 写入返回的 manifest，按清单原始字节计算 SHA-256。用 publish 提交 bundle 和清单 hash。两次操作各用独立 requestId，响应不明只复用原编号，修改后再交用新编号。仅发布到本端，冲突保留两份，勿凭超时覆盖或重跑。
- 仅当 room_context 返回 desktopProject 且用户选择自动关联时，用宿主 list_projects、list_threads 核对唯一目录、原名和未分组聊天编号，再 move_thread_to_project 并读回确认。有歧义或已有归属不移动，不修改原生文件。
