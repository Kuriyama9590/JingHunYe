import fs from 'node:fs/promises';
import path from 'node:path';
import {Workbook, SpreadsheetFile} from '@oai/artifact-tool';

const data=JSON.parse(await fs.readFile(process.argv[2], 'utf8'));
const raw=JSON.parse(await fs.readFile(process.argv[3], 'utf8'));
const out=path.resolve(process.argv[4]);
const allData=process.argv[5]&&!process.argv[5].startsWith('--')?JSON.parse(await fs.readFile(process.argv[5], 'utf8')):null;
const allParticipants=Boolean(allData?.stat_scope==='all_participants'&&Array.isArray(allData.participants));
const wb=Workbook.create();
const strictAI=Boolean(data.policy.exclude_ai_both);
const captured=new Date((data.finished_at+8*3600)*1000).toISOString().slice(0,19).replace('T',' ');
const camp=c=>c==='hunter'?'追捕':'逃生';
const esc=s=>typeof s==='string'&&/^[=+\-@]/.test(s)?"'"+s:s??null;
const outcomes={win:'胜',tie:'平',loss:'负'};
let tableCount=0;

function sheet(name,title,note,headers,rows,widths,pct=[]){
  const s=wb.worksheets.add(name), n=Math.max(rows.length+6,7), cols=headers.length;
  s.showGridLines=false;
  s.getRangeByIndexes(0,0,n,cols).format.font={name:'Arial',size:10,color:'#24344a'};
  s.getRangeByIndexes(0,0,n,cols).format.rowHeight=21;
  s.getRange('A2').values=[[title]];
  s.getRange('A2').format.font={name:'Arial',size:14,bold:true,color:'#16344e'};
  s.getRange('A2').format.rowHeight=30;
  s.getRange('A3').values=[[note]];
  s.getRange('A3').format.font={name:'Arial',size:10,italic:true,color:'#566478'};
  s.getRange('A4').values=[['采集完成 '+captured+'（北京时间）。汇总计数为静态快照；比率按计数计算，更改明细不会更新汇总计数。']];
  const header=s.getRangeByIndexes(5,0,1,cols);
  header.values=[headers];header.format.fill='#1f3a5f';
  header.format.font={name:'Arial',size:10,bold:true,color:'#ffffff'};
  header.format.rowHeight=29;
  header.format.horizontalAlignment='center';
  header.format.borders={insideVertical:{style:'thin',color:'#ffffff'}};
  if(rows.length)s.getRangeByIndexes(6,0,rows.length,cols).values=rows;
  for(let i=0;i<cols;i++)s.getRangeByIndexes(0,i,n,1).format.columnWidth=widths[i]||14;
  for(const col of pct)s.getRangeByIndexes(6,col,Math.max(1,rows.length),1).setNumberFormat('0.00%');
  if(rows.length)s.tables.add(`A6:${String.fromCharCode(64+cols)}${rows.length+6}`,true,'Data'+(++tableCount)).style='TableStyleMedium2';
  s.freezePanes.freezeRows(6);
  return s;
}
for(const board of ['hunter','survivor']){
  const rows=data.rows.filter(r=>r.camp===board).sort((a,b)=>a.rank-b.rank).map(r=>{
    const s=r.policy_sample;
    return [r.rank,esc(r.nickname),r.stars_display,s?.games??null,s?.wins??null,s?.ties??null,s?.losses??null,s?.win_rate??null,esc(r.status),esc(r.avatar_id)];
  });
  const s=sheet(camp(board)+'榜',camp(board)+'榜前 '+data.top_each+' 名',strictAI?'仅本榜阵营，实际及原始模式均为1347；两阵营均剔除含AI、未知AI标记及人数不完整的对局。':board==='hunter'?'仅本人追捕身份、原始模式1347、无AI标记的对局。':'仅本人逃生身份、原始模式1347；AI规则见明细。',
    ['排名','昵称','星数','有效样本','胜','平','负','胜平率','主页状态','玩家ID'],rows,[8,25,10,13,8,8,8,14,27,26],[7]);
  if(rows.length){
    s.getRangeByIndexes(6,6,rows.length,1).formulas=rows.map((r,i)=>[r[3]===null?'=""':`=D${i+7}-E${i+7}-F${i+7}`]);
    s.getRangeByIndexes(6,7,rows.length,1).formulas=rows.map((r,i)=>[`=IF(D${i+7}=0,"",(E${i+7}+F${i+7})/D${i+7})`]);
  }
}
const totals=(allParticipants?allData.role_totals:data.role_totals).slice().sort((a,b)=>a.camp.localeCompare(b.camp)||b.games-a.games);
const rs=sheet('角色汇总',allParticipants?'全体参赛者角色出场率与胜平率':'两榜角色出场率与胜平率',allParticipants?'每场只纳入一次，统计全体2名追捕和8名逃生；同局两名矿工计2人次，所有角色均逐人累计。':'按各榜对应阵营的有效玩家对局记录统计；同一局多位榜内玩家各计一条。',
 ['阵营','角色','角色ID','出场人次','阵营总人次','出场率','胜','平','负','胜平率'],
 totals.map(r=>[camp(r.camp),esc(r.hero_name),r.hero_id,r.games,r.camp_sample,r.pick_rate,r.wins,r.ties,r.games-r.wins-r.ties,r.win_rate]),
 [10,28,10,12,16,13,9,9,9,13],[5,9]);
if(totals.length){
 rs.getRangeByIndexes(6,5,totals.length,1).formulas=totals.map((r,i)=>[`=IF(E${i+7}=0,"",D${i+7}/E${i+7})`]);
 rs.getRangeByIndexes(6,8,totals.length,1).formulas=totals.map((r,i)=>[`=D${i+7}-G${i+7}-H${i+7}`]);
 rs.getRangeByIndexes(6,9,totals.length,1).formulas=totals.map((r,i)=>[`=IF(D${i+7}=0,"",(G${i+7}+H${i+7})/D${i+7})`]);
}
const ps=sheet('玩家角色','榜内玩家个人角色统计','此页为榜内玩家个人统计；全体参赛者的角色出场率见“角色汇总”。个人出场率＝该角色次数÷个人同阵营样本。',
 ['榜单','排名','昵称','角色','角色ID','出场数','同阵营样本','出场率','胜','平','负','胜平率','玩家ID'],
 data.role_usage.map(r=>[camp(r.board_camp),r.rank,esc(r.nickname),esc(r.hero_name),r.hero_id,r.games,r.camp_sample,r.pick_rate,r.wins,r.ties,r.games-r.wins-r.ties,r.win_rate,esc(r.avatar_id)]),
 [10,8,25,28,10,12,16,13,9,9,9,13,26],[7,11]);
if(data.role_usage.length){
 ps.getRangeByIndexes(6,7,data.role_usage.length,1).formulas=data.role_usage.map((r,i)=>[`=IF(G${i+7}=0,"",F${i+7}/G${i+7})`]);
 ps.getRangeByIndexes(6,10,data.role_usage.length,1).formulas=data.role_usage.map((r,i)=>[`=F${i+7}-I${i+7}-J${i+7}`]);
 ps.getRangeByIndexes(6,11,data.role_usage.length,1).formulas=data.role_usage.map((r,i)=>[`=IF(F${i+7}=0,"",(I${i+7}+J${i+7})/F${i+7})`]);
}
const byId=new Map();
for(const r of data.rows){if(!byId.has(r.avatar_id))byId.set(r.avatar_id,[]);byId.get(r.avatar_id).push(r);}
const details=[];
for(const g of raw.player_battles){
 for(const rank of byId.get(g.avatar_id)||[]){
  let reason=g.camp!==rank.camp?'非本榜阵营':g.match_type!==1347||g.original_match_type!==1347?'模式待确认':(rank.camp==='hunter'||strictAI)&&(g.battle_has_ai!==false||g.players_returned!==10)?'含AI或信息不完整':'纳入';
  details.push([camp(rank.camp),rank.rank,esc(rank.nickname),g.battle_time_cst?new Date(g.battle_time_cst.slice(0,19)+'Z'):null,camp(g.camp),esc(g.hero_display_name||g.hero_name),g.hero_id,outcomes[g.outcome],g.match_type,g.original_match_type??null,g.battle_has_ai===true?'有':g.battle_has_ai===false?'无':'未知',g.ai_player_count,reason,esc(g.battle_id),esc(g.avatar_id)]);
 }
}
const detailSheet=sheet(allParticipants?'榜内对局明细':'对局明细','榜内玩家主页对局明细',allParticipants?'此页供核对榜内个人战绩；整体角色统计请核对“全员出场明细”。来源为本次公开主页战绩和逐局详情。':strictAI?'来源：本次游戏客户端公开主页战绩及逐局详情。仅本榜阵营、模式1347、无AI标记且人数完整的记录纳入。':'模式待确认与非本榜阵营均不计入；追捕的AI标记未知也不计入。',
 ['榜单','排名','昵称','开始时间（北京时间）','对局阵营','角色','角色ID','结果','模式ID','原始模式ID','含AI标记','AI标记人数','统计处理','对局ID','玩家ID'],details,
 [10,8,25,26,12,28,10,9,10,13,12,13,18,26,26]);
detailSheet.getRangeByIndexes(6,3,Math.max(1,details.length),1).setNumberFormat('yyyy-mm-dd hh:mm:ss');
if(allParticipants){
 const people=allData.participants;
 const detail=sheet('全员出场明细','去重对局的全部参赛者出场明细','来源：本次公开战绩涉及的逐局详情；仅模式1347、无AI且完整的对局。每人一行，同局同角色保留多行。',
  ['开始时间（北京时间）','对局ID','玩家ID','阵营','角色','角色ID','结果','出场人次'],
  people.map(p=>[new Date(p.battle_time_cst.slice(0,19)+'Z'),esc(p.battle_id),esc(p.avatar_id),camp(p.camp),esc(p.hero_display_name||p.hero_name),p.hero_id,outcomes[p.outcome],1]),
  [26,27,27,10,28,10,10,12]);
 detail.getRangeByIndexes(6,0,people.length,1).setNumberFormat('yyyy-mm-dd hh:mm:ss');
 // Imported counts are independently reconciled to raw participants before authoring.
 // Preserve this daily snapshot; rates and losses remain ordinary Excel formulas.
 rs.getRange('A5').values=[['出场计数已按全部参赛者逐人汇总并核对；本表为固定快照，修改明细不会重算汇总计数。']];
}else if(allData){
  const aggregate=allData.role_totals.slice().sort((a,b)=>a.camp.localeCompare(b.camp)||b.games-a.games);
  sheet('全对局角色榜','榜前玩家相关对局：全员角色统计','原始模式1347、无AI标记的对局各计一次；逐人统计，同角色出现两次计两次。',
    ['阵营','角色','角色ID','出场数','阵营总人次','出场率','胜','平','负','胜平率'],
    aggregate.map(r=>[camp(r.camp),esc(r.hero_name),r.hero_id,r.games,r.camp_sample,r.pick_rate,r.wins,r.ties,r.games-r.wins-r.ties,r.win_rate]),
    [10,28,10,12,16,13,9,9,9,13],[5,9]);
  const globalRows=allData.matches.map(r=>[r.battle_time_cst?new Date(r.battle_time_cst.slice(0,19)+'Z'):null,esc(r.battle_id),
    r.ai_status===true?'有':r.ai_status===false?'无':'未知',r.ai_player_count,r.hunter_included?'纳入':'剔除',
    outcomes[r.hunter_outcome],esc(r.hunter_roles.join('、')),outcomes[r.survivor_outcome],esc(r.survivor_roles.join('、'))]);
  const ms=sheet('全对局明细','全对局角色明细','仅列原始模式1347并对局去重；清单保留重复角色。含AI或标记未知的对局两阵营均排除。',
    ['开始时间（北京时间）','对局ID','含AI标记','AI标记人数','统计处理','追捕结果','追捕角色（2人）','逃生结果','逃生角色（8人）'],
    globalRows,[26,27,13,14,14,12,48,12,110]);
  ms.getRangeByIndexes(6,0,Math.max(1,globalRows.length),1).setNumberFormat('yyyy-mm-dd hh:mm:ss');
}
wb.recalculate();
// Reconcile exported formula results to independent Python aggregates.
for(let i=0;i<totals.length;i++){
 const values=rs.getRangeByIndexes(i+6,0,1,10).values[0], expected=totals[i];
 if(values[3]!==expected.games||values[4]!==expected.camp_sample||values[6]!==expected.wins||values[7]!==expected.ties||Math.abs(values[5]-expected.pick_rate)>1e-10||Math.abs(values[9]-expected.win_rate)>1e-10||values[8]!==expected.games-expected.wins-expected.ties)throw new Error('Role formula reconciliation failed');
}
console.log((await wb.inspect({kind:'table',range:'角色汇总!A6:J12',include:'values,formulas',tableMaxRows:7,tableMaxCols:10,maxChars:2500})).ndjson);
const errors=await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A|#NUM!|#NULL!|#SPILL!|#CALC!',options:{useRegex:true,maxResults:20},summary:'Errors'});
console.log(errors.ndjson);
const views=['追捕榜','逃生榜','角色汇总','玩家角色',allParticipants?'榜内对局明细':'对局明细',...(allParticipants?['全员出场明细']:allData?['全对局角色榜','全对局明细']:[])];
for(const name of views){
 const range=name==='对局明细'||name==='榜内对局明细'?'A1:O17':name==='玩家角色'?'A1:M17':name==='全员出场明细'?'A1:H17':name==='全对局明细'?'A1:I17':'A1:J17';
 const blob=await wb.render({sheetName:name,range,scale:1.3,format:'png'});
 await fs.writeFile(path.join(path.dirname(out),`preview_${name}.png`),new Uint8Array(await blob.arrayBuffer()));
}
if(!process.argv.includes('--preflight'))await (await SpreadsheetFile.exportXlsx(wb)).save(out);
console.log(JSON.stringify({out,rank_rows:data.rows.length,role_rows:data.role_usage.length,detail_rows:details.length}));
