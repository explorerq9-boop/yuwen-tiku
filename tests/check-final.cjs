const {readFileSync}=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const h=readFileSync(process.argv[2],'utf8');
const scripts=[...h.matchAll(/<script(?: [^>]*)?>([\s\S]*?)<\/script>/g)].map(m=>m[1]);assert.equal(scripts.length,2);
const store=new Map;
function boot(){
 const elements=new Map;
 function el(key) {if(!elements.has(key))elements.set(key,{value:'',dataset:{},innerHTML:'',classList:{add(){},remove(){},toggle(){}},addEventListener(){},querySelectorAll(){return []},setAttribute(){},removeAttribute(){},focus(){}});return elements.get(key)}
 const ctx=vm.createContext({console,URL,navigator:{},document:{querySelector:el,querySelectorAll(){return []},getElementById:el,addEventListener(){},styleSheets:[{cssRules:[]}]},window:{addEventListener(){}},localStorage:{getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,v)},confirm:()=>true,setTimeout,clearTimeout});
 const run=s=>vm.runInContext(s,ctx);run(scripts[1]);
 return {el,run};
}
const {run,el}=boot();
assert.equal(run('DB.questions.length'),3);assert.equal(run('DB.papers.length'),1);assert.equal(run('countPaperItems(curPaper())'),2);
assert.equal((el('#app').innerHTML.match(/<article class="question /g)||[]).length,3);
assert(el('#app').innerHTML.includes('5 道小题'));assert(!el('#app').innerHTML.includes('全球'));
run("ui.kw='引荐';renderBankList()");assert(el('#bankList').innerHTML.includes('望洞庭湖'));assert(!el('#bankList').innerHTML.includes('《登高》'));
run("ui.kw='';openedQuestions.add(DB.questions[1].id);renderBankList()");assert(el('#bankList').innerHTML.includes('data-act="toggleSub"'));
run("ui.view='paper';ui.mode='board';render()");assert(el('#app').innerHTML.includes('开始投屏'));assert(el('#app').innerHTML.includes('导出展示板 HTML'));assert(!run("boardDocument(curPaper())").includes('答题时要先写景象特点'));
run("const demo=curPaper();demo.blocks.reverse();touch()");
const reboot=boot();assert.deepEqual(JSON.parse(reboot.run('JSON.stringify(curPaper().blocks)')),JSON.parse(run('JSON.stringify(curPaper().blocks)')));
assert.deepEqual(Array.from(run('DB.questions.map(q=>q.meta.paper)')),Array(3).fill('示例题（自编）'));
assert.equal(run("hl('<mark>&',[ 'mark','<'])"),'<mark>&lt;</mark><mark>mark</mark>&gt;&amp;');
run("ui.view='data';render()");assert(el('#app').innerHTML.includes('恢复完整备份'));assert(el('#app').innerHTML.includes('合并题目与试卷'));
console.log('PASS final app boots, 3 samples / 5 subitems, preview paper, filtering on answer text, selected subitems, local data round trip, classroom, export controls, help and import/restore UI.');
