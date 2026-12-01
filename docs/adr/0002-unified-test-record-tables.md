# ADR 0002：统一测试记录表结构

- 状态：已接受
- 日期：2026-12-01
- 决策人：项目所有者

## 背景

现有 `TestReport.db` 使用按工序分表的 `report_index_<step_no>` 与按工件分表的 `SN_<step_no>_<barcode>_<hash16>` 保存测试报告和测试明细。该结构适合按工序隔离，但主表与明细之间缺少显式外键，失败步骤信息也分散在内部字段中。

## 决策

在 `TestReport.db` 中建立两张统一表：`TestRecord` 与 `TestRecordDetail`。`TestRecord` 每次测试写入一行，`TestRecordDetail` 每个测试步骤写入一行，并通过 `RecordId` 关联到主表 `Id`。主表保存 `FailCount` 与 JSON 数组格式的 `FailTestSteps`，列表展示失败信息时无需读取明细表。

旧 `test_reports`、`report_index_*`、`SN_*` 表的数据不迁移，删除旧数据；测试记录历史以新表为准。

## 理由

- 明确主子表关系，保证一条测试记录的明细归属清晰。
- 失败步骤冗余到主表，简化测试记录列表查询。
- 同一工件允许多次测试，历史记录不覆盖。
- 保持单一 `TestReport.db`，不新增数据库访问框架。

## 后果

- 测试报告写入与查询需要围绕新表调整。
- 旧测试数据会被清除，切换后无法通过系统查询历史旧报告。
- 数据库表严格按字段清单建立；测试工序筛选如仍需保留，由查询层根据测试明细中的 `TestStep` 推导，不在 `TestRecord` 中额外存储 `StepNo`。
