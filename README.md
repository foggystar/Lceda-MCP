# Lceda-MCP

嘉立创 EDA 专业版的 Codex 与 DeepSeek Harness 工作流。三个 Skill 共用任务范围和写入检查。Run API Gateway 负责当前画布的交互，官方 `lceda-pro` 会话提供本地路径核对与隔离副本采集。主要工程格式为 `.eprj3`。

|入口|适用任务|
|---|---|
|[lceda-workflow](lceda-workflow/SKILL.md)|连接诊断、工程构建、跨阶段调度、指定板审查、网表与交付复核|
|[lceda-schematic](lceda-schematic/SKILL.md)|原理图设计、放件、接线、逐脚网表和 ERC|
|[lceda-layout](lceda-layout/SKILL.md)|板框、接口、布局、布线通道、铺铜与位置回读|

## DeepSeek Harness 插件

DSH Desktop 的「添加插件」包名为 `github:foggystar/Lceda-MCP#dsh`。插件同时提供三个 Skill、官方 MCP 和 Run API Gateway。详见[安装和联调](docs/dsh.md)。

## Codex 快速开始

示例使用 Windows PowerShell、Python 3.11+、Node.js 20.17+、Git 和 Codex CLI。在仓库根目录执行。实际连接测试使用嘉立创专业版 4.1.128、Run API Gateway 服务 1.0.0 和 Node.js 24.17.0。

~~~powershell
python -m venv .venv
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py -m pip install -r requirements.txt
npm ci --prefix runtime/mcp-1.30.0 --ignore-scripts
& $py -B scripts/install_skills.py
~~~

安装器将三个目录复制到 Codex 主目录的 skills 下，在同级的 lceda-mcp.json 记录仓库位置与文件摘要。支持 CODEX_HOME，默认使用用户目录下的 .codex。保留本地仓库供已安装的脚本加载 Python 环境和 MCP SDK。再次安装会校验已有文件，遇到未受管理的同名目录或本地改动时停止。可用 LCEDA_PYTHON、LCEDA_MCP_PACKAGE 和 LCEDA_PRO_CLI 分别指定解释器、SDK 的 package.json 绝对路径和官方 CLI。

## 接入 Run API Gateway

1. 在嘉立创专业版启动 Run API Gateway，进入「连接」并选择「导出服务包」。保留桥接面板打开或最小化。首次启动服务前，面板可能显示未连接。
2. 用下面的命令校验服务包并注册名为 `easyeda-gateway` 的 stdio 服务。安装器只提取白名单文件，要求监听本机回环地址并关闭远程访问。已有同名服务配置不一致时不会覆盖。
3. 在面板的「诊断」运行自检。新注册的工具可在新 Codex 会话中使用。以下诊断命令也能独立运行。

~~~powershell
& $py -B scripts/setup_gateway.py "$HOME/Downloads/easyeda-gateway.zip" --register
node lceda-workflow/scripts/gateway.cjs
~~~

正常结果包含网关版本、13 个工具、desktop、编辑器版本和 readOnly。若插件更新导致 bridge.mjs 的 SHA-256 变化，先审查新版本，再用 `--bridge-sha256` 指定已审核的摘要。服务目录为用户目录下的 .easyeda-gateway。卸载注册可用 `codex mcp remove easyeda-gateway`，此操作保留本机服务文件。

### 核对目标

官方 CLI 应能在 PATH 中找到。用 `lceda-pro session list` 获取目标会话 ID。允许查看整个工程的文档列表时可加 `--project`。仅需要确认会话身份时用 `--session`。

~~~powershell
node lceda-workflow/scripts/official.cjs
node lceda-workflow/scripts/gateway.cjs --project
node lceda-workflow/scripts/gateway.cjs --session $sessionId
node lceda-workflow/scripts/gateway.cjs --check $task $event $sessionId
~~~

最后一条只为已绑定的现有文档做单次事件预检。要求任务与事件都指定 writer 为 gateway，且官方会话绝对路径、工程、父级、活动文档及标签与网关一致。会话缺少路径时可以做只读诊断，写入预检会拒绝。预检不会自动执行动作，也无法拦截其他客户端直接发出的调用。详见[网关操作](lceda-workflow/references/gateway.md)和[任务约束](lceda-workflow/references/task.md)。

## 按需安装技术库

网关诊断无需以下依赖。独立网表对照用 design，新建工程用 eprj3，使用 EasyEDA Agent 配套资料时用 agent。可只传需要的名称。脚本从 GitHub 拉取指定提交，逐文件比对[摘要](lceda-workflow/assets/library-lock.json)，写入 Codex 主目录的 lceda-libraries，不增加 Skill 入口，也不启动 Agent。

~~~powershell
& $py -B scripts/prepare_libraries.py design eprj3 agent
~~~

## 离线验证

前两条只使用合成数据。任务契约测试需先安装 design。审查测试默认跳过本地历史样本。更多命令见[回归说明](lceda-workflow/references/regression.md)。

~~~powershell
& $py -B -m unittest discover -s tests
node --test tests/gateway.test.cjs
& $py -B lceda-workflow/scripts/test_contract.py
& $py -B lceda-workflow/scripts/test_audit.py
node lceda-schematic/scripts/run.cjs preflight lceda-schematic/assets/example.json
& $py -B lceda-layout/scripts/layout.py lceda-layout/assets/example.json
~~~

工作流区分只读审查、布局、布线和交付复验。仅布局时保留计划内信号飞线，单独核对地铜、异网接触与真实填充。设计写入按目标和动作分批，超时先回读，禁止跨后端重放。保存后重开并复核。示例数据只用于测试。

工程、运行记录、配对信息、插件导出包和本地配置均留在本机。第三方代码及各自许可见[来源说明](THIRD_PARTY.md)。
