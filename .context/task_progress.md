# 进度

- 完成程序 manifestHash 改造：数据库列、迁移、API、UI 双文件上传、测试、文档与 xlsx 同步。
- 完成 `program_versions` 列顺序调整：manifest_hash 放 program_version 后，sha256 放 download_url 后；当前库已重建为新版顺序。
- 程序注册页当前运行程序列表和历史版本列表已同步字段顺序。
- 新增程序改为调用发布接口；发布接口改为 program_name + program_version；移除 device_id/product 兼容参数。
- 最新调整：manifestHash 改为必填输入框；上传 manifest JSON 自动回填；后端不再保存 manifest JSON，也无 manifest 下载接口。
- 全量测试：`141 passed`。
