# 按范围安排操作

三个入口共用 scripts/task.py。任务文件记录本次用户已经给定的范围，由执行者从请求和新鲜回读填写。不要要求用户手填，文件本身不能扩大授权。只做离线文件分析可直接用 audit.py net、replay 或匿名几何样本。使用 Python 3.11+，优先使用仓库的虚拟环境。

## 任务字段

[布局范例](../assets/layout-task.json)中的路径及 UUID 都是示意。除 limits 按动作提供外，其余字段都需出现。JSON 用 UTF-8。绝对路径指向工程索引，原理图单位、PCB 单位不能共用。检查源与目标是否为独立工程。

|字段|取值|
|---|---|
|stage|review 只读，schematic 改图，layout 摆位和按需铺铜，routing 布线，release 对成品和交付包只读核验|
|source_access|none 从零新建，files 仅给定文件，schematic_only 仅获准原理图与库，board 仅指定 PCB 及绑定页组，project 获准整工程|
|source|获准来源的绝对路径。没有来源填 null。仅限页面时不能为建备份或查找网表读其他页|
|destination|none、new_project、copy、original。原件写入另需 allow.original 为 true。副本不能位于原工程内|
|target|使用原生读回的 path、project、board、pcb。原理图用 path、project、schematic、page。可直接用 run.cjs target 的输出。只读单板提供 pcb。新建前只有全新目录 path，此时只有 create 许可，建成后另按新身份规划|
|writer|none、official_mcp、official_cli、[gateway](gateway.md)、agent、eprj3 六选一。原件与独立副本是不同目标。工具切换先结束前一批并核对状态|
|allow|仅 task.py 中对应阶段的布尔字段。省略一项等于不允许。sch 授权放件与接线，outline 改板框，import_sch 导入变更，move 移件，tidy 额外允许自动整理，pour 铺铜，route 走线，vias 过孔，silk 丝印|
|locked|本次固定器件的唯一位号数组，合并原生锁定、机械锁定和用户要求。重复位号先按 Unique ID 解歧，不能自动写入|
|limits|由最新实读和授权相交得到。允许移动时必须提供 movable 位号数组，铺铜用 pours 数组逐项指定 [网名,层号]，导入或添加板用 schematic 指定新工程原理图 UUID，走线或过孔用 nets 列出允许网络。示例的层号和位号不能套用|

原理图先建好再加 PCB 时，在新工程已经绑定原理图的板上单独做一次 add_pcb。target 提供 path、project、board，暂不填 pcb，allow 仅开 add_pcb，limits.schematic 是新原理图。事件提供同一 target、writer、schematic 和实读的 boardEmpty=true。创建任务只运行 plan 与 check，不直接使用 verify。新增后核对创建回执、板绑定及实际 PCB UUID，切换到完整身份的布局任务后再 verify。import_sch 事件也须带新原理图的 schematic。route 或 via 事件另给 net。独立文件创建 create_sch 与 create_pcb 只适合不存在的新工程目录。

## 执行与验收

从 lceda-workflow 目录运行。第一步核对任务，第二步核对每批实际操作，最后一步验收写后证据。

~~~powershell
& $py -B scripts/task.py plan $task
& $py -B scripts/task.py check $task $event
& $py -B scripts/task.py verify $task $evidence
~~~

- 事件由本次计划、现场回读共同生成，提供 action、writer、target。操作名可用 place、connect、edit_sch、create_sch、create_pcb、import_sch、outline、move、tidy、pour、route、via、silk。move 或 tidy 另给实际发生位移的 refs，pour 给 net 和整数 layer。uncertain 或 force 为真会拒绝。每次检查只覆盖这项操作，tidy 和 place 不在只读审查中运行。任务检查器不能截获直接从其他客户端发出的命令。
- 阶段转换沿用用户已给定的完整范围，仅更新本阶段的目标和许可子集。只要求铺铜时 allow 只开启 pour。若旧板禁看，先在新工程建立独立板和复制的原理图页，再导入到新 PCB，任何整板采集都在新工程执行。无相关图纸读取权限时用已授权的导出。
- 证据 JSON 提供 writer、重开后实际 target、saved 和 reopened 的布尔值，以及实际独立检查所得 netlist、geometry、drc。仅布局且原生唯一类别为 No Connection 时 drc 可记 unrouted_only。涉及铺铜另给 fills 和 planeConnectivity，routing 另给 routedConnectivity。引用原始报告及快照，不能把进程成功填成检查通过。该命令执行一致性检查，不代替原生检查。只读审查和发布使用 [审查](audit.md)及[交付核验](inspection.md)。
- 命令退出 2 时暂停依赖该结果的动作。对已完成的部分保留报告。原生操作超时后重新定位、检查已存在对象及保存状态，不自动切换后端。涉及多项变更时每项分别确认范围。涉及 layout 的布线建议只能记为待办。
