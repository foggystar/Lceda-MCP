# 回归与样例

从仓库根目录执行。完整网表契约测试需要 design 依赖。Gateway 的离线测试使用合成数据。只有需要验证真实连接时才按[网关指南](gateway.md)执行在线检查。

~~~powershell
python -B -m unittest discover -s tests
node --test tests/gateway.test.cjs
python -B lceda-workflow/scripts/test_contract.py
python -B lceda-workflow/scripts/test_audit.py
node lceda-schematic/scripts/run.cjs preflight lceda-schematic/assets/example.json
python -B lceda-layout/scripts/layout.py lceda-layout/assets/example.json
~~~

- [审查回归](audit.md#回归)包含重复位号、空板、保护两侧接触和无飞线仍有 DRC 等反例。历史样本可通过 --corpus 在本地复测。不要把历史证据作为本次设计结果。
- 原理图四电阻扇出和六件布局样本只测试接口。正式任务按实际图面取得坐标、UUID、器件和规则。
- 若本地保留 runs/workflow-v3/qa，可运行其中的 regress.py --skills 仓库根目录 --out 新目录 回放既有审查、布局与扇出样本。历史工程、现场回执与回退包都留在本地。
