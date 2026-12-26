# 新建原理图页的执行流程

## 准备输入

复制 [example.json](../assets/example.json) 到工作目录编辑。它是四种转角的双分压器演示，不能用作产品参考设计。所有输入均用 UTF-8 JSON。

- modules 数组中每项包含唯一 id、title、box、color。box 是 [左上 X,左上 Y,宽,高]，颜色用 #RRGGBB。框不可重叠，标题预留顶部 30 单位。以 10 单位为常用网格，按封装和文字长度扩大留白。
- classes 逐网规定 Power、Ground 或 BI，BI 是双向端口。需要输入、输出或特殊接地符号时走专用 API。不同电源域、模拟地和机壳地不要自动合并。
- parts 每项指定 ref、lcsc、module、at 与 pins。at 为 [X,Y,旋转度数]，允许 0、90、180、270。pins 是实际脚号字符串到网名的完整映射，明确不接的脚填 null。漏列、重复脚或堆叠脚号需单独解决。null 只跳过扇出，不生成 NC 标记。
- 如果同一料号查到多个库项，核对名称、封装和资料后给该器件加 device 对象，指定 uuid 和 libraryUuid。禁止默认选第一项。
- stub 是全页短线长度，省略时取 10，示例使用 20。扇出角度以真实引脚回读为准。脚本检查端点是否在模块内、短线是否碰其他脚或相交。它不能代替视觉检查和电路设计。
- 采用单一新空页与支持的器件做整页绘制。框、标签、元件和短线集合按整页校验。不要把同一页拆成多次 place。编辑器内已有图形、文字、总线或其他非空内容时改用定向编辑。脚本会检查器件、文字、矩形和导线，其他图元需另外核对。

## 运行

在 Skill 目录执行。Node.js 20.17+。本机入口为 scripts/run.cjs，它通过官方 lceda-pro --mcp stdio 传送固定脚本与结构化参数。连接使用工作流独立安装的 MCP SDK，其他机器可指定 LCEDA_MCP_PACKAGE 为能解析 @modelcontextprotocol/sdk 的 package.json 绝对路径。可用 LCEDA_PRO_CLI 指定官方可执行文件。

先通过 lceda 的 session.list 和 invoke 确认目标页。新开项目等待 waitForReady 和 waitForDocumentReady。明确所选的 $session、$projectFile、$spec 与本次新建工作目录 $work，目标文件须为完整 .eprj3 路径。以下 PowerShell 命令按阶段独立运行。每步检查退出码和返回数据，失败即停，不要粘贴为一次无条件批处理。

~~~powershell
$run = 'scripts/run.cjs'
$target = Join-Path $work 'target.json'
$preview = Join-Path $work 'preview.json'
node $run preflight $spec
node $run target $session $projectFile | Set-Content -Encoding utf8 $target
node $run resolve $spec $target
~~~

target 只读当前页。核对输出中的路径、会话、工程、原理图、页和标签。resolve 按 Supplier Part 匹配，实际料号、引脚及选型由代理核对。原生器件 UUID 入库后可能本地化。预检只查输入，不查库或保证电路正确。

先用 target 输出设置任务 JSON 中的 target。$task 为实际任务文件的绝对路径。

~~~powershell
node $run place $spec $target $task --apply
node $run preview $spec $target | Set-Content -Encoding utf8 $preview
~~~

写入前按[任务规则](../../lceda-workflow/references/task.md)生成 $task。使用 schematic 阶段，writer 为 official_mcp，allow.sch 为 true，target 用刚才读取的对象。place 在目标空页建立透明模块框和标题、放料、设位号，返回原生引脚。preview 只读并返回 jobs。检查每项的位号、脚号、网名、端口类型、方向和真实线段，再执行 connect。预览绑定脚本、输入和目标，写入前重新计算并比较。

~~~powershell
node $run connect $spec $target $preview $task --apply
node $run verify $spec $target
~~~

connect 创建网络符号、短线、显式显示名称并保存页面。一次调用中途失败可能已产生部分图元，切勿盲目重跑。重开工程后重新执行 target 和 verify。verify 校验位姿、显示名称、线段、原生导出网表、DRC。退出码 0 表示当前阶段成功，1 表示网表不符或 DRC 需复核，2 表示输入、几何、身份或执行异常。pinMap 每行依次为位号、脚号、预期、实测。otherRefs 可能是同原理图其他页面，须对照全套基准确认，不能仅凭退出码放行。

## 状态判定

原生 DRC 和全部 pinMap 保留在返回中。INFO 与 WARN 归入 review，错误和未知级别标为 block。其他页器件和未显式标 NC 的空脚也需复核。若连接异常，先按公共后端说明检查 SDK 和会话。正式写入使用带任务检查的 run.cjs，不跳过权限及预览绑定。
