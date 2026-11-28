Page({
  data: {
    summary: null,
    errorMsg: "",
  },
  onLoad() {
    const api = require("../../utils/api");
    return api.getSummary()
      .then((summary) => this.setData({ summary, errorMsg: "" }))
      .catch(() => this.setData({ errorMsg: "样本信息加载失败，请稍后重新进入" }));
  },
});
