- 当前阶段：FastAPI 路由按调用方分组、当前在制表 active_products 接入、产品流转历史与当前态分离、托盘解绑语义、看板时间/数据源规则、文档整理与 onboarding。
- 路由分组：routers/device 为设备接口，routers/ui 为 UI 接口，routers/common 为双方共用；旧 routers/*.py 仅 re-export；URL 保持不变。
- active_products 维护当前在制产品；ProductFlow.db 的 product_overview 与 F_<barcode>_<hash> 作为当前总览/历史体系保留；解绑写历史、清当前在制、不清测试数据。
- V1.3 上报 x-device-sn 是设备号，必须等于请求体 station，不是 barcode。
- 看板卡片测试数据固定来自 TestReport.db report_index_<step>；时间为空默认当日 00:00 至现在；设置范围后按范围筛选；无 station_summary 记录也渲染统计。
- 新增文档 docs/PROJECT_ONBOARDING.md，README 已链接。
- 全量测试最近一次：109 passed。

- 产品进站校验接口验收新增 `tests/test_workpiece_check_in.py`，覆盖成功只读、产品不存在、锁定、FAIL、工序不匹配、治具/托盘型号不匹配、工序资源缺失、参数错误。当前全量测试 133 passed。

- 收尾完成：`products` 两列、`devices.step_no` 已从代码/种子/当前数据库移除，缺失表自动补建；全量测试 134 passed。

- `products` 旧字段已删除、`devices.step_no` 已删除，当前 `data/mes.db` 表结构已重建且缺失表已自动补建。全量测试 135 passed；历史在制记录 `345` 的 `next_step` 已从 2 修正为 END。

- 回归测试新增“失败终态下线后解锁不重新出现在在制产品”；全量测试 136 passed。

- 解锁页支持选择锁定产品和解锁后工序；提供“执行解锁”和“解锁并重新入站”。普通解锁不会重新插入 active_products；重新入站复用手动入站接口。全量测试 136 passed。

- GLOSSARY 新增“已锁定工件”，避免使用“锁定产品/被锁定的产品”。全量测试 136 passed。

- 更新测试后全量 136 passed，覆盖产品/载具结束当前在制后 ProductFlow 总览与 F_* 仍可查询。

- GLOSSARY 新增“载具占用”：载具在 `active_products` 中有在制工件或占用仓位时为准；整盘无在制记录才空闲。回归测试 137 passed。

- 回归测试更新：入站成功后载具输入框应为空，重扫同载具可重新启用条码输入。全量 137 passed。

- 当前 ProductFlowV2 迁移结果：overview 16、route 94、lock 29；全量 137 passed。

完成三库拆分与生产库迁移：备份目录 `data/backup_pre_final_split_20261130/`；`mes.db` 已移除流转/测试分组表；`ProductFlow.db` 现有 active 2、workpieces 3、unlock_logs 1、overview 16、route 94、lock 29；`TestReport.db` 现有 test_reports 3、test_results 3、station_summary 2。删除 `ProductFlowV2.db` 后 8000/8501 已重启；新增分库回归测试，全量 139 passed。

完成 F_* 兼容清理：生产库 F_* 表 0 张，flow_table 列 0 个，product_route_log 103 条，product_lock_log 31 条，product_overview 16 条；全量测试 139 passed。

完成多载荷单件释放修复，全量测试 140 passed，8000/8501 已重启。

完成 TestRecord/TestRecordDetail 存储重构，旧测试报告分表已清除，全量测试 140 passed。

完成 TestRecord.StepNo 去除，生产库已自动删列并保留数据，全量测试 140 passed。

完成 TestReport.db 两表收敛：生产库表仅 TestRecord/TestRecordDetail，全量测试 140 passed，8000/8501 已重启。旧表备份在 data/backup_before_two_tables_20261201/。
