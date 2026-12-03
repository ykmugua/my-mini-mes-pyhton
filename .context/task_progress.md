- 当前阶段：按新版 Excel 统一数据库设计完成；`pytest -q` 为 139 passed。
- 单一库 25 表替代旧三库；README/GLOSSARY/ADR 已同步；生产库尚未重建，服务尚未重启。

- 收尾：统一 25 表改造后全量 `pytest -q` 为 139 passed；已移除 `api/routers/device/test_result.py` 的 traceback 调试输出，并清理根目录 `mesdebug_*` 临时调试产物。

- 物理数据库已按新版 Excel 重建：`data/mes.db` 包含 25 张表；旧活动库 `ProductFlow.db` / `TestReport.db` 及 `-wal/-shm` 已删除，`data/mes.db.bak-before-settings-cleanup` 已按用户确认删除；当前活动库先备份到 `data/backup_before_unified_25_20261202_103314`。

- UI 程序注册页删除按钮文案改为“停用程序/停用版本”；历史版本删除 API 改为按 version_id 操作，返回 disabled/deleted 状态。全量 pytest 139 passed。

- 已按用户要求清空统一库数据：停 8000/8501，备份 `data/backup_before_clear_20261202_104940`，按外键依赖倒序清空 25 张表并重置 sqlite_sequence，重启服务；校验 TABLE_COUNT=25、NON_EMPTY=[]。

- 空库适配：UI 不再隐式生成默认工序；测试报告无数据直接显示空状态。清理残留 steps=1 后所有 25 表为 0。全量 pytest 139 passed；AppTest 验证 product_query/workbench/dashboard/program 均无异常；8000/8501 已重启，NON_EMPTY=[]。

- 针床注册新增表单改为两行四列：第一行针床码/针床名称/识别编号/针床型号；第二行测试单元/启用/备注/占位。测试单元带原生 help 气泡；列表与校验同步支持 unit_count。全量 pytest 139 passed。

- 合并恢复结果：steps=2、devices=5、trays=2、needle_beds=1，foreign_key_check=[]；8000/8501 已重启。

- 工艺路线串行化改造完成，全量 pytest 139 passed；当前业务数据保持 steps=2/devices=5/trays=2/needle_beds=1。

- test-start 自动补心跳修复完成：`tests/test_device_status.py` 5 passed；8000/8501 已重启；实测只调用 test-start 后 `/api/ui/stations/TEST-ICT-1/status` 返回测试中。

- heartbeat/status 修复验证：`tests/test_device_status.py` 5 passed；HTTP 实测 TEST-ICT-1 heartbeat 后 status=空闲；服务已重启。

- 为避免其他页面回归，flow_store.list_overview 同时输出新字段和兼容别名；产品查询 UI 使用新字段，API 同时接受新旧筛选参数但推荐新参数。全量 pytest 139 passed；8000/8501 已重启。

- 产品查询明细 UI 完成：工件流转明细、测试履历、测试报告查询的选中报告与测试明细均按新版表字段展示；隐藏内部 id/workpiece_id/record_id。全量 pytest 139 passed；8000/8501 已重启。

测试报告字段调整完成：UI 不显示 test_no；上传时 component_code 取 componentcode，process_code 优先取当前在制工艺，否则取产品默认工艺；test_long_time/is_final_report 改为 TEXT 并保存上报原文；Excel 设计文档同步；fail_test_steps 在报告查询/履历详情显示；生产库已备份到 data/backup_before_test_fields_text_20261202_160034 并迁移旧数据（6->00:00:06.000，1->true）。

test_record_details.test_result 已改为 TEXT(true/false)：engine、写入、查询、看板失败统计、Excel 设计表同步；生产库备份 data/backup_before_detail_test_result_text_20261202_160550 后将 1/0 迁移为 true/false，重建表并校验外键。全量 pytest 139 passed；8000/8501 已重启。

- 快照来源修订落地：全量 pytest 139 passed；8000/8501 已重启。

上传失败日志定位：在 device/test_result.py 异常分支增加 logging.exception 写入 api.err.log；生产问题因此定位到外键残留。8000/8501 已重启，原报告重传返回 200。

服务日志目录已改为项目内 logs/：scripts/start_all.ps1 的 logDir 从 $env:TEMP/mini-mes-service-logs 改为项目根目录 logs；.gitignore 已有 logs/ 规则；服务已重启并确认日志写入项目目录且 git check-ignore 生效。

step_no/流转端点补全落地：全量 pytest 139 passed；8000/8501 已重启，日志在项目 logs/。

解锁接口修复验证：8000/8501 已重启，/api/ui/workpieces/locked 可读取锁定工件，/api/ui/unlock 实测返回 200。

docs/MES数据库总设计_针床简化版_快照来源修订.xlsx 已同步：flow_product_overview 来源说明、test_long_time/is_final_report/test_result TEXT 修订；补充 flow_product_route_logs.from_step/to_step 的 START/END/LOCK 内置端点语义，以及 test_records.step_no 自动补全来源说明。

- Excel 最终修正版更新：恢复程序主数据与可信链（programs/program_versions/program_bindings/program_pull_logs/program_status_logs），process_step_resources.program_id 恢复；test_records.program_version_id 恢复；test_record_details.measure_value 补充；设计总览改为25张表；ID规则说明为内部 devices.id + 外部 device_code。

22 表新版适配全量测试 `pytest -q`：139 passed，1 warning（Starlette httpx deprecation）。
