# 按阶段使用附带的工具

以下路径相对于 Skill 根目录。三个上游模块分别保留 MIT 许可及版本，见 [来源及摘要](../scripts/vendor/sources.json)。下列工具按任务选用，联合布局无需额外安装三个 Skill，也无需采购网站或自动批准工具。

## 06　分区与设计规范

[jlc-pcb-layout](https://github.com/nengjiazhi-stack/jlc-pcb-layout-skill) 的代码在 scripts/vendor/plan。查 [布局规则](../scripts/vendor/plan/references/layout-rules.md)、[叠层](../scripts/vendor/plan/references/stackup-and-impedance.md) 和 [DFM](../scripts/vendor/plan/references/dfm-assembly-rules.md)。数值先按实际工厂、数据手册及项目要求核定，上游建议仅作参考。

- 电路分块已归入[原理图专家](../../lceda-schematic/references/electrical.md)。
- scripts/rules.py 可估算线宽、叠层和间距。scripts/plan.py 的原生规格与联合入口不同，见 [原生布局规格](../scripts/vendor/plan/references/layout-plan.md)。使用联合入口时无需转换成此格式。
- 已有板用 scripts/snap.py 汇合实读的器件、线和过孔，再交 scripts/check.py，保留 FAIL、WARN 和 UNKNOWN。布线任务使用 scripts/journal.py 核对操作前后 ID 和几何，结合 [走线规则](../scripts/vendor/plan/references/routing-rules.md) 和 [布线外观](../scripts/vendor/plan/references/routing-aesthetics.md)。上游建议与用户要求冲突时以本次授权范围为准。

## 04　搜索、网络和实板复验

[lceda-pcb-automation](https://github.com/v0id-byte/lceda-pcb-automation) 的离线子集在 scripts/vendor/fit。tools/fit.py 在上游版本上增加了每个器件的搜索边界、可设边距及合并机械包络的几何模式。使用真实焊盘的原生规格时沿用上游的铜间距检查。联合入口不会发起布线。tools/netdiff.py 对比两份原生网表，检查输出内容，进程结束本身不能判断一致。

- 若需按真实铜、焊盘和更复杂的障碍物单独搜索，可用该仓库的 js/export_geom.js 和专用临时 LCEDA_WORK。原生 fit.py 的 spec 和 placed 都为左上 mm。用配套 lceda-workflow/scripts/verify_fit.py spec.json placed.json --expected refs.json 核对，禁止把原始文件当成联合入口的 place。
- 编辑器问题参阅 [API 经验](../scripts/vendor/fit/references/api-notes.md) 和 [检查陷阱](../scripts/vendor/fit/references/pitfalls.md)。旧版单文件备份方式不适用于 .eprj3。需要走线时可在本机原仓库选用 tools/route_net.py 等先离线预演，核对参数、工程副本与授权后再逐批提交。

## 08　通道、审查与制造核验

[pcb-skill](https://github.com/daishuge/pcb-skill) 的离线检查器在 scripts/vendor/review。使用 [机械检查](../scripts/vendor/review/skills/pcb/references/06-mechanical.md) 和 [独立复验](../scripts/vendor/review/skills/pcb/references/02-review.md) 时以用户实际装配和交付要求为准。

- [放置检查器](../scripts/vendor/review/scripts/placement/README.md) 使用中间 board JSON。import_easyeda.py 针对其列出的导出格式，不能假定任意 .eprj3 索引可直接导入。校准单位、孔和旋转后，可单独调用 courtyard_check.py、body_clearance.py、channels.py。
- 要求制造数据检查时用 [验收工具](../scripts/vendor/review/scripts/verify/README.md) 核对 Gerber、钻孔、阻焊、板框、焊盘网络及三维干涉。按各模块实际所需选择依赖，缺少的数据明确记为未验证。
