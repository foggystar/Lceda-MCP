# 工具和会话

工具目录为本仓库。使用 scripts/library.py 解析本机已固定版本的技术库路径。只查对应命令和资料，不执行上游入口整套流程。

## 选择执行端

当前画布交互优先用 [Run API Gateway](gateway.md) 的语义工具。独立副本、显式会话和空页扇出用官方 MCP。两个服务的连接状态、工具名称与会话标识分别核对。

1. lceda 使用 help、discover、call，先查实际 schema。DSH 中按 mcp__lceda__ 前缀查找，工具名可能附带摘要。doctor 检查 connected、versionMatch、resultChannel，session.list 排除 closed。未打开目标时按授权用新会话，等 waitForReady 后核对绝对路径、工程树 UUID、板绑定。保持用户窗口不变，仅关闭本轮创建且路径核实的会话。
2. 选择文档后等 tabId 与 waitForDocumentReady。基于当前页的读写串行。原理图 UUID 用于导入变更，页 UUID 用于操作页面。变更前预览替换的封装，导入后重新获取实例和图元 ID。写入只在 [任务检查](task.md) 通过后执行。现场写入保存回执必须是布尔 true，重开后用新回读比对。
3. scripts/official.cjs 共用独立 SDK 和官方 lceda-pro --mcp stdio。运行 node scripts/official.cjs 只探测连接和会话数量。Node 20.17+，默认读取仓库 runtime/mcp-1.30.0，另可设 LCEDA_MCP_PACKAGE 为可解析 SDK 的绝对 package.json 路径，LCEDA_PRO_CLI 指定客户端。无需 Agent daemon 或 HTTP 网关。
4. 官方 CLI 可用于离线格式与诊断。先执行 lceda-pro doctor、session list。若从开始选定官方 CLI 为写入端，可用 design 的 references/official-cli.md 及 scripts/lceda_cli.py。超时不能把同一条写操作换通道重放。
5. Agent 仅在需要连接器 typed action 时作为独立后端。easyeda health 确认版本、窗口、工程、文档。用当前 actions 核对参数。sessionId 不通用 windowId。先 dry-run，按既定范围调用。禁用默认整理、电源网着色、自动摆位和整板布线。只有任务单明确列入的操作才可执行。Agent 参考用 references/actions.md 和 environment-setup.md。不要通过 debug.exec_js 绕过接口。

## 工程构建

默认用 scripts/build_project.py <任务 JSON> <显式设计 JSON> 做几何预览和计划。任务里的 destination 为 new_project，target.path 为尚不存在的目录，writer 为 eprj3，allow 仅开启 create。只有计划核准才附加 --apply。构建器不给上游转发任意开关，重复调用遇到已有目录直接停下。布局阶段不得夹带走线或过孔。生成索引后核对原生格式及回读，再用新的文档身份进入下一阶段。

- 本机格式库用 eprj3 的 docs/build.md、docs/ai-layout.md、docs/format-reference.md、docs/checks.md 和 docs/workflow.md。用 build.js --geometry 获取实际符号引脚与封装，核对坐标后用 --plan，再在不存在的目标目录执行构建。纯原理图用 --schematic-only，init.js 默认附带 PCB。ESCH 每单位 10 mil，声明式 PCB 使用 mil、Y 向上、顶面。底面或复杂外形改用原生操作校准，不能直接传联合布局 JSON。
- 仅在空目录构建完整的显式几何，先审候选再确定设计数据。已有板走原生增量修改。禁用 --force 和覆盖已有目录，客户端后改的铜不会随 design.json 恢复。版图要求与现有结构不能从历史板推断。
- 按交付范围运行 validate、ERC、lint-layout、padcheck、netcheck 和本地 DRC。完整布线必须使用 routed 模式。对每份授权 .esch2 与 .epcb2 执行 lceda-pro format validate --file <绝对路径>，检查外层、内层 ok 和 summary.error。发现 PAD_NET 空记录或格式差异时保留原始报告，用两份客户端网表逐脚复核，必要时查当前 doc format。
