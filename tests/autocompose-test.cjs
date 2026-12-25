// 自动组卷与组卷记录：抽题数量、避开组过的题、换题、记录的增减与保留、旧数据升级、备份合并。
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const file=fs.readFileSync(process.argv[2],'utf8');
const app=[...file.matchAll(/<script(?: [^>]*)?>([\s\S]*?)<\/script>/g)].map(m=>m[1]).at(-1);
function boot(storage=new Map()){
  const elements=new Map(),events=new Map();
  const element=key=>{
    if(!elements.has(key))elements.set(key,{value:'',innerHTML:'',textContent:'',dataset:{},classList:{add(){},remove(){},toggle(){}},
      addEventListener(name,fn){events.set(key+':'+name,fn)},querySelectorAll(){return[]},focus(){},setAttribute(){},removeAttribute(){}});
    return elements.get(key);
  };
  const answers={confirm:true};
  const ctx=vm.createContext({console,URL,document:{querySelector:element,getElementById:element,querySelectorAll(){return[]},addEventListener:(n,fn)=>events.set(n,fn),styleSheets:[{cssRules:[]}]},
    window:{addEventListener(){}},navigator:{},localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v)},alert:m=>{throw Error(m)},confirm:()=>answers.confirm,setTimeout,clearTimeout});
  const run=s=>vm.runInContext(s,ctx);run(app);
  const click=data=>{const b={dataset:data,tagName:'BUTTON',closest(){return false}};return events.get('click')({target:{closest(){return b}}});};
  return {run,element,click,storage,answers,json:s=>JSON.parse(run('JSON.stringify('+s+')'))};
}
// 每种阅读题 6 组、每组 3 小题，作文 5 道
const bank={questions:[],papers:[]};
for(const type of ['modern','classical','poetry','recitation','language'])for(let g=0;g<6;g++)bank.questions.push({
  id:type+g,type,title:type+g,material:'材料',created:1,updated:1,...(type==='poetry'?{poems:[{title:'诗'+g,text:'句'}]}:{}),
  subs:[0,1,2].map(n=>({id:`s${n}`,stem:`${type}${g}-${n}`,answer:'答',analysis:'析',score:'3'}))});
for(let g=0;g<5;g++)bank.questions.push({id:'essay'+g,type:'essay',title:'文'+g,material:'材料',created:1,updated:1});
const KEY='shiti-teaching-library-data-v1';
const withBank=(extra={})=>boot(new Map([[KEY,JSON.stringify({...bank,...extra})]]));
const spec=(counts,more={})=>JSON.stringify({unit:'group',pick:'prefer',counts,...more});

{ // 数量、题型顺序、整组小题、同卷不重复
  const {run,json}=withBank();
  for(let i=0;i<40;i++){
    const {blocks,short}=json(`autoPick(cleanAutoSpec(${spec({modern:2,classical:1,poetry:3,recitation:1,language:2,essay:1})}),null)`);
    assert.deepEqual(blocks.map(b=>b.qid.replace(/\d/,'')),['modern','modern','classical','poetry','poetry','poetry','recitation','language','language','essay']);
    assert.equal(new Set(blocks.map(b=>b.qid)).size,10);assert.equal(short.length,0);
    assert(blocks.every(b=>b.qid.startsWith('essay')?b.subs.length===0:b.subs.join()==='s0,s1,s2'));
  }
  const firsts=new Set();for(let i=0;i<80;i++)firsts.add(run(`autoPick(cleanAutoSpec(${spec({poetry:1})}),null).blocks[0].qid`));
  assert(firsts.size>=4,'抽题应当随机');
  // 按小题抽：数量准确，尽量集中在少数材料里，小题保持原顺序
  for(let i=0;i<20;i++){
    const {blocks}=json(`autoPick(cleanAutoSpec(${spec({modern:7,essay:2},{unit:'sub'})}),null)`);
    const reading=blocks.filter(b=>b.subs.length);
    assert.equal(reading.reduce((n,b)=>n+b.subs.length,0),7);assert.equal(reading.length,3);
    assert(reading.every(b=>b.subs.join()===[...b.subs].sort().join()));assert.equal(blocks.length-reading.length,2);
  }
  // 题库不够时全部选入并说明；异常数量不生效
  const lack=json(`autoPick(cleanAutoSpec(${spec({essay:9,poetry:-3,modern:'x'})}),null)`);
  assert.equal(lack.blocks.length,5);assert.deepEqual(lack.short,['议论文写作只有 5 道']);
}
{ // 连续组卷避开组过的题；全部组过后，「尽量不用」取次数最少的，「一定不用」不再出题
  const {run,json,click,element,storage}=withBank();
  const seen=[];
  for(let i=0;i<3;i++){
    click({act:'autoOpen'});run(`autoSpec=cleanAutoSpec(${spec({poetry:2,essay:1})})`);run('createAutoPaper()');
    seen.push(...json('curPaper().blocks.map(b=>b.qid)'));
  }
  assert.equal(new Set(seen).size,9,'前三份试卷不应重复');
  assert.equal(run('DB.papers.length'),3,'空白试卷先被填入，再新建两份');
  assert.equal(new Set(json('DB.papers.map(p=>p.name)')).size,3);
  assert.equal(run('ui.view'),'paper');assert.match(element('#app').innerHTML,/自动抽题：诗歌 2 组、作文 1 道/);
  assert.equal(run(`autoPick(cleanAutoSpec(${spec({poetry:1},{pick:'only'})}),null).blocks.length`),0);
  const again=json(`autoPick(cleanAutoSpec(${spec({poetry:2})}),null)`).blocks.map(b=>b.qid);
  assert.deepEqual(again.sort(),seen.slice(0,2).sort(),'次数相同时先用最久没组过的');
  assert(storage.has('shiti-auto-paper-v1'));
}
{ // 换一套、换一题
  const {run,json,click,answers}=withBank();
  run(`autoSpec=cleanAutoSpec(${spec({poetry:2,essay:1})})`);run('createAutoPaper()');
  const before=json('curPaper().blocks.map(b=>b.qid)');
  click({act:'autoAgain'});
  const after=json('curPaper().blocks.map(b=>b.qid)');
  assert(!after.some(id=>before.includes(id)),'换一套应全部换新');assert.equal(run('DB.papers.length'),1);
  click({act:'pSwap',i:0});
  const swapped=json('curPaper().blocks');
  assert.match(swapped[0].qid,/^poetry/);assert(!after.includes(swapped[0].qid));assert.deepEqual(swapped.slice(1).map(b=>b.qid),after.slice(1));
  answers.confirm=false;click({act:'autoAgain'});assert.deepEqual(json('curPaper().blocks'),swapped,'手动调整过的试卷重抽前要确认');
  // 只选了部分小题时，换来的题也选同样多
  run("curPaper().blocks[0].subs=['s1'];touch()");click({act:'pSwap',i:0});assert.equal(run('curPaper().blocks[0].subs.length'),1);
}
{ // 记录随选题增减；同一份试卷只算一次；删除试卷可保留或清除记录
  const {run,json,click,element}=withBank();
  const uses=(q,s)=>json(`usageIndex().item.get(useKey('${q}','${s}'))||[]`);
  click({act:'toggleSub',q:'poetry0',s:'s1'});
  const [first]=uses('poetry0','s1');assert(Math.abs(first.at-Date.now())<5000);assert.equal(uses('poetry0','s0').length,0);
  run("DB.papers[0].added['poetry0/s1']=1000;touch()");assert.equal(uses('poetry0','s1')[0].at,1000,'以后的修改不改动选入日期');
  click({act:'toggleSub',q:'poetry0',s:'s0'});assert.equal(json("usageIndex().group.get('poetry0')").length,1);
  click({act:'toggleSub',q:'poetry0',s:'s0'});assert.equal(uses('poetry0','s0').length,0);
  click({act:'dupPaper'});assert.equal(uses('poetry0','s1').length,2);assert(uses('poetry0','s1')[0].at>1000,'副本按复制当天记');
  run("openedQuestions.add('poetry0');ui.view='bank';render();renderBankList()");
  assert.match(element('#bankList').innerHTML,/组过 2 次 · 最近 \d+月\d+日/);
  run("ui.used='no';renderBankList()");assert(!element('#bankList').innerHTML.includes('《诗0》'));
  run("ui.used='yes';renderBankList()");assert.equal((element('#bankList').innerHTML.match(/<article/g)||[]).length,1);
  click({act:'delPaper'});assert.match(element('#panel').innerHTML,/保留记录/);
  click({act:'delPaperNow',keep:'1'});assert.equal(uses('poetry0','s1').length,2);assert.equal(uses('poetry0','s1')[0].past,true);
  click({act:'delPaperNow'});assert.equal(uses('poetry0','s1').length,1,'清掉记录后只剩保留的那一次');
  // 存盘、重新载入后内容一致，数据文件比对才不会误报
  const text=run('JSON.stringify(DB)');
  assert(run('JSON.stringify(checkedBackup(JSON.parse(JSON.stringify(DB)),true))')===text,'存盘再读入应完全一致');
}
{ // 旧版数据：按试卷新建时间补记，且每次载入结果相同
  const born=Date.UTC(2026,8,1,4),pid=born.toString(36)+'abcde';
  const old={papers:[{id:pid,name:'旧卷',subtitle:'',blocks:[{qid:'poetry1',subs:['s0']}]},{id:'imported-paper',name:'外来卷',subtitle:'',blocks:[{qid:'essay1',subs:[]}]}]};
  const a=withBank(old),b=withBank(old);
  assert.equal(a.json("usageIndex().item.get('poetry1/s0')")[0].at,born);
  assert.equal(a.run("usedMark(usageIndex().group.get('essay1')).includes('组过 1 次</span>')"),true,'日期未知时只显示次数');
  assert(a.run('JSON.stringify(DB)')===b.run('JSON.stringify(DB)'),'旧数据每次载入结果应相同');
}
{ // 合并备份：试卷不重复，编号改变后记录仍指向正确的题
  const src=withBank();
  src.click({act:'toggleSub',q:'poetry2',s:'s2'});src.click({act:'newPaper'});src.click({act:'toggleSub',q:'essay2'});src.click({act:'delPaperNow',keep:'1'});
  const backup=src.run('JSON.stringify(DB)');
  src.run(`handleJSONFile(${JSON.stringify(backup)},'merge')`);
  assert.equal(src.run('DB.papers.length'),1);assert.equal(src.run('DB.pastPapers.length'),1);
  const other=withBank();other.run("getQ('poetry2').title='另一版本';getQ('poetry2').notes='不同';getQ('essay2').title='不同'");
  other.run(`handleJSONFile(${JSON.stringify(backup)},'merge')`);
  const moved=other.json("DB.questions.filter(q=>q.type==='poetry').at(-1).id");
  assert.notEqual(moved,'poetry2');assert.equal(other.run(`usageIndex().item.get('${moved}/s2').length`),1);assert.equal(other.run("usageIndex().item.has('poetry2/s2')"),false);
  const essay=other.json("DB.questions.filter(q=>q.type==='essay').at(-1).id");assert.equal(other.run(`usageIndex().group.get('${essay}')[0].past`),true);
  assert.throws(()=>src.run("checkedBackup({questions:[],papers:[{id:'p',blocks:[],added:{'a/b':'昨天'}}]},true)"),/组卷记录/);
}
console.log('PASS auto-composed papers by group and subquestion, shortages, avoiding used questions, reroll and swap, per-paper usage dates, kept history, old data upgrade and backup merge.');
