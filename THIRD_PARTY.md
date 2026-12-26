# 第三方来源

## 随仓库保留的资料与代码

|来源|用途和许可|
|---|---|
|[lceda-pcb-automation](https://github.com/v0id-byte/lceda-pcb-automation/tree/8edf100a2abbc4928f33e6a9d5257c7d7bd1c307)|布局拟合与几何工具，[MIT](lceda-layout/scripts/vendor/fit/LICENSE)|
|[jlc-pcb-layout-skill](https://github.com/nengjiazhi-stack/jlc-pcb-layout-skill/tree/b633962856c870414288d87383fccd080e18ee28)|[布局规划](lceda-layout/scripts/vendor/plan/LICENSE)和[原理图规划](lceda-schematic/scripts/vendor/plan/LICENSE)，MIT|
|[pcb-skill](https://github.com/daishuge/pcb-skill/tree/f94a2e9453aee1442a2965805b3e8f33a91c6a04)|通道与制造复核，[MIT](lceda-layout/scripts/vendor/review/LICENSE)|
|[easyeda-enhanced-schematic-skill](https://github.com/easyeda/easyeda-enhanced-schematic-skill/tree/0c4b9a0ad94d532923dee5c828a6efa7444f4506)|原理图扇出方法、原始说明与样例。上游[原文](lceda-schematic/references/upstream/original.md)标注 MIT，见[适配说明](lceda-schematic/references/source.md)|

布局和原理图的文件清单、版本与摘要分别保存在[布局来源](lceda-layout/scripts/vendor/sources.json)和[原理图来源](lceda-schematic/scripts/vendor/plan/sources.json)。上游示例及命令仅作参考。

## 独立安装的工具

- [easyeda-pcb-design](https://github.com/zsy-smu/easyeda-pcb-design)、[easyeda-eprj3-skill](https://github.com/easyeda/easyeda-eprj3-skill) 和 [easyeda-agent](https://github.com/zhoushoujianwork/easyeda-agent) 的版本由[准备脚本](scripts/prepare_libraries.py)固定，使用时遵循各自的许可。
- 嘉立创专业版客户端、官方 CLI 与 Run API Gateway 插件及其服务包由用户独立安装。本仓库提供接入与检查脚本，不分发插件包或桥接服务实现。
- MCP TypeScript SDK 通过 [npm 锁文件](runtime/mcp-1.30.0/package-lock.json)安装，Python 依赖见 [requirements.txt](requirements.txt)。
