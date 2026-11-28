// API 请求封装：自动在 mock 模式和真实后端之间切换。
// 页面永远调 getSummary()/getRoles()/getRoleDetail()，不用关心数据从哪来。
const { USE_MOCK, BASE_URL } = require("./config");
const mock = require("./mock-data");

function request(path) {
  return new Promise((resolve, reject) => {
    wx.request({
      url: BASE_URL + path,
      method: "GET",
      timeout: 8000,
      success(res) {
        if (res.statusCode === 200) resolve(res.data);
        else reject(new Error("HTTP " + res.statusCode));
      },
      fail: reject,
    });
  });
}

function getSummary() {
  if (USE_MOCK) return Promise.resolve(mock.summary);
  return request("/api/summary");
}

function getRoles(side, sort) {
  if (USE_MOCK) {
    const list = (mock.roles[side] || []).slice();
    list.sort((a, b) => (b[sort] || 0) - (a[sort] || 0));
    return Promise.resolve({ side, sort, count: list.length, roles: list });
  }
  return request(`/api/roles?side=${side}&sort=${sort}`);
}

function getRoleDetail(roleId, side) {
  if (USE_MOCK) {
    // mock 只准备了一套趋势/段位演示数据；头部统计替换为点击角色的真实榜数据
    const all = [].concat(mock.roles.hunter, mock.roles.survivor);
    const hit = all.find((r) => r.role_id === Number(roleId) && (!side || r.side === side));
    const base = JSON.parse(JSON.stringify(mock.detail[1]));
    if (hit) {
      base.role_id = hit.role_id;
      base.name = hit.name;
      base.side = hit.side;
      base.stats = {
        picks: hit.picks, wins: hit.wins, ties: 0,
        pick_rate: hit.pick_rate, win_rate: hit.win_rate,
      };
    }
    return Promise.resolve(base);
  }
  return request(`/api/role/${roleId}?side=${encodeURIComponent(side)}`);
}

module.exports = { getSummary, getRoles, getRoleDetail };
