# 接口行为说明

### V1.3 上传接口要点（2026-11-18）

- 路径：`POST /api/v1/test-results`（机台）；旧 `/api/test-result` 保留供内部。
- 请求头必填：x-device-sn（须==payload.barcode）、x-timestamp、x-request-id（幂等键，重试复用）。
- 明细字段名是 `LowerValue`（JSON 示例为准）。
- 业务码：0 成功 / 40001 参数错误 / 40003 SN 不匹配 / 409 冲突 / 50000 内部错误。
- 服务端不解析数值/布尔/时间字符串（协议层）；内部入库仍复用 services.report_test_result 做可信性判定。

- Streamlit 工位操作台的手动入站标签采用按需渲染。控件离开渲染树时默认会丢弃 widget state，因此产品型号、每行数量、载具输入、动态条码输入和启用复选框均使用 `persist_state="session"`，以便切换标签后恢复现场输入。显式“清空输入”仍通过回调重置批次状态。

- 主数据种子文件支持环境变量 `MES_MASTER_SEED_FILE` 覆盖；测试用 `tests/fixtures/master_data.json`，生产/开发默认用 `src/py_server/master_data.json`。

- 新增只读设备接口 `/api/workpiece/check-in`：device router 接收严格小写字段 barcode/station/fixturecode/traycode；application/workpiece_check_in.py 编排只读校验；repositories/workpiece_checkin_repo.py 承载所有 SQL。业务失败为 HTTP 200 + success=false/code=400，参数格式错误 422，内部异常 500。复用 InterlockPolicy、ProgramTrustPolicy 和现有程序绑定/前道 PASS 规则。接口不写 active_products、不写 ProductFlow、不改测试报告。

- 测试报告上传的工序切换只由 `isfinalreport=true` 触发；`false` 只入报告/结果，不改变产品当前工序或流转状态。终态切换按 `process_routes.success_next_step/fail_next_step`，成功切到下一工序时 `active_products.current_step` 同步为下一工序；终态则自动解绑整盘。

- 最终报告 `isfinalreport=true` 才触发工序切换；成功后 `active_products.current_step` 更新为路线 `success_next_step`，同时按“新的当前工序”再查下一次成功下站写入 `next_step`。例如 MAX-TEST 工序 1 通过后应为 `current_step=2, next_step=END`；`isfinalreport=false` 不切换工序。

- 工件解锁不再无条件 upsert `active_products`：只有产品原本就在当前在制表中时才同步更新；已因 FAIL/LOCK/END 下线的工件解锁后仍保持不在制，只更新工件锁状态和 ProductFlow 历史。新增 `active_product_repo.get_active()` 精确查询。

- `product_flow_store.create_inbound()` 对已有 `product_overview.barcode` 改为更新而非重复插入，修复解锁后重新入站触发唯一索引 500。回归覆盖“失败下线 → 解锁 → 重新入站”。全量测试 136 passed。

UI 解锁数据链路：`GET /api/ui/workpieces/locked` 现在合并 ProductFlow `workpieces` 工件锁与 `product_overview.board_status='lock'` 流转锁；两类锁定都可执行解锁，并写 `unlock_logs` + `product_route_log`。`GET /api/ui/product/active-products` 读取 `ProductFlow.db.active_products`，不再读取 `mes.db`。

GET /api/ui/product/flow-details 现在使用 barcode 查询参数（原 flow_table 已删除），返回字段不含 flow_table。

V1.3 测试终态（isfinalreport=true 且 LOCK/FINAL）现在只释放条码对应的当前在制工件；同载具其他工件不受影响。手动载具解绑仍然是整盘动作。

TestReport.db 新表字段使用用户指定大小写（Id/TestNo/...），查询仓储把新字段映射为 UI 既有小写结构，避免改 UI/API 入参。旧表数据按用户要求直接删除，不做迁移。

GET /api/ui/product/report-query 仍接受 step_no 参数，但 TestRecord 不再存储 StepNo；筛选由查询层从明细 TestStep（如 S1_01）推导。

POST /api/device/test-start 的状态不再写入数据库，仅在当前 FastAPI 进程内记录，并影响 /api/ui/stations/{device}/status 显示；服务重启后该状态清空。

- 旧别名 `with_product_flow_conn` / `with_report_conn` / `get_details_engine` / `get_product_flow_engine` / `get_report_engine` 已从生产代码移除，统一使用 `with_conn` / `with_read_conn` / `get_engine`。

- UI 适配新版统一库：测试报告查询/详情与履历统一改用 test_records 新字段（id/barcode/component_code/station_code/fixture_code/tray_code/program_name/program_version/test_execute_time/test_long_time/result/is_final_report/fail_count/fail_test_steps），明细改用 test_record_details 的 snake_case 字段；report-filter-options 不再返回 db_name / 默认库，改为 source_table 与新筛选键。

- 工艺路线收敛为串行有序工序：API `/api/ui/master` 的 process_routes 仅返回 id/process_code/sequence_no/step_no/created_at，不再返回 success_next_step/fail_next_step；UI 工艺详情改为“顺序号 + 工序”，下一工序由 sequence_no 顺序推导。

- 设备状态接口说明：`/api/device/test-start` 只更新进程内测试中状态；看板状态优先级为 禁用 > 离线 > 测试中 > PASS/FAIL > 空闲，因此心跳超时会覆盖测试中。已将 `record_test_start` 改为顺带刷新 heartbeat，调用 test-start 即使未单独 heartbeat 也立即在线并测试中。

- 修复测试报告明细读取 422：接口 `/api/ui/product/report-details` 参数由旧 `table: str(min_length=3)` 改为 `record_id: int(ge=1)`，UI client 同步传 `record_id`；避免 test_records.id=1 被长度校验拦截。全量 pytest 139 passed；8000/8501 已重启。

- 产品查询适配新版表：工件流转查询列表改为 flow_product_overview 新字段展示（barcode/product_model/process_code/flow_status/current_step/next_step/tray_code/tray_slot/last_test_result/last_test_device_id/last_test_at/last_event_type/last_event_note/updated_at），隐藏 id/workpiece_id；筛选条件改为 barcode/product_model/process_code/tray_code/tray_slot/flow_status/current_step/last_test_device_id。测试报告筛选与列表沿用 test_records 新字段。

- 产品查询明细适配完成：flow-details 仅返回 flow_product_route_logs 新字段；report-index/report-query 返回 test_records 正式字段并额外带 record_id 供详情接口调用，不在 UI 表格显示；report-details 仅返回 test_record_details 正式字段。

- flow_product_overview 快照来源按新版 Excel 修订：last_test_result/last_test_device_id/last_test_at 取该工件最新 test_records（按 create_time + id 排序），last_event_type/last_event_note 取最新 flow_product_route_logs（按 occurred_at + id 排序）。测试报告上传后与写入流转事件后均刷新快照；不改表结构、不重建现有数据。

step_no/from_step/to_step 语义补全：test_records.step_no 优先取当前在制 current_step，其次 flow_product_overview.current_step，再按产品默认工艺第一道工序；入站事件 from_step=START，to_step=首工序；测试成功 to_step=下一工序或 END，测试失败 to_step=LOCK，from_step=当前工序。START/END/LOCK 作为内置流转工序自动写入 steps（enabled=0、remark=内置流转标记，不显示），并从 list_steps 中过滤。历史数据不回填。

- `GET /api/program` 返回 `manifest_hash`、`manifest_url`，以及压缩包 `sha256`。
- `POST /api/program/status` 以 `manifest_hash`/`manifestHash` 作为程序指纹上报；`sha256_ok` 仅表示设备自检/下载完整性结果。

- `POST /api/ui/program/publish` 请求字段：`program_name`、`program_version`、`manifest_hash`、`version_description`、`enabled`、`file`。不再接收 manifest 文件，也不再返回 `manifest_url`。
- `GET /api/program` 返回 `manifest_hash`，不再返回 `manifest_url`。

- 程序注册页下载链接点击后应访问 FastAPI 的 `/programs/{filename}`，不是 Streamlit 8501；设备端 `/api/program` 仍返回完整绝对下载地址。

- 2026-12-11 起 API 路由直接导入服务子模块：联锁/测试使用 `services.operations`，设备控制/看板使用 `services.dashboard`，程序使用 `services.programs`，业务异常从 `services.common` 导入。全量测试 157 passed。

- `/api/ui/dashboard/statistics` 新增字段：`range_metrics`、`products`、`failures`、`failure_records`、`failure_by_device`、`production_rows`；`devices[*].daily` 与 `products[*].daily` 提供子维度每日趋势。全量测试 158 passed。
