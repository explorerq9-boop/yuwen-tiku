// Exercise the same selection, editing, and saving handlers used by the offline page.
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const html=fs.readFileSync(process.argv[2],'utf8');
const scripts=Array.from(html.matchAll(/<script(?: [^>]*)?>([\s\S]*?)<\/script>/g),m=>m[1]);
const script=scripts.find(s=>s.includes('function loadExamPacket('));
const elements=new Map(), events=new Map(), errors=[], storage=new Map();
let consent=true, failSave=false;
function el(key) {
  if (!elements.has(key)) elements.set(key,{
    value:'',dataset:{},innerHTML:'',classList:{add(){},remove(){},toggle(){}},
    addEventListener(name,fn){events.set(key+name,fn)}, querySelectorAll(){return []},setAttribute(){},removeAttribute(){},focus(){}
  });
  return elements.get(key);
}
const button=(data)=>({target:{closest(){return {tagName:'BUTTON',closest:()=>false,dataset:data}}}});
const ctx=vm.createContext({console,URL,navigator:{},document:{querySelector:el,querySelectorAll(){return []},getElementById:el,addEventListener:(name,fn)=>events.set(name,fn),styleSheets:[{cssRules:[]}]},window:{addEventListener(){}},localStorage:{getItem:k=>storage.get(k)??null,setItem(k,v){if (failSave) throw new Error('quota');storage.set(k,v)}},confirm:()=>consent,alert:msg=>errors.push(msg), setTimeout,clearTimeout});
const run=s=>vm.runInContext(s,ctx);
async function main() {
  run(script);
  const initialSize=run('DB.questions.length'), papers=run('JSON.stringify(DB.papers)');
  run(`const sample=clone(DB.questions); const qp=sample.find(q=>q.type==='poetry'), qe=sample.find(q=>q.type==='essay');
    qp.id='import-poem'; qe.id='import-essay'; qp.meta.questionFile='/tmp/样例 #1.pdf'; qp.meta.answerFile='/tmp/示例答案.docx';
    qp.meta.cohort='2026'; qp.meta.paper='课堂试卷'; qp.meta.questionLocator='第 3—4 页'; qp.reviewWarnings=['原文<待核>'];
    qp.subs[0].questionLocator='第 4 页'; qp.subs[0].answerLocator='第 3 段';
    qp.subs.forEach((s,i)=>{s.id='import-sub'+i;s.number=String(15+i);});
    qe.meta.answerFile='/tmp/作文讲评.pdf';qe.meta.answerLocator='第 5 页';qe.meta.number='23';
    const packet={format:'shiti-exam-import-v1',questions:[qp,qe],files:[{title:'样例卷',status:'已提取',notes:['模拟试卷']}]};
  `);
  assert.equal(run('loadExamPacket(packet)'),true);
  const dashboard=el('#app').innerHTML;
  for(const term of ['原文&lt;待核&gt;','#page=4','第 3 段','课堂试卷','卷与答案出处','%23','作文材料','选项','审题分析','届别 2026']) assert.ok(dashboard.includes(term),term);
  assert.equal(run('DB.questions.length'),initialSize);
  assert.equal(run('examReview.selected.size'),0);
  assert.equal(run('examReview.questions[0].subs.length'),1); // Sub 16 has no dedicated answer location.
  assert.match(dashboard,/跳过诗歌原第 16 题/);
  assert.equal(run('examReview.questions[0].meta.number'),'15');
  // Normal editor commits changes only to this in-memory preview.
  events.get('click')(button({act:'examEdit',q:'import-poem'}));
  assert.match(el('#modalBox').innerHTML,/保存草稿/);
  assert.match(el('#modalBox').innerHTML,/subs.0.questionLocator/);
  run(`const oldAnalysis=draft.subs[0].analysis;draft.subs[0].analysis='解析略';`);
  events.get('#modalBoxclick')(button({ed:'save'}));
  assert.equal(run('examDraftId'),'import-poem');
  run(`draft.subs[0].analysis=oldAnalysis;draft.notes='核订后的注释';`);
  events.get('#modalBoxclick')(button({ed:'save'}));
  assert.equal(run('examReview.questions[0].notes'),'核订后的注释');
  assert.equal(run('DB.questions.length'),initialSize);
  assert.equal(run('examDraftId'),null);
  // Manually click one checkbox and verify cancelled/failed commits preserve the draft.
  events.get('change')({target:{dataset:{act:'examPick'},checked:true,value:'import-poem'}});
  assert.equal(run('examReview.selected.size'),1);
  consent=false;
  await run('commitExamEntries()');
  assert.equal(run('DB.questions.length'),initialSize);
  assert.equal(run('loadExamPacket(packet)'),false);
  assert.equal(run('examReview.questions[0].notes'),'核订后的注释');
  consent=true;failSave=true;
  await run('commitExamEntries()');
  assert.equal(run('DB.questions.length'),initialSize);
  assert.equal(run('examReview.selected.size'),1);
  assert.match(run('examReview.message'),/未能保存/);
  failSave=false;
  await run('commitExamEntries()');
  assert.equal(run('DB.questions.length'),initialSize+1);
  assert.equal(run('DB.questions.at(-1).notes'),'核订后的注释');
  assert.equal(run('checkedBackup(JSON.parse(localStorage.getItem(STORE_KEY)),true).questions.at(-1).subs[0].answerLocator'),'第 3 段');
  assert.equal(run('JSON.stringify(DB.papers)'),papers);
  // Opening another packet via merge/restore also routes to review: duplicates cannot overwrite teacher changes.
  run(`DB.questions.at(-1).notes='教师后来编辑';handleJSONFile(JSON.stringify(packet),'restore');selectExamEntries(true);`);
  assert.equal(run('examReview.selected.size'),1);
  await run('commitExamEntries()');
  assert.equal(run('DB.questions.length'),initialSize+2);
  assert.equal(run(`DB.questions.find(q=>q.id==='import-poem').notes`),'教师后来编辑');
  run(`ui.view='bank';openedQuestions.add('import-poem');render();renderBankList()`);
  assert.match(el('#bankList').innerHTML,/本地原卷与答案出处/);
  assert.match(el('#bankList').innerHTML,/#page=4/);
  assert.equal(run(`loadExamPacket({...packet,questions:[{...qp,id:''}]})`),false);
  assert.equal(run('examReview.questions.length'),2);
  assert.equal(errors.length,1);
  assert.equal(run(`examFileLink('javascript:alert(1)','第 3 页','试卷')`),'试卷');
  assert.equal(run(`examFileLink('/tmp/test.html','第 3 页','试卷')`),'试卷');
  const nonce='12345678901234567890123456789012', messages=[];
  const opener={postMessage:(m,origin)=>{assert.equal(origin,'*'); messages.push(m)}};
  const listeners=new Map();
  Object.assign(ctx.window,{location:{protocol:'file:',hash:'#exam-review='+nonce},opener,
    addEventListener:(e,fn)=>listeners.set(e,fn),removeEventListener:e=>listeners.delete(e)});
  run('connectExamPreview()');
  assert.equal(messages[0].action,'shiti-exam-ready');
  const signal={origin:'null',source:opener,data:{action:'shiti-exam-packet',nonce,packet:run('packet')}};
  listeners.get('message')({...signal,source:{}});
  listeners.get('message')({...signal,origin:'https://example.org'});
  listeners.get('message')({...signal,data:{...signal.data,nonce:'wrong'}});
  assert.equal(messages.length,1);
  listeners.get('message')(signal);
  assert.equal(listeners.has('message'),false);
  assert.equal(messages[1].action,'shiti-exam-ack');
  assert.equal(messages[1].accepted,true);
  assert.equal(run('examReview.selected.size'),0);
  assert.equal(run('DB.questions.length'),initialSize+2);
  // Missing, placeholder, duplicated or scoring-only keys cannot enter through a legacy packet.
  for (const analysis of ['','暂无解析','（略）','每点2分','参照高考作文评分标准','D','D项错误','故选D','意思相近即可','x']) {
    assert.equal(run(`filterExamContent({...qp,subs:[{...qp.subs[0],analysis:${JSON.stringify(analysis)}}]})`),null,analysis);
  }
  assert.equal(run(`filterExamContent({...qe,ideas:'',sample:'（略）'})`),null);
  assert.equal(run(`filterExamContent({...qe,analysis:'',sample:'范文内容'})`),null);
  assert.equal(run(`filterExamContent({...qe,ideas:'',sample:'范文内容'}).sample`),'范文内容');
  assert.equal(run(`filterExamContent({...qp,subs:[{...qp.subs[0],answer:'H'}]})`),null);
  assert.equal(run(`filterExamContent({...qp,subs:[qp.subs[0],{...qp.subs[0],id:'duplicate-no'}]})`),null);
  assert.equal(run(`loadExamPacket({...packet,files:[{excluded:[{reasons:'invalid'}]}]})`),false);
  assert.equal(run(`examReview.questions.length`),2);
  // A later answer sheet makes the second subquestion available. Preserve the original
  // shared text, source paths, teacher corrections, IDs and paper selection.
  run(`const follow=clone(packet);
    const newGroup=follow.questions[0];newGroup.meta.answerFile='/tmp/补充答案.pdf';
    newGroup.meta.questionFile='/tmp/另一位置/试卷.pdf';
    newGroup.subs[1].answerLocator='第 9 页';newGroup.subs[1].questionLocator='第 7 页';
    const storedPoem=DB.questions.find(q=>q.id===qp.id);storedPoem.subs[0].stem='保留校订的第一题';
    loadExamPacket(follow);selectExamEntries(true);`);
  assert.equal(run('examReview.selected.size'),1);
  assert.match(el('#exam-review').innerHTML,/补入本组新增小题/);
  events.get('click')(button({act:'examEdit',q:'import-poem'}));
  assert.equal(run('draft.subs.length'),1);
  assert.equal(run('draft.subs[0].number'),'16');
  run("draft.subs[0].stem='校订第二题'");
  events.get('#modalBoxclick')(button({ed:'save'}));
  failSave=true;
  await run('commitExamEntries()');
  assert.equal(run('DB.questions.find(q=>q.id===qp.id).subs.length'),1);
  failSave=false;
  await run('commitExamEntries()');
  assert.equal(run('DB.questions.length'),initialSize+2);
  run('const supplemented=DB.questions.find(q=>q.id===qp.id)');
  assert.equal(run('supplemented.notes'),'教师后来编辑');
  assert.equal(run('supplemented.subs[0].stem'),'保留校订的第一题');
  assert.equal(run('supplemented.subs[1].stem'),'校订第二题');
  assert.equal(run('supplemented.meta.number'),'15、16');
  assert.equal(run('supplemented.meta.answerFile'),'/tmp/示例答案.docx');
  assert.equal(run('supplemented.subs[1].answerFile'),'/tmp/补充答案.pdf');
  assert.match(run('examSubLocator(supplemented,supplemented.subs[1])'),new RegExp(encodeURIComponent('补充答案')+'[.]pdf#page=9'));
  assert.equal(run('JSON.stringify(DB.papers)'),papers);
  run('loadExamPacket(follow);selectExamEntries(true)');
  assert.equal(run('examReview.selected.size'),0);
  // Final commit rechecks the actual current fields even when a stale selection exists.
  run(`const nowInvalid=clone(qe);nowInvalid.id='empty-after-edit';loadExamPacket({...packet,questions:[nowInvalid]});selectExamEntries(true);examReview.questions[0].analysis='';`);
  await run('commitExamEntries()');
  assert.equal(run('DB.questions.length'),initialSize+2);
  console.log('PASS draft review, escaping, locators, draft editing, selection, cancel, storage rollback, idempotence, generic backup routing and authenticated single-use local preview handoff.');
}
main().catch(error=>{console.error(error);process.exitCode=1});
