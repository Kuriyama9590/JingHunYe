const api = require("../../utils/api");

Page({
  data: {
    roleId: null,
    detail: null,
    maxTrendPicks: 1,   // 趋势图纵轴归一化用
    loading: true,
    errorMsg: "",
  },

  onLoad(options) {
    const roleId = Number(options.roleId || 0);
    const side = options.side;
    if (!Number.isInteger(roleId) || roleId <= 0 || !["hunter", "survivor"].includes(side)) {
      this.setData({ loading: false, errorMsg: "角色信息无效，请从榜单重新进入" });
      return;
    }
    this.setData({ roleId });
    this.load(roleId, side);
  },

  load(roleId, side) {
    this.setData({ loading: true, errorMsg: "" });
    return api.getRoleDetail(roleId, side)
      .then((detail) => {
        const maxTrendPicks = Math.max(1, ...detail.trend.map((t) => t.picks));
        this.setData({ detail, maxTrendPicks, loading: false });
      })
      .catch((e) => {
        this.setData({
          loading: false,
          errorMsg: "加载失败：" + (e.errMsg || e.message || "未知错误"),
        });
      });
  },
});
