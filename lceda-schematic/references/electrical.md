# 电路分块和验证

按任务选读。通过公共 scripts/library.py design references/electrical.md 定位电气审查材料，agent 和 design 为冻结技术库。保留参考的实际适用条件，上游的完整流程不参与调度。

|问题|执行方法|
|---|---|
|从需求到草图|在本 Skill 下用 scripts/vendor/plan/scripts/schem.py blocks、spec、calc、netlist、erc、bom、bind。对照 [电路规则](../scripts/vendor/plan/references/schematic-rules.md)与[原理图方法](../scripts/vendor/plan/references/schematic-workflow.md)。演示器件、典型值和料号均需另核实。playbook 生成的代码不作为写入授权|
|器件选择|agent 的 references/part-selection.md 和脚本 parts-select.py 可辅助筛选。确定库 UUID、封装、版本、温度等级、电压与功耗裕量。不要把相近型号或搜索第一项直接代入|
|供电、保护、时钟|design 的 references/design-foundations.md、electrical.md 和 controller-review.md。根据实际电源入口与各负载检查压差、反馈、极性、时钟、复位、启动配置和保护器件前后网。逐个确认去耦对应的电源脚及回流，禁止按同网推断直接连接|
|端点与跨页|design 的 scripts/audit_pin_intent.py 读取明确意图。控制器检查使用 references/specialist-checks.md。独立预期写成 eda-netlist/v1 或原生映射。复杂器件按单元、脚号和物理脚核对。原生验证流程见 [局部编辑](edit.md)|
|交接|输出带来源的意图、已核验脚网、原生网表、网络类别、固定位置及待确认项。交接前用 audit.py net 检查，未验证的 BOM 变体、NC 标记和资料缺口保留在报告中|

短线扇出中 null 只跳过连线。它不会生成 NC 符号，若设计要求明确 NC，需要单独按当前接口标记并核实。实际导出未提供 NC 证据时不能推断已标记。
