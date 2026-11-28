// Run actual page code with wx.request backed by the local HTTP service.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { createRequire } = require('node:module');
const root = path.resolve(__dirname, '..', 'miniprogram');
let navigated;
global.wx = {
  request(options) {
    fetch(options.url).then(async res => options.success({statusCode:res.status, data:await res.json()})).catch(options.fail);
  },
  navigateTo(options) { navigated = options.url; },
};
function page(name, stub) {
  const file = path.join(root, 'pages', name, name + '.js');
  let definition;
  vm.runInNewContext(fs.readFileSync(file, 'utf8'), {
    Page(value) { definition = value; }, wx:global.wx,
    require: stub ? () => stub : createRequire(file),
  });
  const instance = {...definition, data:JSON.parse(JSON.stringify(definition.data))};
  instance.setData = function(value, done) { Object.assign(this.data,value); if(done) done(); };
  return instance;
}
function deferred() { let resolve, reject; const promise = new Promise((a,b)=>{resolve=a;reject=b;}); return {promise,resolve,reject}; }
(async () => {
  const index = page('index');
  await index.refresh();
  assert.equal(index.data.errorMsg, '');
  assert.equal(index.data.summary.is_mock, false);
  assert.ok(index.data.summary.total_picks > 0);
  assert.ok(index.data.roles.length > 0);
  assert.equal(index.data.roles[0].side, 'hunter');
  assert.doesNotMatch(index.data.roles[0].name, /Alpha|Beta|追捕·/);
  const firstHunter = {...index.data.roles[0]};
  const hunterId = index.data.roles[0].role_id;
  index.goDetail({currentTarget:{dataset:{id:hunterId}}});
  assert.match(navigated, /side=hunter$/);
  const detail = page('role-detail');
  await detail.load(hunterId, 'hunter');
  assert.equal(detail.data.detail.stats.win_rate, firstHunter.win_rate);
  assert.equal(detail.data.detail.stats.ties, firstHunter.ties);
  assert.equal(detail.data.detail.tiers.length, 0);
  index.data.side = 'survivor';
  await index.refresh();
  assert.equal(index.data.roles[0].side, 'survivor');
  const about = page('about');
  await about.onLoad();
  assert.equal(about.data.summary.leaderboard_players, index.data.summary.leaderboard_players);
  assert.equal(about.data.summary.total_players, index.data.summary.total_players);
  const pending = [deferred(), deferred()]; let calls = 0;
  const race = page('index', {getSummary:()=>Promise.resolve({batch_id:'x'}),getRoles:()=>pending[calls++].promise});
  const oldRequest = race.refresh(); race.data.side='survivor'; const currentRequest=race.refresh();
  pending[1].resolve({batch_id:'x',roles:[{side:'survivor'}]}); await currentRequest;
  pending[0].resolve({batch_id:'x',roles:[{side:'hunter'}]}); await oldRequest;
  assert.equal(race.data.roles[0].side, 'survivor');
  const mismatch = page('index', {getSummary:()=>Promise.resolve({batch_id:'a'}),getRoles:()=>Promise.resolve({batch_id:'b',roles:[]})});
  await mismatch.refresh(); assert.match(mismatch.data.errorMsg,/数据正在更新/);
  const error = page('index', {getSummary:()=>Promise.reject(new Error('offline')),getRoles:()=>Promise.resolve({roles:[]})});
  let finished=false; await error.refresh(()=>{finished=true;});
  assert.match(error.data.errorMsg,/offline/); assert.equal(finished,true);
  const invalid=page('role-detail'); invalid.onLoad({roleId:'1',side:'bad'});
  assert.match(invalid.data.errorMsg,/角色信息无效/);
  const empty=page('role-detail',{getRoleDetail:()=>Promise.resolve({trend:[],tiers:[],stats:{picks:0,win_rate:null}})});
  await empty.load(1,'hunter'); assert.equal(empty.data.maxTrendPicks,1);
  const failedAbout=page('about',{getSummary:()=>Promise.reject(new Error('offline'))});
  await failedAbout.onLoad(); assert.match(failedAbout.data.errorMsg,/加载失败/);
  console.log('Passed: real HTTP data through all three pages; detail camp; stale-response guard; batch mismatch; offline; empty; invalid role');
})().catch(error=>{console.error(error); process.exitCode=1;});
