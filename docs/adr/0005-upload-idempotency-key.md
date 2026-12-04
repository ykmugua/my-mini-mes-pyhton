# 测试报告上传幂等键

测试报告上传使用 `barcode + testexecutetime + devicecode + testlongtime` 作为业务幂等键，并落库为 `test_records.test_no`。设备重发同一业务幂等键时，系统判定为测试报告重复并返回上传失败；系统不依赖自定义请求头或数据库自增主键去重，因为协议层需要跨进程、跨重试稳定识别同一份报告。
