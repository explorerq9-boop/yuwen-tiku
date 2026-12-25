const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),{webcrypto}=require('node:crypto');
const html=fs.readFileSync(process.argv[2],'utf8');
const code=[...html.matchAll(/<script(?: [^>]*)?>([\s\S]*?)<\/script>/g)].map(m=>m[1]).find(s=>s.includes('function dropGroupFiles('));
const elements=new Map, events=new Map, saved=new Map, alerts=[];
let confirmAllowed=true;
function el(key){
 if(!elements.has(key))elements.set(key,{innerHTML:'',value:'',dataset:{},classList:{add(){},remove(){},toggle(){}},querySelectorAll(){return []},
  focus(){},scrollIntoView(){},setAttribute(){},removeAttribute(){},addEventListener(){}});
 return elements.get(key);
}
const ctx=vm.createContext({console,URL,TextEncoder,crypto:webcrypto,document:{querySelector:el,getElementById:el,querySelectorAll(){return[]},
 addEventListener:(e,fn)=>events.set(e,fn),styleSheets:[{cssRules:[]}]},window:{addEventListener(){}},navigator:{},localStorage:{getItem:k=>saved.get(k)??null,setItem:(k,v)=>saved.set(k,v)},
 setTimeout,clearTimeout,alert:s=>alerts.push(s),confirm:()=>confirmAllowed});
const run=s=>vm.runInContext(s,ctx);
const Q='三、古代诗歌阅读\n阅读下面这首唐诗，完成15～16题。\n静夜思\n李白\n床前明月光，疑是地上霜。\n15. 下列说法正确的一项是（3分）\nA. 甲 B. 乙 C. 丙 D. 丁\n16. 如何表现思乡？（6分）';
const A='15.B（“明月光”是诗人眼前的事物。）\n16. 借明月寄托思乡之情。';
function file(name,body,hash,unit='页'){
 const blob=new Blob([body]);
 return {name,size:blob.size,lastModified:42,arrayBuffer:()=>blob.arrayBuffer(),pages:[[1,body]],digest:hash.repeat(64),unit,notes:[]};
}
const paper=file('甲校2026届一诊语文试题.pdf',Q,'a'),answer=file('甲校2026届一诊语文答案.docx',A,'b','段');
async function drop(files){await events.get('drop')({preventDefault(){},dataTransfer:{types:['Files'],files,items:[]}});}
(async()=>{
 run(code);run('dropReadFile=async f=>f;dropCacheSources=async ()=>true');
 assert(el('#app').innerHTML.includes('将试卷和答案拖到这里'));
 await drop([paper]);assert.equal(run('ui.view'),'data');assert.equal(run('examReview.questions.length'),0);
 await drop([answer]);assert.equal(run('examReview.questions[0].subs[0].number'),'15');
 assert.equal(run('examReview.files[0].excluded[0].number'),'16');
 assert.equal(run('examReview.questions[0].subs[0].answerFile'),answer.name);assert.equal(run('DB.questions.length'),3);
 run('selectExamEntries(true)');confirmAllowed=false;
 await drop([file('other.pdf','', 'c')]);assert.equal(run('examReview.questions[0].meta.paper.includes("甲校")'),true);
 assert.equal(run('dropLastBatch.files.length'),2);confirmAllowed=true;
 await run('commitExamEntries()');assert.equal(run('DB.questions.length'),4);
 await drop([answer,paper]);run('selectExamEntries(true)');assert.equal(run('examReview.selected.size'),0);
 const p2=file('语文期中.pdf',Q,'d'),a2=file('高三评分方案.docx',A,'e','段');
 await events.get('change')({target:{dataset:{dropInput:''},files:[p2,a2]}});
 assert.equal(run('examReview.questions.length'),0);assert(el('#app').innerHTML.includes('手动配对'));
 el('drop-paper').value='0';el('drop-answer').value='1';await run('dropPairAgain()');
 assert.equal(run('examReview.questions.length'),1);assert.equal(run('examReview.questions[0].subs[0].answerFile'),a2.name);
 await drop([file('空白扫描.pdf','','f'),file('附件.doc','内容','0')]);assert.equal(run('examReview.questions.length'),0);
 assert.match(el('#app').innerHTML,/待识别文字/);assert.match(el('#app').innerHTML,/旧版 Word/);
 assert.equal(alerts.length,0);console.log('PASS drag/input, split drops, selective answers, source digests, cancelled replacement, repeat import, mismatched-name recovery, scanned and unsupported reports.');
})().catch(e=>{console.error(e);process.exitCode=1});
