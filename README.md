# AirTOp Automation SDK

用 Python 批量编辑 AirTOp 工程副本、校验进离场网络、运行流量实验、解析仿真结果。MCP 服务和 Python API 共用建模、事务与执行代码。

[部署](DEPLOYMENT.md) · [接口索引](skills/airtop-automation/references/sdk.md) · [建模 Skill](skills/airtop-automation/SKILL.md) · [示例](examples/)

## 快速开始

在仓库根目录使用 Python 3.12 或更高版本。两个示例使用合成数据，可离线运行。

```powershell
python -m pip install .
python examples/terminal_study.py
python examples/audit_routes.py
```

## 编辑工程

按[部署说明](DEPLOYMENT.md)配置 AirTOp。导入时将已关闭的 `.prj` 和同名数据目录复制到工作区。以下示例只预览一个圆形边界。

```python
from airtop_sdk import AirTOp, airspace

sdk = AirTOp("config.local.json")
project = sdk.import_project("input/demo.prj", version="B5", label="study")
points = airspace.arc({"lat": 31.0, "lon": 118.0}, radius_nm=20, start_deg=0, sweep_deg=360)
preview = project.airspace(polygons=[{"id": "TMA", "points": points}])

if preview["state"] == "planned":
    for change in preview["plan"]["files"]:
        print(change["relative"], change["bytes"])
```

核对差异后执行 `project.apply(preview)`，再用 `project.export("output/study.prj")` 导出。提交时校验输入快照，拒绝过期计划。写入失败时回滚。

| 模块 | 能力 |
| --- | --- |
| [空域](airtop_sdk/airspace.py) | 圆弧、外框、扇区分层、In/Out 管辖范围抽查 |
| [进离场](airtop_sdk/terminal.py) · [路径检查](airtop_sdk/route_audit.py) | SID、ApproachLeg、Routing、Holding、分支和合流检查 |
| [跑道依赖](airtop_sdk/runway.py) | DD、AA、DA、AD 间隔及尾流矩阵 |
| [航班计划](airtop_sdk/schedule.py) · [实验](airtop_sdk/experiments.py) | 走廊映射、机号轮转、场景克隆、串行仿真 |
| [输出配置](airtop_sdk/outputs.py) · [报表](airtop_sdk/reports.py) | 事件监控、扇区负荷、航迹截段、延误统计和 Excel 图表 |

自定义对象用 `project.plan(changes)`。复合字段和变长表记录用 `project.edit(callback)`，沿用相同的预览与提交流程。

## MCP 与测试

```powershell
python -m pip install ".[mcp,charts,excel]"
python -m unittest discover -s tests
airtop-mcp --config config.local.json
```

MCP 使用 stdio。运行仿真需要独立的 AirTOp 运行目录、Java 和授权环境。B5 支持建模与批处理，B54 限离线检查和部分表编辑。

仅用于教学和仿真研究。[许可证](LICENSE) · [贡献指南](CONTRIBUTING.md)
