# 布线、铺铜和装配

按阶段取用 design 技术库的特定脚本与参考。用公共 scripts/library.py design scripts/<文件> 查询绝对路径，运行前查看 --help 和相应输入约定。以真实设计约束和数据手册为准。上游教学流程、 0.5 mm 等示例数值均不设为当前板默认。

## 布局反馈

- 以 layout.py 输出为基础。只有需要比较且允许调整时，用 plan_group_placement.py 试摆，未布铜的双层几何可用 anneal_board_placement.py 对照候选。检查关键焊盘、机械包络、插拔空间与真实试布。库入口见 references/board-lab.md、competitive-workflows.md。
- 局部受阻使用 plan_routable_placement.py、plan_slot_assignment.py 或 review_pad_escape.py，保留原位对照与位移预算。离线试布不能写回。固定项、已布走线和未授权网络不得随候选修改。tidy 默认只看建议，--apply 必须同时有 move 和 tidy 许可及完整移动清单。
- 发现差分出口、去耦、热回路或参考面问题，先检查关键脚及过孔，再判断更换层、移动或改变分区。通道不足、封装位号不完整、目标冲突要保持可见。

## 路由与回流

1. 只有 routing 任务允许布线。先冻结实际铜、规则、机械条件和不可动项。按本板约束保护关键出口，考虑细间距扇出、电源回路、时钟、差分和参考层，再安排普通信号。不要套用固定布线顺序、全局删线、自动加地孔或电源着色。
2. 参考 references/whole-board-routing.md、local-routing.md、pairs-power-ipc.md。plan_board_routes.py 规划整板候选，plan_local_route.py 做局部双层避障，plan_pair_channel.py 与 review_pair_paths.py 检查差分路径。未确认叠层时不能承诺受控阻抗。遇到失败保留已布铜，按阻塞物局部调整。在预算内恢复最好已核验版本。
3. 仅按已核准的网络与层更新铜区，核对真实填充与孤岛，测热焊盘和割裂的回流路径。build_ground_plane.py 仅生成候选。用 review_power_geometry.py、audit_power_path.py、check_reference_projection.py 或 study_power_dc.py 核对适用项。未测的内层、过孔分流、载流和温升需单列。
4. 重新回读线宽、过孔、铜形状和网络。用 check_route_readback.py 复核前后变化，check_critical_routes.py 核心网络专项复核。最终导出可用 check_copper_connectivity.py 对照实际 Gerber 与独立焊盘预期，另按[交付核验](../../lceda-workflow/references/inspection.md)检查制造包。几何、电气、机械和制造分别给结论。
