const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const file=fs.readFileSync(process.argv[2],'utf8');
const app=[...file.matchAll(/<script(?: [^>]*)?>([\s\S]*?)<\/script>/g)].map(m=>m[1]).at(-1);
const elements=new Map(),events=new Map(),storage=new Map();
function element(key){
  if(!elements.has(key))elements.set(key,{value:'',innerHTML:'',dataset:{},classList:{add(){},remove(){},toggle(){}},
    addEventListener(name,fn){events.set(key+':'+name,fn)},querySelectorAll(){return[]},focus(){},setAttribute(){},removeAttribute(){}});
  return elements.get(key);
}
const ctx=vm.createContext({console,URL,document:{querySelector:element,getElementById:element,querySelectorAll(){return[]},addEventListener:(name,fn)=>events.set(name,fn),styleSheets:[{cssRules:[]}]},
  window:{addEventListener(){}},navigator:{},localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v)},alert:m=>{throw Error(m)},confirm:()=>true,setTimeout,clearTimeout});
const run=s=>vm.runInContext(s,ctx);run(app);
function fire(event,data){
  const button={dataset:data,tagName:'BUTTON',closest(){return false}};
  return events.get(event)({target:{closest(){return button}}});
}
const wanted=['modern','classical','language','recitation'];
const initial=run('DB.questions.length');
const originals=run('JSON.stringify(DB.questions)');
for(const [index,type] of wanted.entries()){
  element('#newQuestionType').value=type;
  fire('click',{act:'newFromType'});assert.equal(run('draft.type'),type);
  assert.match(element('#modalBox').innerHTML,/subs.0.analysis/);
  if(index<2){
    run("draft.subs[0].stem='乙'");fire('#modalBox:click',{ed:'save'});
    assert.equal(run('draft.type'),type,'Reading requires material');
    run("draft.material='陌上花开\u003c测试\u003e\n第二段。'".replace('\n','\\n'));
  }
  run("draft.title='标题';draft.subs[0].stem='第一问';draft.subs[0].answer='参照答案'+draft.type;draft.subs[0].analysis='解释'+draft.type");
  fire('#modalBox:click',{ed:'addSub'});run("draft.subs[1].stem='第二问';draft.subs[1].options=['甲','乙'];draft.subs[1].answer='B';draft.subs[1].analysis='乙有根据';draft.subs[1].tags=['比较'];draft.subs[1].score='3'");
  fire('#modalBox:click',{ed:'save'});assert.equal(run('draft'),null);
  run("ui.type="+JSON.stringify(type)+";ui.kw='解释'+ui.type;");
  assert.equal(run('DB.questions.filter(matchQ).length'),1);
  const id=run('DB.questions.at(-1).id'),sid=run('DB.questions.at(-1).subs[1].id');
  run("openedQuestions.add("+JSON.stringify(id)+");renderBankList()");
  const card=element('#bankList').innerHTML;assert(card.includes('第二问'));assert(card.includes('乙有根据'));assert(card.includes('data-act="toggleSub"'));
  if(index<2)assert(card.includes('&lt;测试&gt;'));
  fire('click',{act:'toggleSub',q:id,s:sid});
  assert.equal(run('inPaper('+JSON.stringify(id)+','+JSON.stringify(sid)+')'),true);
  const backups=run('checkedBackup(JSON.parse(localStorage.getItem(STORE_KEY)),true)');
  assert(backups.papers.some(p=>p.blocks.some(b=>b.qid===id&&b.subs[0]===sid)));
  run("ui.kw='';ui.type='all';");
  const text='【题型】'+run('TYPES['+JSON.stringify(type)+'].label')+'\n【标题】示例\n【材料】两段材料\n【原题号】4\n【小题】\n【题干】这是什么？\n【选项】A．甲\nB．乙\n【答案】B\n【解析】文中提到了乙。\n【原题号】4';
  const data=run('parseText('+JSON.stringify(text)+')');
  assert.equal(data.errors.length,0);assert.equal(data.questions[0].type,type);assert.equal(data.questions[0].material,'两段材料');
  assert.equal(data.questions[0].subs[0].number,'4');assert.deepEqual(Array.from(data.questions[0].subs[0].options),['甲','乙']);
}
assert.equal(run('DB.questions.length'),initial+4);assert.equal(run('JSON.stringify(DB.questions.slice(0,3))'),originals);
assert.equal(run('checkedBackup({questions:DB.questions},false).questions.length'),initial+4);
assert.equal(run("parseText('【题型】现代文阅读\u000a【小题】\u000a【题干】题干').errors.length".replaceAll('\n','\\n')),1);
console.log('PASS all 4 material-group types via new/edit/select, keyword search, escaping, TXT import, paper references, JSON restore and old items.');
