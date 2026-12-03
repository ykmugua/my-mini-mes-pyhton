# 系统框架设计

## 一、架构图

```mermaid
flowchart LR
    A["测试机台"] -->|HTTP POST 上报| C["FastAPI 接入层"]
    A -->|HTTP GET/POST 查询与变量读写| C
    B["工位操作员"] -->|访问页面| D["Streamlit 界面层"]
    D -->|HTTP 查询/修改| C
    C -->|函数调用| S["services / application / domain"]
    S -->|调用 Repository| E["Repository 数据访问层"]
    E -->|SQLAlchemy Core| F["SQLAlchemy Engine"]
    F -->|执行 SQL| G[("SQLite<br/>data/mes.db（21 表统一库）")]
```

## 二、分层说明

| 层级 | 组件 | 职责 |
| --- | --- | --- |
| 接入层 | FastAPI | 同时服务设备和 UI：设备接口在 `routers/device`，UI 接口在 `routers/ui`，双方共用接口在 `routers/common` |
| 界面层 | Streamlit | 内部管理工具；只通过 `ui/client.py` 经 HTTP 调 FastAPI，不直接访问 Repository 或数据库 |
| 服务层 | services | 业务入口、输入校验、异常转换 |
| 用例层 | application | 多步骤业务编排：测试上报、入站、解绑、解锁、程序状态 |
| 领域层 | domain | 少量纯业务规则：程序可信、联锁放行、工件状态机；不承载流程卡控或外部状态查询 |
| 数据访问层 | Repository | 唯一写 SQL 的地方，用 SQLAlchemy Core 构造语句 |
| 存储适配层 | SQLAlchemy Engine | 连接管理、方言适配、WAL / busy_timeout 等 SQLite 参数 |
| 存储层 | SQLite | `data/mes.db`，21 张正式表，统一保存主数据、流转与测试报告 |

## 三、核心原则

1. **FastAPI 同时服务设备和 UI**：路由按调用方分为 `routers/device`、`routers/ui`、`routers/common`，但 URL 保持稳定。
2. **Repository 是唯一写 SQL 的地方**：上层不感知 SQLAlchemy。
3. **Streamlit 只能经 HTTP 访问 FastAPI**：UI 不允许直接 import Repository、engine、SQLAlchemy 或 sqlite3。
4. **设备负责上报，操作员负责维护**：设备上报测试/程序状态；主数据、入站、解绑、解锁等由操作员通过 Streamlit 触发。
5. **换数据库主要影响底层**：连接配置和 Repository 内部变化，其余层不变。
6. **新增卡控按性质归位**：请求头/schema 校验放 API，查注册/查次数/查占用放 services/application，幂等查重放 application/repositories，纯稳定业务规则才考虑放 domain。

## 四、数据库约定（补充）

测试数据、产品流转与主数据统一存储于 `data/mes.db`，通过代理键关联，并通过业务编号/名称快照保证历史可追溯。详细约定见：

- [测试报告数据库约定](../DatabaseConventions/测试报告数据库约定.md)：统一 `test_records` / `test_record_details`，通过 `workpiece_id` 关联工件，并保存组件、工艺、工序、设备、针床和程序版本的内部 ID 与业务快照。
- [产品流转数据库约定](../DatabaseConventions/产品流转数据库约定.md)：`flow_active_components`、`flow_product_overview`、`flow_product_route_logs`、`flow_product_lock_logs` 维护当前在制、流转快照、流转历史和锁定历史。

当前代码已按上述约定实现；`steps.id=1/2/3` 分别作为 START/LOCK/END 内置流转端点，业务工序从 4 开始。
