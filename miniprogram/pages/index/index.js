const api = require("../../utils/api");

Page({
  data: {
    side: "hunter",        // hunter=追捕者榜 survivor=逃生者榜
    sort: "pick_rate",     // pick_rate=按出场率 win_rate=按胜率
    summary: null,
    roles: [],
    loading: true,
    errorMsg: "",
  },

  onLoad() {
    this.refresh();
  },

  onPullDownRefresh() {
    this.refresh(() => wx.stopPullDownRefresh());
  },

  refresh(done) {
    const sequence = (this._sequence || 0) + 1;
    this._sequence = sequence;
    const { side, sort } = this.data;
    this.setData({ loading: true, errorMsg: "" });
    const tasks = [api.getSummary(), api.getRoles(side, sort)];
    return Promise.all(tasks)
      .then(([summary, rolesRes]) => {
        if (sequence !== this._sequence) return;
        if (summary.batch_id !== rolesRes.batch_id) {
          throw new Error("数据正在更新，请下拉刷新");
        }
        this.setData({
          summary,
          roles: rolesRes.roles,
          loading: false,
        });
      })
      .catch((e) => {
        if (sequence !== this._sequence) return;
        this.setData({
          summary: null,
          loading: false,
          errorMsg: "加载失败：" + (e.errMsg || e.message || "未知错误"),
        });
      })
      .finally(() => done && done());
  },

  onUnload() {
    this._sequence = (this._sequence || 0) + 1;
  },

  // 切换阵营 Tab
  switchSide(e) {
    const side = e.currentTarget.dataset.side;
    if (side === this.data.side) return;
    this.setData({ side }, () => this.refresh());
  },

  // 切换排序
  switchSort(e) {
    const sort = e.currentTarget.dataset.sort;
    if (sort === this.data.sort) return;
    this.setData({ sort }, () => this.refresh());
  },

  goDetail(e) {
    const roleId = e.currentTarget.dataset.id;
    wx.navigateTo({ url: `/pages/role-detail/role-detail?roleId=${roleId}&side=${this.data.side}` });
  },
});
