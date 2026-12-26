# Run API Gateway

用于嘉立创专业版当前窗口的交互。DSH 工具前缀 `mcp__easyeda_gateway__`，Codex 服务名 `easyeda-gateway`，任务 writer 填 `gateway`。只读审查的 writer 仍为 `none`。受限的单页任务不能借诊断读取整个工程。隔离副本采集、批量审查和原理图空页扇出沿用[官方会话](backends.md)。

## 连接和只读定位

进入 lceda-workflow 目录后按授权范围选择命令。首次安装用仓库 scripts/setup_gateway.py 部署插件导出的服务。DSH 由插件注册，不加 --register。插件面板应保持打开或最小化。

~~~powershell
node scripts/gateway.cjs
node scripts/gateway.cjs --session $sessionId
node scripts/gateway.cjs --project
node scripts/gateway.cjs --check $task $event $sessionId
~~~

- 默认通过 stdio 检查工具清单并调用 eda_context，报告服务与编辑器版本。它可能返回当前选中对象的元数据，脚本不打印选中对象、标识符、工程名称或路径。
- `--session` 用官方 session.list 中选定的会话与网关核对工程、父工程、文档 UUID 和 tabId。pathAvailable 为 false 时仍可检查连接，但缺少本地文件绑定。
- `--project` 仅在允许查看工程文档列表时用。调用 eda_project 的 get_status，再比对当前页与板绑定。多个活动标签、无板、无页或画布切换都要重新定位。若只允许某页，不调用 get_status。
- `--check` 为现有文档的单个事件执行[任务检查](task.md)，通过官方会话核对工程绝对路径，再核对网关当前标签及父原理图或板 UUID。导入还检查来源原理图。只读检查不执行事件。缺少路径、文档身份不全或状态变化时返回 2。不要用标题补路径。创建新文件或添加 PCB 先按[工程构建](backends.md#工程构建)完成，取到新身份后再规划网关批次。

## 语义工具与授权

每轮先调用 eda_context，按现场 tools/list 查看动作和参数。只执行通过预检的操作，检查到执行之间保持当前标签不变。直接调用的 MCP 工具不会自动经过本地检查器。网关作用于活动画布，串行执行，切换标签或编辑器后重新检查。

|目标|工具及边界|
|---|---|
|查库与原理图|eda_library 复核器件及封装。eda_schematic 的 get_snapshot 仅在允许读取对应页面时使用。放件、移动、连线与标签分别对应 place、edit_sch、connect，实读引脚后再接线。|
|PCB|eda_pcb 的 move_components、set_outline、import_changes、add_pour 分别对应 move、outline、import_sch、pour。add_fill 与铺铜含义不同。layout 阶段不调用 route_tracks、start_auto_route、add_vias。|
|核验|用 eda_check 核对 get_netlist、run_drc、get_unrouted 的实际覆盖范围。长任务按 taskId 调 eda_task。用 eda_project 的 save_document 取得明确回执，再重开并按 task.py verify 复验。|
|外部操作|只在授权范围内用 eda_view、eda_export。禁止自动调用 eda_order、采购、上传或发单。|

语义工具内部处理版本差异。缺少语义接口时，先用 eda_api 查方法名，例如 getCurrentDocumentInfo。确认返回的 callPath、方法和参数后才用 eda_call。eda_script 只允许审过的固定操作，不能借脚本绕过阶段或权限。超时后先查任务与实际对象，不重复发出变更。

## 排障

检查插件的连接状态和诊断自检。已连接时无需重启。服务按需从用户目录 `.easyeda-gateway/bridge.mjs` 启动。刚注册的 MCP 可能要在下次 Codex 会话才会列出。诊断脚本可独立运行。版本特性可在本机服务目录查 AGENT-SKILL.md，不把它注册为第四个入口。不要向仓库、日志或报告复制配对码、token、endpoint 或原始服务状态。
