# 副本审查与判定

本机入口为 `$HOME\.codex\skills\lceda-workflow\scripts\audit.py`。按范围选择命令。只核对原理图时直接跳到「网表检查」。现场采集前读[官方会话](backends.md)，保持嘉立创客户端就绪，脚本自行执行 MCP help、doctor、session.list。采集需要本机 Node、lceda-pro、独立 MCP SDK 和工具环境中的 Python 3.11+、Shapely 2。独立回放不需客户端。

~~~powershell
$py = if ($env:LCEDA_PYTHON) { $env:LCEDA_PYTHON } else { 'python' }
$audit = Join-Path $HOME '.codex/skills/lceda-workflow/scripts/audit.py'
$out = Join-Path ([IO.Path]::GetTempPath()) ('audit-' + [guid]::NewGuid().ToString('N'))
~~~

## 审查已有工程

将 `$project` 设为目标绝对路径。输出目录必须新建且在原工程目录以外。以下命令每次使用不同的 `$out`。

~~~powershell
& $py -B -X utf8 $audit scan $project --all --out $out
~~~

- `.eprj3` 选择含单一索引的目录或索引。整目录快照排除 .git，逐个校验 .esch2、.epcb2、.epan2。`.eprj2` 选择单一离线工程。只读源文件，工作副本在 `work/A` 和 `work/B`。有未保存修改时，结论仅针对磁盘快照。数据库含未合并日志时应先取得一致副本。
- `scan --pcb <文档 UUID>` 是 .eprj3 单板采集。先读索引，再按标题构造目标文件白名单，核对文档头。只复制选定 PCB 和所属板的原理图、所有绑定页、配置与变量文件。独立索引不保留其他板、缩略图和全局设置，因此只报告筛选副本范围。路径歧义、未绑定或不支持的格式停止，不退回全量。仅允许看 PCB 而不允许读绑定原理图时，改用定向导出。
- `scan --all` 才允许全工程采集。旧版 --pcb 的“全量读，仅把 BOM 和保护意图应用于指定板”改成 `--intent-pcb`。三个范围选项互斥。未指定范围时不采集。可传 --task 和准确的工程索引路径，在采集前检查来源与目标。replay --pcb 只接受已筛出的匹配单板快照，不能用它在整工程采集后限读。
- 仅允许读取原理图时用 net，只允许某页时不导出整组。禁止看原板的布局任务只对新的独立工程采集。
- `native/R1` 保存基线。`native/C1` 复读第二份副本并重铺已有铜区，保留前、后、复查三份证据。没有铜区就不新增。若任务包含持久性验证，增加 `--persist-copy`。对有铜区的 PCB 保存第二份副本，关闭后重开读取 `native/S1`。无铜区只复读。不会导入变更、改板框、自动布线、修改客户端模式或关闭既有会话。
- `--stage layout` 将仅有的未连接与飞线列为布局后的待办。仍单独核查电源、地返回和板外器件。`--stage review` 为默认值，保留当前板的全部 DRC 问题。
- `.eprj` 用离线只读结构检查，不触发升级弹窗。`.epro2` 只读归档元数据和文档头，不解包至磁盘。不把只有结构检查的样本当成原生检查通过。未支持的旧版编码需核实原始来源。
- `source` 为冻结快照，`snapshot.json` 为摘要，`integrity.json` 为源文件比较。`report.md` 面向读者，`report.json` 保留每板差异、读回异常、文档 UUID 和对应证据文件名前缀。报告及采集数据含工程信息，留在本机。

## 网表检查

仅处理指定文件。`$sch` 为官方 JLCEDA 格式的原理图网表 JSON 或本工具的 `schNN-net.json`，`$other` 可为修改后的原理图网表或已获准比较的 PCB 网表。单份省略 `--compare`。比较器不会打开编辑器。使用同一父原理图的完整页组，局部改动另核对期望差集。

~~~powershell
& $py -B -X utf8 $audit net $sch --compare $other --out $out
~~~

对照 BOM 时加 `--bom $csv`。CSV 为 UTF-8，须逐件提供唯一 `Designator`，至少给出 `Value`、`Supplier Part`、`Manufacturer Part`、`FootprintName`、`Add into BOM` 中一项。按装配版本分开准备。只比较实际给出的列。重复位号必须先消歧。单板模式用 `--pcb $pcbUuid`，明确获准全工程采集再用 --intent-pcb 指定 BOM 目标。BOM 文件不能代替 CPL 或装配版本证明。

单份 net 检查身份、显式 net 字段、脚号一致性和物料。未知网络、歧义、无连接和显式 NC 分开记录。空脚表会拒绝单文件判定，全板采集则保留其余证据并标记不完整。两份网表通过 --compare 按相同 Unique ID 检查变更、NC 丢失及端点分组。

独立预期使用 --expected <设计 JSON> 对比第一份原生网表。支持 design 库 references/netlist-tool.md 的 eda-netlist/v1、nets 和原生结构。位号重复时先消歧，不能按位号合并。--require-physical 另查实际 physicalPads，两侧均提供清单才能验证重号物理焊盘数量。原生导出不一定包含明确 NC 证据。缺独立预期不能证明器件资料的全部引脚完整。

## 保护网络

整板采集或单工程回放可增加 `--intent $intentFile`。默认检查双脚 F 位号 1、2 两侧的直接跨网接触。以下只是示例，按当前板的 PCB UUID、器件实际脚号和网名填写。`protect` 可扩展到其他两端器件。`isolate` 是预期隔离的网对。requireConnected 列出本阶段必须连通的网络。默认把已建铜区的 GND、AGND、DGND、PGND 飞线单独标出。

~~~json
{
  "pcb": "7bfa09dfd4104eaea97890c87251c8c4",
  "protect": {"F1": ["1", "2"]},
  "isolate": [["3V3", "5V"]],
  "requireConnected": ["GND"]
}
~~~

## 结果处理

- 退出码 0 表示本次已测范围内未发现异常，1 表示有问题或待复核项，2 表示旧版结构检查、证据不全或执行失败。先确认 report.json 是否生成。按板分别读 unknown、blockers、review，不能用一项覆盖另一项。任何退出码均不表示可投板。
- 先比工程和文档身份。副本工程 ID 可能变化，当前工程内嵌封装的库 ID 随之变化，仍比较封装 UUID 和几何。相同工程内的器件优先用 UniqueId，旧采集只在位号唯一时后备匹配。保留重号物理焊盘。名称变化、共享端点拆分或误并、空脚、复用定义与实例差异分组核对，不自动同步。
- 检查 state、totalCount、violations、failedItems、飞线分页及读回异常。重铺后两次核对错误对象、坐标、飞线端点与实际填充计数。比较时保留初始结果。若原生返回有上限且未覆盖全部条目，需另外核查截断部分。
- 真实矩形、椭圆及长圆焊盘按实测旋转做几何筛查，圆曲线为近似。板框仅解析可确认的轴向矩形、圆角矩形和闭合直线多边形。外接框相交仅作提示。无法建模的孔、焊盘、多边形或复杂轮廓单列。异网检查综合原生零间距及外层直线与已建模贴片焊盘的相交。未重建全层铜拓扑，无法排除所有绕行或孤岛。机械本体、插拔空间和高度仍需实物或 3D 核查。
- 物料检查对比 Value、物料描述中可识别的阻容感数值以及可选 BOM。未解析的规格保留在 unparsed，列为待复核。实际选型、额定值、DNP、供电与保护意图需按数据手册和设计约束另验。
- 客户端或 MCP 失败时保留诊断，核对当前 path、session、project、doc 和 tab 后再决定是否重试。只处理本轮新建的 CLI 副本会话，避免重复执行状态未知的保存。新一轮使用新的输出目录。

## 回归

`$capture` 可指向一次成功的原生采集目录，或本机保存的 Legacy-Review 回归集。多工程历史目录不接受单板意图或单份 BOM。回放读取冻结数据，另写新结果。历史样本中保留未绑定与空板，预期回放返回 2。使用下面独立的测试命令判断回归是否成功。

~~~powershell
& $py -B -X utf8 $audit replay $capture --out $out
& $py -B -X utf8 (Join-Path (Split-Path $audit) 'test_audit.py') --corpus $capture
~~~
