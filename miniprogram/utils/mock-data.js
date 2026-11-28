// 内置模拟数据：数值与 server/seed_mock.py 生成的库一致。
// 阶段二接入真实后端后，USE_MOCK=false 即可完全绕开本文件。
const summary = {
  total_battles: 400,
  total_picks: 3860,
  total_players: 120,
  time_from: "2026-09-30 22:07",
  time_to: "2026-10-31 08:08",
  is_mock: true,
  updated_at: "2026-10-31 15:08",
};

const roles = {
  hunter: [
    { role_id: 1, name: "追捕·Alpha", side: "hunter", picks: 310, wins: 149, pick_rate: 40.95, win_rate: 48.06 },
    { role_id: 2, name: "追捕·Beta", side: "hunter", picks: 233, wins: 100, pick_rate: 30.78, win_rate: 42.92 },
    { role_id: 3, name: "追捕·Gamma", side: "hunter", picks: 152, wins: 55, pick_rate: 20.08, win_rate: 36.18 },
    { role_id: 4, name: "追捕·Delta", side: "hunter", picks: 62, wins: 23, pick_rate: 8.19, win_rate: 37.1 },
  ],
  survivor: [
    { role_id: 5, name: "逃生·01", side: "survivor", picks: 691, wins: 372, pick_rate: 22.27, win_rate: 53.84 },
    { role_id: 6, name: "逃生·02", side: "survivor", picks: 532, wins: 299, pick_rate: 17.14, win_rate: 56.2 },
    { role_id: 7, name: "逃生·03", side: "survivor", picks: 489, wins: 282, pick_rate: 15.76, win_rate: 57.67 },
    { role_id: 8, name: "逃生·04", side: "survivor", picks: 422, wins: 234, pick_rate: 13.6, win_rate: 55.45 },
    { role_id: 9, name: "逃生·05", side: "survivor", picks: 341, wins: 191, pick_rate: 10.99, win_rate: 56.01 },
    { role_id: 10, name: "逃生·06", side: "survivor", picks: 274, wins: 148, pick_rate: 8.83, win_rate: 54.01 },
    { role_id: 11, name: "逃生·07", side: "survivor", picks: 227, wins: 121, pick_rate: 7.32, win_rate: 53.3 },
    { role_id: 12, name: "逃生·08", side: "survivor", picks: 127, wins: 76, pick_rate: 4.09, win_rate: 59.84 },
  ],
};

// 详情页模拟数据（trend：近14天示意）
const detail = {
  1: {
    role_id: 1, name: "追捕·Alpha", side: "hunter",
    stats: { picks: 310, wins: 149, pick_rate: 40.95, win_rate: 48.06 },
    trend: [
      { day: "10-18", picks: 12, wins: 5, win_rate: 41.7 },
      { day: "10-19", picks: 9, wins: 5, win_rate: 55.6 },
      { day: "10-20", picks: 14, wins: 7, win_rate: 50.0 },
      { day: "10-21", picks: 10, wins: 5, win_rate: 50.0 },
      { day: "10-22", picks: 13, wins: 6, win_rate: 46.2 },
      { day: "10-23", picks: 8, wins: 4, win_rate: 50.0 },
      { day: "10-24", picks: 15, wins: 8, win_rate: 53.3 },
      { day: "10-25", picks: 11, wins: 5, win_rate: 45.5 },
      { day: "10-26", picks: 12, wins: 6, win_rate: 50.0 },
      { day: "10-27", picks: 9, wins: 4, win_rate: 44.4 },
      { day: "10-28", picks: 13, wins: 7, win_rate: 53.8 },
      { day: "10-29", picks: 10, wins: 5, win_rate: 50.0 },
      { day: "10-30", picks: 12, wins: 6, win_rate: 50.0 },
      { day: "10-31", picks: 8, wins: 4, win_rate: 50.0 },
    ],
    tiers: [
      { tier: "巅峰", picks: 66, wins: 33, win_rate: 50.0 },
      { tier: "钻石", picks: 58, wins: 29, win_rate: 50.0 },
      { tier: "铂金", picks: 52, wins: 24, win_rate: 46.2 },
      { tier: "黄金", picks: 47, wins: 22, win_rate: 46.8 },
      { tier: "白银", picks: 40, wins: 19, win_rate: 47.5 },
      { tier: "青铜I", picks: 20, wins: 10, win_rate: 50.0 },
    ],
  },
};

module.exports = { summary, roles, detail };
