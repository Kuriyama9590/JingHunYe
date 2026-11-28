// 全局配置文件 —— 小程序里唯一需要经常改的文件
//
// USE_MOCK = true  : 使用内置模拟数据，无需后端即可预览
// USE_MOCK = false : 请求经过校验的真实数据快照后端
//   BASE_URL 是开发用服务器地址；正式上线需配置合法 HTTPS 域名
//   开发者工具里记得勾选：详情 -> 本地设置 -> 「不校验合法域名...」
const USE_MOCK = false;
const BASE_URL = "http://127.0.0.1:8000";

module.exports = { USE_MOCK, BASE_URL };
