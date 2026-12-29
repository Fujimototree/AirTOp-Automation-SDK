# 单跑道方向建模

以目标机场的有效航图、程序编码表和运行细则为准。核对生效日期、跑道方向、程序族和续页。将公布限制、模型假设、未决参数分列。分步执行时只补齐当前阶段需要的输入。

## 执行边界

| 操作 | 写入范围 | 验收依据 |
| --- | --- | --- |
| 边界建模 | Polygon | 顶点、圆弧、闭合与共边 |
| 管制空域 | SectorBlock、ATCSector、RadarController | 分层归属、间隔、控制员任务、垂直视图 |
| 离场 | Waypoint、SIDLeg、SID | 独立点序、跑道关联、转弯与限制 |
| 进场与进近 | ApproachLeg 及连接 | 路径集合、接点引用、Final、机动区 |
| 航路衔接与等待 | Routing、Holding | 方向、去重、等待侧与同点约束 |
| 跑道运行 | RunwayDependency、适用的平行跑道组合 | 前后机关系、触发事件、间隔单位 |

从已有工程续接时，记录工程修订、方向、已验收对象、本次终点及遗留警告。中断后反读目标 ID，确认上一次计划是否已应用。工程修订变化后重新生成计划。用户自行验收时保留对应视图和表页。

- 读取 `get_modeling_contract`。使用能表达目标语义的专用计划。其余字段按[原生对象接口](native-objects.md)核对持久化列、复合列头及引用。检查预览中的对象和引用，再用 `apply_model_plan` 应用对应计划。
- GUI 保存、外部写入与运行串行执行。B5 用 Ctrl+T 搜表，必要时选 All。按操作顺序保留已用页签，Ctrl+M 管理图层。可用 `table.Table.<对象>.visible` 保存表页可见性。需要持久化时重开确认。
- Ctrl+K 检查新增错误和警告。对图、对象反读、静态检查、运行证据分别记录。修复后只复核受影响的对象、视图及下游引用。

## 1　场面与 Polygon

已有场面先核对跑道和最近一次检查结果。备份时成对保存 PRJ 和同名数据目录。对 MCP 管理的项目可用 `clone_project`。新建时按 Airport → BaseRunway → 安全区 → Runway → AirportController 核对坐标、端点、长宽、磁差与方向。

按边界顺序填写 Polygon 的 `LocationList`，或用 New → Airspace → Polygon。核对经纬度顺序、弧心、半径、扫向和闭合。共边复用坐标，离散圆弧记录采样间距。检查自交、缝隙及弧线极值。需要模拟外框时，用略大于全部边界的矩形，单列其覆盖范围与高度依据。

只建边界时，B5 的 `plan_airspace_model` 可传空的 `blocks` 和 `sectors` 数组。预览只应包含 Polygon。

## 2　扇区与管制责任

1. 将平面边界映射到 SectorBlock。逐块核对上下界、单位、高度基准及边界包含关系。相同 Polygon 可对应多个高度层。
2. 空域计划的块参数为 ID、Polygon 和高度。水平、垂直间隔需要核对原生列。下例展示 `plan_model_changes` 的单条 `changes` 项。目标 ID 为合成示例，间隔取本次研究设定。先确认目标块存在，写入后按单位反读。

   ```json
   {"object_type":"SectorBlock","key_field":"ID","object_id":"SYN_BLOCK","fields":{"MinLateralSeparation":"5NM","MinVerticalSeparation":"1000ft"}}
   ```

   示例换算为 9260 m 和 304.8 m。不得把表内默认值当成已设定的间隔。

3. 在 ATCSector 的 `SectorBlockList` 中用 In 纳入本体，用 Out 扣除由其他扇区负责的体积。外框扣除内部管辖块。配置并存时核对第三列 Configuration 及激活条件。相同配置下，每个受控体积应恰有一个责任扇区。代管关系单独记录，避免重复建块。
4. `plan_airspace_model` 按 `controller_id` 创建或合并 RadarController。反读已有归属、启用状态及任务表。手工流程可用 Ctrl+F9 生成，已有对象避免重复生成。保存失败时先检查实际落盘状态。
5. 打开 View → Sector vertical view，Object Type 选 ATCSector，勾选 Overlaps。在内嵌区、共边两侧、独立区及外围抽取代表点，分别检查高度交界及上下两侧。红色标记用于定位重叠，覆盖空洞需单独查。

## 3　Waypoint → SIDLeg → SID

一个跑道方向可有多条 SID。按方向分工程时，从同一场面及空域基线派生副本。若同一工程配置多个方向，核对互斥模式和实际生效条件。

- **表格录入**　先导入航路点坐标，再按离场图和编码逐行建立 SIDLeg。保留同址不同名的公布点。**图层绘制**　使用 New → Airport → SIDLeg 依次选点，随后核对原生属性。
- **航段语义**　逐行核对 SIDLegType、Waypoint、Course、Theta、PointFlyType、TurnDirection、高度、速度及条件。区分 TF 跟踪至定位点、CF 按指定航迹到点、DF 直飞至点。按编码和目标表定义填写角度。同一定位点在不同程序中的飞越、旁切或限制可能不同。
- **独立程序**　各 SID 单独按飞行顺序填完整的 SIDLegList，检查 Active、RNAV、Airport、RunwayList 和末点 DepartureFix。不要按走廊合并 SID 或套用进场实虚线规则。
- **转弯**　离场图层单显为蓝色。核对飞越位置、切入方向、转弯侧和切出方向。需要拟合时沿弯布设辅助点，保留公布点与限制，并标明原语义和拟合范围。直线 TF 插点不能拟合转弯，拟合弧也不能据此标为 RF。出口衔接警告留到第 5 步复核。

## 4　从 Final 反推 ApproachLeg

1. 按[航图核对流程](chart-modeling.md)将标准进场图与同方向仪表进近图配对。独立列出每条入口至 FAF 的点序、转向、IAF／IF／FAF、限制和分支条件。将正常路径、等待、复飞分开。接点要同时核对对象 ID、坐标、入边和出边。线条交叉、邻近或航迹落地都不能证明接通。
2. 先建 Final 内部实线，通常从 IF 至 FAF，保留中间公布点。`ToRunway` 指向目标方向。其他段通过 `ToLegList` 指向下游。沿连接向上游倒推，箭头始终沿飞行方向。用 ApproachLeg 覆盖进场与进近时，避免重复叠加同一套 STAR。
3. 段内 `WaypointList` 为实线，段间 ToLeg 为虚线。统一处理合流与分流，检查重复实线、反向共线和同边实虚冲突。只有方向、端点、航径和限制一致时才复用逻辑段。按需使用契约中的 `point_overrides` 保留分段限制。
4. B5 每段至少两个内部点。无法满足分段和连接约束时，在已确认的直段内增加辅助断点，重新分配实虚线。保留原端点、限制归属和插点依据。逐条检查高度与速度区间、标称值、跨段下降和减速可行性，保留允许的平飞段。
5. 配置机动区时核对 `Manoeuvre = Vectoring`、上游 `FromTransitionWPT` 和下游 `ToTransitionWPT`，检查边界、共边、出入口和可用高度。普通网络写入器只支持直接 None 连接。Vectoring 走已核实的原生流程，不能用 None 回写。
6. 用 `audit_approach_paths` 比较网络与独立预期的 `name / fix_ids / runway_id`。按跑道和点序查缺路、多路、断点和环路。相同点序别名单列。工具检查传入的网络，落盘后需从实际对象反读。参见[合成分支示例](../../../examples/audit_routes.py)。

## 5　Routing 与 Holding

- 先按机场、走廊口、方向建立唯一 Routing。同向多条程序共用一个走廊衔接。离场按机场 → 出口 → 外点，进场按外点 → 入口 → 机场。分别核对 Structure 和起讫机场。外部模拟点与公布点分列。
- 再建 Holding。沿航图箭头核对一整圈，检查定位点、LegCourse、磁差、入航、出航、转向、所在侧、时间或距离、限速及高度。不能用 Routing 的内外方向判断等待转向。
- ALT by ATC 保留条件。仅在研究明确指定高度偏移量时，才按最低高度加偏移量选值。若要求严格低于上限，触顶或超界时须在合法区间内另选并记录假设。公布定高单独处理。
- 启用同点 Holding 后复查所有引用它的进场段，尤其是 B5 对同点高度上下限的一致性检查。复核前后段下降趋势。硬约束冲突时记录来源，不为消除警告放宽限制。等待定义、触发和释放分别验证。

## 6　RunwayDependency

按前机 → 后机读取。单跑道同向运行时，Runway 和 ConstrainedByOther 均指向目标方向。核对 Active、IsCrossing、Configuration 及尾流矩阵的前后机次序。间隔值取自研究条件，区分时间、距离与跑道占用规则。

| 顺序 | 字段 | 核对事件 |
| --- | --- | --- |
| 离 → 离 | DepAfterDepFromOther | 若以 Start Take Off 计时，不能换成 Lift Off |
| 进 → 进 | ArrAfterArrToOther | 核对前机接地时的间距判定 |
| 离 → 进 | DepBeforeArrToOther | 核对离场机开始起飞和进场机捕获跑道的先后关系 |
| 进 → 离 | DepAfterArrToOther | 核对前机脱离跑道与后机开始起飞的关系 |

## 7　平行跑道与交付检查

按 BaseRunway 判断是否存在两条适用的独立平行跑道，再按运行模式配置 StaggeredRunwaySeparation。同一物理跑道的两个方向不构成平行跑道组合。

按目标方向单显 SID、进场与进近、等待，再叠合总览。进场用红色，与蓝色离场分开检查。对准图幅和朝向，放大交接点及转弯处，记录图号、点序、对象引用、箭头、限制和差异。保留实际使用的表页，汇总最近一次 Check 结果及待核项。

建模到此结束。需要流量或运行时按[实验流程](course-experiment.md)继续。
