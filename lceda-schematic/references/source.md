# 来源与本机适配

基于嘉立创官方 [easyeda-enhanced-schematic-skill](https://github.com/easyeda/easyeda-enhanced-schematic-skill/tree/0c4b9a0ad94d532923dee5c828a6efa7444f4506)，上游名称 easyeda-schematic-net-fanout，版本 1.2.0，元数据标注 MIT。作者及权利归上游贡献者。仓库原始文件保留在 [项目说明](upstream/project.md)、[原版 Skill](upstream/original.md)、[ESP32-S3 调试器示例](upstream/references/esp32-s3-debugger-example.md)。原版入口改名留作参考，Codex 仅发现 lceda-schematic。上游示例不同修订版器件数量不同，请以当前实际网表为准。

本机实现增加了脚本、输入契约、文档定位、防重复写入、端口名可见性检查和保存后逐脚核验。原版基于 easyeda-api 和 run-api-gateway。空页扇出脚本固定用官方 lceda MCP 的 invoke。已有图可选 [Run API Gateway](../../lceda-workflow/references/gateway.md) 的语义工具进行定向修改，不要对同一批次重复写入。

## 经本机 4.1.128 复核的差异

- 原理图 Y 向上。引脚 rotation 的 0、90、180、270 分别向右、上、左、下。端口或电源符号的创建角度还受默认符号朝向和 API 角度方向影响，不可把引脚角度原样照抄。按四种朝向的实物符号复核。
- 若短线和符号都显示网络名，会出现文字遮挡。本机用无独立网名的短线接命名端口或电源标记，显式显示其 Name 属性。导线 getState_Net() 可能返回空串，连接依据是导出的逐脚网表。核验线段时接受两种端点顺序。
- 公开示例用模块框标识功能分区，框不能证明内部布局无重叠。必须检查实际画面。颜色和排版规则可按项目调整。
- 在隔离 .eprj3 的 P1 做四件、四转角、两个功能区的双分压器演示。保存后关闭测试会话再重开，核对 8 条引脚短线、4 个信号端口、4 个电源或地标记、全部 8 个引脚网名和原生 DRC。此测试不覆盖大型多单元图纸、PCB 或产品电气性能。
