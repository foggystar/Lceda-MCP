# 证据和交付

按当前任务调用专业能力。运行 scripts/library.py design scripts/<文件名> 定位固定版本，具体输入按对应 reference。执行脚本的路径相对技术库根目录。所有报告绑定实际输入，独立要求来自设计资料或使用场景。资料缺失时保留 unknown。审查只输出问题与修复建议。

|阶段|优先工具与范围|
|---|---|
|原理图|[电气核验](../../lceda-schematic/references/electrical.md)，统一 audit.py net，对照物料、脚号和独立预期|
|布局|[布局输入](../../lceda-layout/references/input.md)及 check_layout.py、check_connector_orientation.py、check_placement_collision.py。分开看焊盘、本体、外伸和插头空间|
|走线与铜|[布线](../../lceda-layout/references/routing.md)，check_critical_routes.py、check_route_readback.py、check_copper_connectivity.py 与 audit_ipc356.py，明确网络、导出层和物理焊盘范围|
|机械与丝印|audit_obj_clearance.py、audit_mask_vias.py、audit_cpl_sourcing.py。核对实际 3D、孔、阻焊开窗、极性、字形、贴片旋转和底面。EPRJ3 库的 padcheck.js、audit3d.js 可补充同网重叠和器件碰撞，不能证明机壳适配|
|制造|check_manufacturing.py 按独立板框和钻孔清单核对实际 ZIP，compare_cam_revisions.py 核实改版范围。覆盖层、成品公差、材料和叠层另核。制造与原生 DRC 分别报告|
|交付|check_evidence.py 检查证据时效，check_delivery.py snapshot / verify 核实交付清单。对实际交付副本重开，若交付导入包还要重新导入验证。check_project_handoff.py 只适用其文档声明的旧版 EPRO，不能替代 .eprj3 原生验证|

涉及装配发单资料时使用 pcb_doctor MCP 及其配套检查说明。指定实际装配版本、BOM、CPL、Gerber 与需要的加工配置。要求完整检查时确认 require_full 与 orderVerified。缺少任一输入或工具只返回部分覆盖，报告未验证项。不要自动采购、发单或上传。

检查退出码 0 只代表所测范围内无发现，1 为发现差异或阻塞，2 为输入无效、证据不足或未实现。候选算法的 0 只表示已有候选。工具之间结论冲突时保留原始结果，按器件 ID、实际图元、端点、层、坐标和采集时刻追查。
