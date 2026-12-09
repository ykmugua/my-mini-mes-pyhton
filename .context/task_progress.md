# 进度

- 完成程序 manifestHash 改造、列顺序调整、program_code 重命名、程序注册拆分、下载按钮弹窗、访客下载权限与列宽优化。
- 修复程序列表只显示 program_versions 字段、available_program_versions 旧字段 KeyError、勾选旧中文列名 KeyError。
- 修复历史版本为空：迁移 program_versions.program_id 中残留的旧数字主键为 programs.program_code；当前验证返回 PROG-1/v0.0.1。
- 全量测试：`143 passed`。
