# ADR-0007 程序内容指纹与下载完整性校验分离

## 状态

Accepted

## 背景

程序上传过去只有压缩包 SHA256，设备端无法区分“压缩包下载不完整”和“程序内容已经变化”。有时打包时间、压缩参数或归档顺序变化会改变压缩包 SHA256，但程序文件本身没有变化；反过来，仅依赖压缩包 SHA256 也会把不同归档内容误判为同一程序。

## 决策

程序发布必须提供程序压缩包和 `manifestHash`。`manifestHash` 来自 `manifest-sha256.json`，由 UI 在上传 JSON 时解析并回填到必填输入框，后端只保存 `program_versions.manifest_hash`，不保存 JSON 原文件。`program_versions.sha256` 只作为压缩包下载完整性校验值。`/api/program` 返回压缩包下载地址、压缩包 SHA256 和 manifestHash；设备端比较本地 `manifestHash` 决定是否更新，不依赖 MES 提供 manifest 文件下载。`/api/program/status` 以 manifestHash 作为程序指纹上报。

## 后果

设备端升级判断不再受压缩包打包差异影响，下载后的完整性仍可用 SHA256 校验。旧库需要补 `program_versions.manifest_hash` 列；未发布 manifestHash 的历史程序版本无法参与新的程序指纹判断。