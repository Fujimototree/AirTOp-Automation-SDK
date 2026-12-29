# SDK 选用索引

在源码根目录或装好 Python 包后运行。示例使用合成 ID，所有参数可换。先取当前任务用到的函数签名，例如 `inspect.signature(terminal.holding)`。需要看某个旧对象可用 `p.table("SIDLeg").find("ID", key)`，避免把整张表输进对话。

```python
from airtop_sdk import AirTOp, airspace, terminal, schedule, reports
sdk = AirTOp(config_path)
p = sdk.project(job_id)
# 外部已关闭工程可改用 sdk.import_project(path, version="B5", label="study")
# p.clone("variant") 生成独立方案，p.export(new_path) 导出新 PRJ 和同名目录
```

| 任务 | Python | MCP |
| --- | --- | --- |
| 机场、跑道、几何 | `sdk.models.plan_airport(p.id, model)`，`airspace.arc/rectangle/destination/turn_points` | `plan_airport_model` |
| 空域 | `p.airspace(polygons=…, blocks=…, sectors=…)`。用 `airspace.block/sector` 生成列表项。仅画边界可只传 polygons | `plan_airspace_model` |
| 分层抽查 | `airspace.vertical(point, **airspace.read_sectors(p))` | `sample_sector_columns` |
| 航路点、离场、衔接、等待 | `p.terminal(airport=…, waypoints=…, departures=…, corridors=…, holdings=…)`，可分步 | `plan_terminal_model` |
| 进近 | `p.approach(network)`，保存后 `route_audit.check_paths(terminal.read_network(p, auxiliary=ids), expected)` | `plan_approach_network`、`audit_saved_approaches` |
| 跑道依赖 | `p.dependencies(airport=…, runway=…, dd_seconds=…, aa_nm=…, da_nm=…)` | `plan_runway_dependencies` |
| 原生表、样式 | `p.plan(changes)`、`p.edit(callback)`、`p.review(tables=…, layers=…, styles=…)` | `get_object_schema`、`plan_model_changes` |
| 计划 | `schedule.adapt` 返回计划和 CSV 行。要文件用 `schedule.write_csv`，要导入用 `p.traffic(plan)` | `plan_traffic_import` |
| 输出 | `p.outputs(airport=…, watch_id=…)`。选 workload_schema 或 airspace_only 时给同版参考任务 reference_id | `plan_report_settings` |
| 运行、结果 | `p.run()`、`p.status()`、`p.results()`，`reports.delay_bins/delay_workbook/sector_summary/trajectory_segment` | `start_run`、`get_run_status`、`read_results`、`evaluate_run` |

## 可组合输入

```python
preview = p.terminal(
    airport="TEST",
    waypoints=[dict(id="PT1",point=dict(lat=32.0,lon=119.0)),
               dict(id="GATE",point=dict(lat=32.2,lon=119.1))],
    departures=[dict(id="DEMO1",runway="TEST_09",rnav=True,legs=[
        dict(fix="PT1",path="CF",theta_deg=90,fly_type="FlyOver",min_m=600),
        dict(fix="GATE",path="DF",turn="Left",fly_type="FlyBy",max_kt=210)])],
    corridors=[dict(gate="GATE",direction="DEP",inner="PT1",distance_nm=10)],
    holdings=[dict(id="H1",fix="GATE",course_deg=120,turn="Right",
                   min_m=1800,max_m=2400,seconds=60,magnetic_deg=-2)])
```

- 核对预览中的 state、files 和 metadata。仅对 `planned` 的模型或流量预览调用 `p.apply(preview)`。MCP 分别提交 `apply_model_plan` 或 `apply_traffic_plan`。修改后再预览下一步。专用旧版单条程序服务沿用它自己的 apply。
- 经纬度用十进制度或标准 AirTOp 度分秒。投影方位按真北。转弯点由已选几何拟合，不推测实际转弯半径。空域抽样按局部多边形、米制、下含上不含、无条件 In/Out 计算。共边分两侧测。
- Routing 可直接给 external 点名，或给 inner、distance_nm 和可选 offset_deg 生成教学外点。SID 同名点可传独立 leg id。CF 显式指定编码字段。Holding 时间 seconds 或距离 length_nm 二选一，atc_offset_m 仅作明确的教学选项。
- 接续有机动区时在 successor 增加 `vectoring={"from_transition_wpt": "A", "to_transition_wpt": "B"}`。不指定则是普通连接。不要丢失原有条件、非默认参数或其他机动模式。
- 自定义编辑函数接收 batch，`batch.table(kind)` 返回离线副本，支持 find、upsert 和明确的复合行编辑。由 SDK 计算差异，勿在 callback 内另行 save。表结构、引用、条件和剖面按本次改动检查。
- 例：`p.review(tables=["Waypoint","SIDLeg","SID"], layers=["SID"], styles=[dict(kind="SID", id="DEP_BLUE", outline=[35,150,255,255])])`。若主题未指定基础样式，从 Style 中选实际存在的 template。表可见性、地图顺序和 GUI 标签顺序分开核实。

- 按需用 `from airtop_sdk.runtime import open_gui` 和 `open_gui(sdk, new_log_path)` 启动空白 GUI 并捕获控制台输出。用 Open 载入副本。只有明确委托仿真才调用 `p.run()`。
