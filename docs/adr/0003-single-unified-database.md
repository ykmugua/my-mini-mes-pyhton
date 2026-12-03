# 单一统一 SQLite 数据库

项目不再按 MES、Flow、Test 分成 `mes.db` / `ProductFlow.db` / `TestReport.db`，而是全部落到 `data/mes.db`，按最终修正版 Excel 的 22 张正式表划分 MES 主数据、Flow 流转与 Test 测试三个逻辑模块。这样可以让外键约束覆盖工件、在制、流转与报告之间的真实关系，避免多库写入顺序、跨库一致性和旧表兼容带来的维护成本；旧库与旧表不保留兼容路径。
