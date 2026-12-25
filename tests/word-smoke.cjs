const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const sax = require('sax');
const zip = require('jszip');

function template() {
  let paragraphs = [];
  return {
    set innerHTML(markup) {
      paragraphs = [];
      const parser = sax.parser(true);
      const stack = [];
      parser.onopentag = tag => {
        const cls = (tag.attributes.class || '').split(/\s+/);
        const node = { localName: tag.name, nodeType: 1, childNodes: [],
          classList: { contains: token => cls.includes(token) } };
        if (stack.length) stack.at(-1).childNodes.push(node);
        stack.push(node);
        if (/^(h[1-3]|p)$/.test(tag.name)) paragraphs.push(node);
      };
      parser.ontext = text => stack.at(-1).childNodes.push({ nodeType: 3, nodeValue: text });
      parser.onclosetag = () => stack.pop();
      parser.write('<doc>' + markup.replace(/&nbsp;/g,'&#160;').replace(/<br>/g,'<br/>') + '</doc>').close();
    },
    content: { querySelectorAll() {return paragraphs;} }
  };
}

function wordRuns(xml) {
  const parser = sax.parser(true);
  const paragraphs = [];
  let paragraph, run, inText = false;
  parser.onopentag = ({name, attributes}) => {
    if (name === 'w:p') { paragraph = []; paragraphs.push(paragraph); }
    if (name === 'w:r') { run = {text:'', bold:false}; paragraph.push(run); }
    if (run && name === 'w:rFonts') run.fonts = attributes;
    if (run && name === 'w:sz') run.size = attributes['w:val'];
    if (run && name === 'w:szCs') run.complexSize = attributes['w:val'];
    if (run && name === 'w:b') run.bold = !['0','false','off'].includes(attributes['w:val']);
    if (name === 'w:t') inText = true;
  };
  parser.ontext = text => { if (inText) run.text += text; };
  parser.onclosetag = name => {
    if (name === 'w:t') inText = false;
    if (name === 'w:r') run = null;
    if (name === 'w:p') paragraph = null;
  };
  parser.write(xml).close();
  return paragraphs.filter(p => p.some(r => r.text.length));
}

function checkTypography(xml, mode) {
  const paragraphs = wordRuns(xml);
  const kaiText = ['诗名一','〔唐〕作者一','STANZA-SENTINEL','诗行二','诗名二','〔宋〕作者二','第二首诗句','ESSAY-MATERIAL','材料续行'];
  const boldStems = ['FIRST-STEM','FIRST-续行','SECOND-STEM'];
  const mustBePlain = ['选项甲','选项乙','任务识别','要求识别'];
  const seen = new Set();
  let runCount = 0;
  for (const paragraph of paragraphs) {
    for (const r of paragraph.filter(r => r.text.length)) {
      const hint = mode + ': ' + r.text;
      const expected = kaiText.includes(r.text) ? '楷体' : '宋体';
      assert.equal(r.size, '21', hint + '字号');
      assert.equal(r.complexSize, '21', hint + '复杂文种字号');
      for (const key of ['w:eastAsia','w:ascii','w:hAnsi','w:cs']) {
        assert.equal(r.fonts?.[key], expected, hint + ' ' + key);
      }
      if (boldStems.some(t => r.text.includes(t))) {
        assert(boldStems.includes(r.text), hint + '题号或分值与题干意外合并');
        assert.equal(r.bold, true, hint + '题干未加粗');
      }
      if (mustBePlain.some(t => r.text.includes(t)) || /^\d+．$|^（\d+分）$/.test(r.text)) {
        assert.equal(r.bold, false, hint + '非题干误加粗');
      }
      for (const token of [...kaiText,...boldStems,...mustBePlain]) if (r.text.includes(token)) seen.add(token);
      runCount++;
    }
  }
  if (mode === 'answers') assert.equal(seen.size, 0, '解析单不应包含原题与材料');
  else for (const token of [...kaiText,...boldStems,...mustBePlain]) assert(seen.has(token), mode + ' missing ' + token);
  assert(runCount > 0);
  return runCount;
}

// Verify the same projected grade-book data flows through print, DOCX and standalone board.
async function checkReadingGroups(ctx) {
  const run = code => vm.runInContext(code,ctx);
  const types = ['modern','classical','language','recitation'];
  ctx.groupTypes = types;
  run(`curPaper().blocks = [];
    for (const type of groupTypes) {
      const q = normalizeQ({...TYPES[type].blank(),id:'g-'+type,title:'篇名-'+type,material:'原文-'+type,notes:'注释-'+type,
        subs:['one','excluded','three'].map((s,i)=>({...blankSub(),id:type+s,number:String(i+1),stem:type+'-题干-'+s,
          options:i===2 ? [type+'-选甲',type+'-选乙'] : [],score:i===2?'3':'5',answer:type+'-答案-'+s,analysis:type+'-解析-'+s}))});
      DB.questions.push(q);
      curPaper().blocks.push({qid:q.id,subs:[q.subs[2].id,q.subs[0].id]});
    }`);
  assert.equal(run('countPaperItems(curPaper())'),8);
  for(const mode of ['student','answers','board','teacher']) {
    await run('exportWord('+JSON.stringify(mode)+')');
    const packed=await zip.loadAsync(Buffer.from(await ctx.gotBlob.arrayBuffer()));
    const xml=await packed.file('word/document.xml').async('string');
    const paragraphs=wordRuns(xml), text=paragraphs.map(p=>p.map(r=>r.text).join('')).join('\n');
    assert(text.includes('共 8 题') && text.includes('满分 32 分'),mode);
    const html=run('paperHTML(curPaper(),'+JSON.stringify(mode)+')');
    let num=0;
    for(const type of types) {
      const hasStems=mode!=='answers', hasAnswers=mode!=='student', hasAnalysis=['teacher','answers'].includes(mode);
      for (const output of [text,html]) {
        assert.equal(output.split('原文-'+type).length-1,hasStems?1:0,mode+type+' original');
        assert.equal(output.split('注释-'+type).length-1,hasStems?1:0);
        assert.equal(output.includes(type+'-选甲'),hasStems);
        assert(!output.includes(type+'-题干-excluded'));
        assert(!output.includes(type+'-答案-excluded'));
        assert(!output.includes(type+'-解析-excluded'));
      }
      for(const id of ['three','one']) {
        num++;
        assert(text.includes(hasStems?num+'．'+type+'-题干-'+id:'第 '+num+' 题'));
        for(const output of [text,html]){
          assert.equal(output.includes(type+'-题干-'+id),hasStems);
          assert.equal(output.includes(type+'-答案-'+id),hasAnswers);
          assert.equal(output.includes(type+'-解析-'+id),hasAnalysis);
        }
      }
    }
    for(const run of paragraphs.flat().filter(r=>r.text)) {
      assert.equal(run.fonts['w:eastAsia'],'宋体');assert.equal(run.size,'21');
    }
  }
  const board=run('boardDocument(curPaper())');
  assert.equal((board.match(/<article class="slide"/g)||[]).length,8);
  for (const [i,type] of types.entries()) {
    assert.equal(board.split('原文-'+type).length-1,1,type+' duplicated board passage');
    assert(board.includes('data-first="'+(2*i)+'" data-last="'+(2*i+1)+'"'));
    assert(board.includes(type+'-答案-three'));
    assert(!board.includes(type+'-解析-three') && !board.includes(type+'-题干-excluded'));
  }
  console.log('PASS mixed 4-type groups: selected order, numbering, scores, shared passages, four Word files/preview modes, board navigation and fonts');
}

async function run() {
  const h = fs.readFileSync(process.argv[2],'utf8');
  const scripts = [...h.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g)].map(m=>m[1]);
  const library = scripts.find(s => s.includes('exports2.Packer'));
  const app = scripts.find(s => s.includes('function paperHTML(') && s.includes('async function exportWord('));
  assert(library && app);
  const ctx = {console,Blob,TextEncoder,TextDecoder,Uint8Array,ArrayBuffer,DataView,URL,setTimeout,clearTimeout,setImmediate,
    document:{createElement:template},window:{addEventListener(){}},navigator:{}, gotBlob:null};
  vm.createContext(ctx);
  vm.runInContext(library,ctx);
  const basic = app.slice(0,app.indexOf('function docStyles()'));
  const start = app.indexOf('async function exportWord('), stop = app.indexOf('\n}',start) + 2;
  vm.runInContext(basic + '\n' + app.slice(start,stop),ctx);
  vm.runInContext(String.raw`DB=sampleData();
  const pair=DB.questions[0], essay=DB.questions[2];
  pair.poems = [{title:'诗名一',author:'作者一',dynasty:'唐',text:'STANZA-SENTINEL\n诗行二'},{title:'诗名二',author:'作者二',dynasty:'宋',text:'第二首诗句'}];
  pair.subs[0].stem='FIRST-STEM\nFIRST-续行'; pair.subs[1].stem='SECOND-STEM';
  pair.subs[0].options=['选项甲','选项乙']; pair.subs[1].options=[];
  pair.subs[0].answer='FIRST-ANSWER'; pair.subs[1].answer='SECOND-ANSWER';
  pair.subs[0].analysis='FIRST-ANALYSIS'; pair.subs[1].analysis='SECOND-ANALYSIS';
  essay.material='ESSAY-MATERIAL\n材料续行'; essay.task='任务识别'; essay.requirements='要求识别'; essay.ideas='ESSAY-IDEAS'; essay.analysis='ESSAY-ANALYSIS'; essay.sample='ESSAY-SAMPLE';
  curPaper().name='排序／组卷';curPaper().blocks=[{qid:pair.id,subs:[pair.subs[1].id,pair.subs[0].id]},{qid:essay.id,subs:[]}];
  toast=message=>{throw new Error(message)}; download=(name,blob)=>{globalThis.gotName=name;globalThis.gotBlob=blob};`,ctx);
  for (const mode of ['student','answers','board','teacher']) {
    await vm.runInContext("exportWord('"+mode+"')",ctx);
    assert.match(ctx.gotName,/\.docx$/);
    const bytes = Buffer.from(await ctx.gotBlob.arrayBuffer());
    const file=await zip.loadAsync(bytes);
    assert(file.file('[Content_Types].xml') && file.file('_rels/.rels'));
    const xml=await file.file('word/document.xml').async('string');
    const text=xml.replace(/<[^>]+>/g,'');
    for(const key of ['STANZA-SENTINEL','FIRST-STEM','SECOND-STEM','ESSAY-MATERIAL'])assert.equal(text.includes(key),mode!=='answers',mode+' '+key);
    if(mode!=='answers'){
      assert(text.indexOf('SECOND-STEM')<text.indexOf('FIRST-STEM'));
      assert(text.includes('1．SECOND-STEM'));assert(text.includes('2．FIRST-STEM'));assert(text.includes('3．阅读'));
      assert.equal(text.split('STANZA-SENTINEL').length-1,1);
    }
    for(const key of ['FIRST-ANSWER','SECOND-ANSWER','ESSAY-IDEAS'])assert.equal(text.includes(key),mode!=='student');
    for(const key of ['FIRST-ANALYSIS','SECOND-ANALYSIS','ESSAY-ANALYSIS'])assert.equal(text.includes(key),mode==='answers'||mode==='teacher');
    assert.equal(text.includes('ESSAY-SAMPLE'),mode==='teacher');
    if(mode==='answers') {
      assert(text.indexOf('第 1 题')<text.indexOf('SECOND-ANSWER'));
      assert(text.indexOf('SECOND-ANSWER')<text.indexOf('第 2 题'));
      assert(text.indexOf('第 2 题')<text.indexOf('FIRST-ANSWER'));
      assert(text.indexOf('第 3 题')<text.indexOf('ESSAY-IDEAS'));
    }
    const checked = checkTypography(xml, mode);
    console.log(mode,bytes.length,'bytes, content, numbering, and',checked,'formatted text runs OK');
  }
  vm.runInContext("essay.ideas='';",ctx);
  for (const mode of ['student','answers','board','teacher']) {
    const html=vm.runInContext('paperHTML(curPaper(),'+JSON.stringify(mode)+')',ctx);
    assert.equal(html.split('ESSAY-SAMPLE').length-1,mode==='student'?0:1);
    assert(!html.includes('参考立意待补充'));
  }
  await checkReadingGroups(ctx);
}
run().catch(e=>{console.error(e);process.exit(1)});
