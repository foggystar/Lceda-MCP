# 在 DeepSeek Harness 中使用嘉立创 EDA

Windows 插件 `dsh-lceda` 采用 DSH 自带的 MCP 客户端和 Skill 文件提供器。验证环境为 DSH Desktop 0.3.0-rc.5。使用嘉立创专业版、Run API Gateway 和本机 Node.js。插件本身无需 Codex、模型密钥或构建脚本。

## 安装

在 DSH Desktop 的插件管理器选择添加插件，把下行填入**包名**，保留可用的 npm 安装源。

~~~text
github:foggystar/Lceda-MCP#dsh
~~~

也可以从[分支压缩包](https://github.com/foggystar/Lceda-MCP/archive/refs/heads/dsh.zip)解压到固定位置，选择其中含有 package.json 和 cordis.patch.yml 的目录。命令行使用 Desktop 自带的 dsh，先退出桌面应用，再运行以下命令。其他终端配置请替换配置名称。见 [DeepSeek Harness 命令说明](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/cli-help.md)。

~~~powershell
dsh plugin --profile desktop add github:foggystar/Lceda-MCP#dsh
~~~

## 连接与首次验证

1. 确认启动 DSH 的用户可以运行 `lceda-pro` 和 `node`。非标准安装可在启动 DSH 前分别设置 LCEDA_PRO_CLI 和 LCEDA_GATEWAY_NODE 为可执行文件的绝对路径。
2. 打开嘉立创的 Run API Gateway，保持桥接面板打开或最小化。若已经在本机用户目录部署过 .easyeda-gateway/bridge.mjs，可直接复用。首次使用时，从插件「连接」导出服务包，在本仓库或插件目录用 Python 3.11+ 执行以下命令。DSH 无需加 --register，该开关会配置 Codex。
3. 在 DSH 中启用插件并新开对话。若显示待重启，在方便时重启 DSH。只检查连通性时可以说“用 lceda-workflow 检查嘉立创与网关版本，不打开工程、不保存”。

~~~powershell
python scripts/setup_gateway.py "$HOME/Downloads/easyeda-gateway.zip"
~~~

|提供方|加载结果|
|---|---|
|lceda|3 个官方工具。以 mcp__lceda__ 开头，原始名中的点号经 DSH 规范化后可能附加摘要。按工具列表选 help、discover、call。|
|easyeda_gateway|13 个网关工具。先用 mcp__easyeda_gateway__eda_context，只在允许读取工程文档列表时用 eda_project 的 get_status。|
|dsh-lceda|lceda-workflow、lceda-schematic、lceda-layout 三个入口，各自以实际 Skill 文件的父目录为起点。|

两路服务分别连接。缺少某个程序时，其他入口仍可用。修复路径或服务后重新加载插件。若已有同名 MCP，保留一份注册即可。DSH 的 MCP 工具可以直接执行变更，预检只约束工作流。每次写入遵循[任务约束](../lceda-workflow/references/task.md)，按[网关规则](../lceda-workflow/references/gateway.md)核对会话与活动文档。不要把只读测试扩展为改图、导出或下单。

## 可选的本地脚本

直接调用 MCP 不需要以下安装。若需要离线布局、逐脚比较和写入预检，在插件目录用 PowerShell 执行。插件路径可通过 DSH 的技能来源定位，三个 Skill 目录的共同父目录即为插件根目录。

~~~powershell
. ./scripts/dsh_env.ps1 -Prepare
& $env:LCEDA_PYTHON -B scripts/prepare_libraries.py design eprj3
node lceda-workflow/scripts/gateway.cjs
~~~

第一条用 uv 或 Python 虚拟环境及 npm 安装锁定的 SDK 与 Python 依赖，保存在 DSH 主目录下的 cache/dsh-lceda。第二条按需准备技术库，design 用于独立网表比较，eprj3 用于新建工程。新 PowerShell 进程先运行 `. ./scripts/dsh_env.ps1`。脚本只设置当前进程的环境变量，不改系统 PATH 或 Codex 配置。

## 测试与移除

从仓库根目录用 Git 暂存区生成发行包。构建脚本核对包中的每个文件，排除未跟踪的本机资料。将 $desktopInstallDir 设为 DeepSeek Harness.exe 所在目录。测试以临时配置安装和移除插件，不连接模型。仅 --live 模式启动两路 MCP，调用官方 help 与网关 eda_context，不读图元、不写盘保存设计。

~~~powershell
python scripts/pack_dsh.py
$bundle = (Get-ChildItem -LiteralPath runs/dsh -Filter 'dsh-lceda-*.tgz' | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
node tests/dsh-smoke.cjs $desktopInstallDir $bundle
node tests/dsh-smoke.cjs $desktopInstallDir $bundle --live
~~~

在插件管理器禁用或移除 dsh-lceda 即可撤销注册。不会清理嘉立创工程、现有服务目录或脚本缓存。
