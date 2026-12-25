"""Extract poetry groups and long writing tasks, retaining original location and uncertainty."""
import re
from typing import NamedTuple, Optional


class Line(NamedTuple):
    pos: Optional[int]
    text: str


DIGITS = str.maketrans("０１２３４５６７８９ＡＢＣＤＥＦＧＨ", "0123456789ABCDEFGH")
QUESTION = re.compile(r'^\s*(\d{1,2})\s*[.．、。]\s*(.*)$')
ANSWER_NO = re.compile(r'^\s*(\d{1,2})(?:\s*[.．、。:：]\s*|(?=\s*[（(①【]))(.*)$')
DETAIL_NO = re.compile(r'^[【\[]\s*(?:第\s*)?(\d{1,2})\s*题?\s*(?:详解|解析)[】\]](.*)$')
OPT = re.compile(r'^([A-H])\s*[.．、:：]\s*(.*)$')
POEM = re.compile(r'^(?:[（(][^（）()]{1,8}[）)]\s*)?阅读(?:下面|下列|以下)(?:的)?(?:这|一|两|三|二|几|甲|乙|首|篇|段|组|则|和|[、（）、()]){0,12}(?:唐|宋|元|明|清|汉|古代|古典|近体|古|南宋|北宋)?(?:诗|词|曲|律诗|绝句|乐府|(?<=首)作品)')
POEM_HEADING = re.compile(r'^(?:[（(]?[一二三四五六七八九十]+[）)、.．]\s*)?(?:古代|古典|古)?诗(?:词|歌)?(?:阅读|鉴赏|赏析)')
SECTION = re.compile(r'^(?:[（(]?[一二三四五六七八九十]+[）)、.．]\s*)?(?:名篇名句|名句名篇|古诗文默写|语言文字|语言运用|写作[（(]|作文[（(]|现代文阅读|文言文阅读|阅读\s*[ⅠⅡⅢⅣⅤIV]{1,4}[（(])')
ESSAY_INTRO = re.compile(r'^(?:阅读|根据|结合)下面(?:的)?(?:[一二三两几]则)?(?:材料|文字|漫画|图画|图片|图文).{0,38}?(?:(?:按照|按|根据)(?:以下)?要求(?:写作|作文)|写一篇)')
QUESTION_RANGE = re.compile(r'完成(?:第)?(\d{1,2})(?:[～~—–－\-、至和](\d{1,2}))?题')
ESSAY_HEADING = re.compile(r'^(?:[（(]?[一二三四五六七八九十]+[）)、.．]\s*)?(?:写作|作文|大作文)(?:[（(]|$)')
SCORE = re.compile(r'[（(]\s*(\d{1,3})\s*分\s*[)）]')
TASK = re.compile(r'^(?:以上(?:材料|表述|内容|文字|现象|说法|观点)|上述(?:材料|说法|内容)|这(?:个|种|些|则|段)(?:材料|说法|现象|文字|讨论|对话).{0,35}(?:引发|启示|思考|对此你)|对此[，,：:]?你|对此[，,：:]|读了(?:上面|这|以上)|请(?:结合|联系|以|根据|自选|写一篇|围绕|选择)|你(?:怎样|如何|有怎样)|这引发了)')
REQ = re.compile(r'^(?:写作)?要求\s*[:：]')
NOTES = re.compile(r'^(?:[【\[（(]\s*(?:注释?|说明)\s*[】\]）)]|注(?:释)?\s*[:：])')
BANNER = re.compile(r'^(?:.{0,64}(?:考试|试卷|试题|语文|检测|测试)[（(]?)?(?:语文)?(?:参考答案|参考答案及评分(?:标准|细则|参考)|试题答案|答案及解析|答案与解析|参考答案及解析|参考答案与解析|答案及评分标准|答案)(?:[）)]|\s|[:：])*$')
FOOT = re.compile(r'^(?:.{0,35}(?:语文|试卷|试题|高三|答案|问卷|答卷|联考).{0,15})?第\s*\d+\s*页\s*[（(/，,]?\s*(?:共\s*\d+\s*页)?[）)]?$')
SKIP = re.compile(r'^(?:\d+|[-—]\s*\d+\s*[-—]|\d+\s*/\s*\d+)$')
FALLBACK_ANSWER = re.compile(r'^\s*(?:答[：:]|参考答案[：:]|【答案】|答案[：:])\s*')
ANALYSIS = re.compile(r'(?:【\s*(?:详解|解析|分析)\s*】|(?:[（(]|^)(?:解析|详解)\s*[:：]|(?<=\s)(?:解析|详解)\s*[:：])')
ESSAY_LABEL = re.compile(r'^(?:【\s*(参考立意|立意(?:示例|参考)?|审题(?:分析|解析|指导)?|写作指导|评分(?:细则|标准|说明)|解析|分析|参考范文|范文|例文)\s*】|(?:[（(][一二三四五六七八九十]+[）)]\s*)?(参考立意|立意(?:示例|参考)?|审题(?:分析|解析|指导)?|写作指导|评分(?:细则|标准|说明)|解析|参考范文|范文|例文)\s*[:：])\s*')
UNAVAILABLE = re.compile(r'^[（(]?\s*(?:答案)?略[。．.）)]*\s*$')
TEACHER_MARK = re.compile(r'【(?:参考答案|答案|详解|解析|试题解析|审题解析|审题指导|写作指导|例文|范文|参考立意)】|(?:^|\s)(?:参考答案|答案|解析)\s*[:：]')


def _rows(pages):
    result = []
    for pos, page in pages or []:
        for raw in page.splitlines():
            s = raw.translate(DIGITS).replace('\u200b','').replace('\ufeff','').strip()
            if not s or SKIP.fullmatch(s) or FOOT.fullmatch(s):
                continue
            result.append(Line(pos, s))
    return result


def _tight(s):
    return re.sub(r'\s+', '', s)


def _flow(rows):
    """Join extracted line wraps, retaining boundaries between separately enumerated points."""
    chunks = []
    buf = ''
    for row in rows:
        s = row.text.strip()
        if not s:
            continue
        if buf and s[0] not in '，。、；：！？）》】”’' and (re.match(r'^[①②③④⑤⑥⑦⑧⑨⑩]|^[（(]\d+[）)]|^\d{1,2}\s*[、.．]|^材料[一二三四]：', s)
                    or re.search(r'[。！？：:；;”」]$', buf)):
            chunks.append(buf)
            buf = ''
        if buf and buf[-1].isascii() and buf[-1].isalnum() and s[0].isascii() and s[0].isalnum():
            buf += ' '
        buf += s
    if buf:
        chunks.append(buf)
    return '\n'.join(chunks).strip()


def _evidence(qrows, arows):
    def extent(rows):
        locs = [r.pos for r in rows if r.pos is not None]
        return (min(locs), max(locs)) if locs else (None, None)
    qs, qe = extent(qrows)
    aa, ae = extent(arows)
    return dict(question_start=qs, question_end=qe, answer_start=aa, answer_end=ae)


def _split_numbered(rows):
    blocks = []
    for row in rows:
        m = QUESTION.match(row.text)
        if m:
            blocks.append((m[1], [Line(row.pos, m[2])]))
        elif blocks:
            blocks[-1][1].append(row)
    return blocks


def _keyblocks(rows, wanted):
    """Index answer text and separately marked explanations by their actual printed number."""
    indexed = {}
    current = None
    mode = 'answer'
    for row in rows:
        # Some answer booklets put consecutive single-letter keys on one line.
        fragments = re.split(r'(?<=\S)\s+(?=\d{1,2}\s*[.．]\s*[A-H](?:[（(\s]|$))', row.text)
        for text in fragments:
            detail = DETAIL_NO.match(text)
            number = ANSWER_NO.match(text)
            if detail or number:
                token = detail or number
                # Numbered reference ideas within a composition answer belong to that answer.
                if current and current[1]=='essay' and int(token[1])<10 and not detail:
                    current[0][mode].append(Line(row.pos,text))
                    continue
                mode = 'analysis' if detail else 'answer'
                key = token[1]
                if key not in wanted:
                    current = None
                    continue
                data = indexed.setdefault(key, {'answer':[], 'analysis':[], 'ambiguous':False})
                if data[mode] and not detail:
                    data['ambiguous'] = True
                current = (data,wanted[key])
                current[0][mode].append(Line(row.pos, token[2].strip()))
            elif SECTION.match(_tight(text)) or BANNER.match(_tight(text)) or text.startswith(('【导语】','【解析】【导语】','参考译文')):
                current = None
            elif current:
                current[0][mode].append(Line(row.pos,text))
    return indexed


def _clean_score(stem):
    matches = list(SCORE.finditer(stem))
    if not matches:
        return stem, ''
    m = matches[-1]
    if stem[m.end():].strip('。．.，,　 \n'):
        return stem,''
    return stem[:m.start()].rstrip(),m[1]


def _before_annotation(rows):
    for index, row in enumerate(rows):
        mark = TEACHER_MARK.search(row.text)
        if mark:
            visible = rows[:index]
            if row.text[:mark.start()].strip():
                visible = visible + [Line(row.pos, row.text[:mark.start()].strip())]
            return visible, True
    return rows, False


def _sub(number, rows, key):
    stem, options, labels = [], [], []
    rows, annotated = _before_annotation(rows)
    for row in rows:
        parts = re.split(r'(?<=\S)\s+(?=[B-H]\s*[.．、]\s*\S)', row.text)
        for s in parts:
            opt = OPT.match(s)
            if opt:
                labels.append(opt[1]); options.append([Line(row.pos, opt[2])])
            elif options:
                options[-1].append(Line(row.pos,s))
            else:
                stem.append(Line(row.pos,s))
    stem,score = _clean_score(_flow(stem))
    warnings = []
    if annotated:
        warnings.append('第'+number+'题带有随题讲评，请对照原件核对答案及解析。')
    if options and labels != list('ABCDEFGH'[:len(labels)]):
        warnings.append('第'+number+'题的选项字母不连续，请与原件核对。')
    if ('一项' in stem or '哪项' in stem) and len(options)<2:
        warnings.append('第'+number+'题疑似选择题，选项未完整识别。')
    arows = []
    answer = analysis = ''
    if key and not key['ambiguous']:
        arows=key['answer']+key['analysis']
        text=FALLBACK_ANSWER.sub('',_flow(key['answer']))
        explicit=_flow(key['analysis'])
        parts=ANALYSIS.split(text,maxsplit=1)
        answer=parts[0].strip(); analysis=parts[1].strip() if len(parts)>1 else ''
        if options:
            m=re.match(r'^(?:选(?:择)?\s*)?([A-H])(?:项)?(?=[\s。．.，,、（(：:]|$)([\s\S]*)',answer)
            if m:
                answer=m[1]
                analysis='\n'.join(x for x in (m[2].strip(),analysis) if x)
            elif text:
                warnings.append('第'+number+'题的选项答案格式不明，请核对。')
        analysis='\n'.join(x for x in (analysis,explicit) if x)
        if UNAVAILABLE.fullmatch(answer): answer=''
    elif key:
        warnings.append('第'+number+'题出现多份同号答案，待人工匹配。')
    if not answer: warnings.append('第'+number+'题暂缺可核实的答案。')
    return dict(number=number, stem=stem, score=score, options=[_flow(opt) for opt in options],
                answer=answer, analysis=analysis, tags=[], evidence=_evidence(rows,arows)), warnings, arows


def _metadata(meta, number):
    result=dict(meta or {})
    result['number']=number
    return result


def _poems(preface):
    notes_at=next((i for i,r in enumerate(preface) if NOTES.match(r.text)),len(preface))
    source=preface[:notes_at]; notes=preface[notes_at:]
    chunks=[]; warnings=[]; i=0
    # Accept adjacent poems when the next title and author precede another verse line.
    def header(i):
        if i+2>=len(source):return False
        title=source[i].text
        author=source[i+1].text
        return (len(_tight(title))<40 and not re.search(r'[，。！？；：]',title) and
                bool(re.fullmatch(r'(?:[【\[（(〔][^\]）)〕】]{1,5}[\]）)〕】])?\s*[\u3400-\u9fff·\s]{2,8}[①-⑩]?',author)))
    while i<len(source):
        if not header(i):
            if chunks: chunks[-1]['lines'].append(source[i])
            else:
                chunks.append(dict(title='',author='',dynasty='',lines=[source[i]]))
                warnings.append('诗名、作者的版式需核对，未分辨的文字保留在诗文栏。')
            i+=1
            continue
        title=source[i].text
        author=source[i+1].text
        m=re.match(r'^[【\[（(〔]([^）)\]〕】]+)[）)\]〕】]\s*(.*)',author)
        chunks.append(dict(title=title, author=(m[2] if m else author).strip(), dynasty=m[1] if m else '',lines=[]))
        i+=2
        if i<len(source) and re.fullmatch(r'[①-⑩]+',source[i].text):
            chunks[-1]['author']+=source[i].text;i+=1
    for poem in chunks:
        lines=poem.pop('lines')
        # Preserve genuine stanza or couplet endings; merge PDF physical line wraps.
        poem['text']=_flow(lines)
    return chunks, _flow(notes), warnings


def _poetry(rows, start, end, meta, keys):
    section=rows[start:end]
    first=next((i for i,r in enumerate(section) if QUESTION.match(r.text)),len(section))
    material=[r for r in section[:first] if not POEM.search(_tight(r.text)) and not POEM_HEADING.match(_tight(r.text))]
    if not material or first==len(section): return None
    poems,notes,warnings=_poems(material)
    subs=[]; answerrows=[]
    for number,qrows in _split_numbered(section[first:]):
        s,w,a=_sub(number,qrows,keys.get(number)); subs.append(s); warnings.extend(w); answerrows.extend(a)
    if not subs or not poems: return None
    qno='、'.join(s['number'] for s in subs)
    if len({s['number'] for s in subs})!=len(subs):warnings.append('同一题组出现重复题号，请核对分界。')
    if any(not p['text'] for p in poems): warnings.append('未完整辨认诗文，请对照原件。')
    return dict(type='poetry',poems=poems,subs=subs,notes=notes,meta=_metadata(meta,qno),tags=[],
                warnings=warnings,evidence=_evidence(section,answerrows))


def _essay(rows,start,end,meta,keys):
    header=QUESTION.match(rows[start].text)
    number=header[1] if header else ''
    intro=header[2] if header else rows[start].text
    score=SCORE.search(intro)
    if not score and start and ESSAY_HEADING.match(_tight(rows[start-1].text)):
        score=SCORE.search(rows[start-1].text)
    material=[];task=[];requirements=[];part=material
    body, annotated = _before_annotation(rows[start+1:end])
    for row in body:
        if REQ.match(row.text):part=requirements
        elif part is material and material and TASK.match(row.text):part=task
        part.append(row)
    if not material:return None
    if re.search(r'(?:请|要求|须|必须)(?:.{0,14})写(?:一[篇则])?(?:记叙文|诗歌|小说|说明文)', _flow(task+requirements)) and '议论文' not in _flow(task+requirements):return None
    warnings=[]
    if annotated:warnings.append('原卷作文后附讲评，请对照原件核对。')
    if not task:warnings.append('写作任务与材料的分界需核对。')
    key=keys.get(number); buckets={'analysis':[],'ideas':[],'sample':[]}; arows=[]
    if key and not key['ambiguous']:
        for section in ('answer','analysis'):
            # A numbered 23题详解 is already identified as analysis. Bare text in
            # the answer block may simply be a scoring rubric or a sample essay.
            bucket = 'analysis' if section=='analysis' else None
            for row in key[section]:
                text = row.text.strip()
                mark = ESSAY_LABEL.match(text)
                if mark:
                    label = mark[1] or mark[2]
                    if '评分' in label:
                        bucket = None
                    elif '范文' in label or '例文' in label:
                        bucket = 'sample'
                    elif '立意' in label:
                        bucket = 'ideas'
                    else:
                        bucket = 'analysis'
                    text = text[mark.end():].strip()
                    if bucket:
                        arows.append(row)
                elif re.match(r'^(?:[【（(]?)(?:作文)?评分(?:标准|细则|说明|参考|办法)',text):
                    bucket = None
                if bucket and text and not UNAVAILABLE.fullmatch(text):
                    buckets[bucket].append(Line(row.pos,text))
                    if not mark:
                        arows.append(row)
    elif key:warnings.append('作文题号对应多处答案，待核对。')
    if not any(buckets.values()): warnings.append('暂缺可核实的作文讲评或评分参考。')
    if not number:warnings.append('未识别作文原题号。')
    title='作文'+(' · 第'+number+'题' if number else '')
    return dict(type='essay',title=title,material=_flow(material),task=_flow(task),requirements=_flow(requirements),
                ideas=_flow(buckets['ideas']),analysis=_flow(buckets['analysis']),sample=_flow(buckets['sample']),
                meta=_metadata(meta,number),score=score[1] if score else '',tags=[],warnings=warnings,
                evidence=_evidence(rows[start:start+1]+body,arows))


def parse_exam(pages, answers, meta):
    """Return proposed local-bank entries; callers assign stable ids and request review."""
    rows=_rows(pages); arows=_rows(answers)
    for i,r in enumerate(rows):
        if i and BANNER.fullmatch(_tight(r.text)) and any(QUESTION.match(x.text) for x in rows[:i]):
            if not arows: arows=rows[i+1:]
            rows=rows[:i]; break
    regions=[]; wanted={}
    i=0
    while i<len(rows):
        text=_tight(rows[i].text)
        m=QUESTION.match(rows[i].text)
        if POEM.match(text) or POEM_HEADING.match(text):
            start=i;i+=1
            span=QUESTION_RANGE.search(text)
            while i<len(rows):
                t=_tight(rows[i].text); q=QUESTION.match(rows[i].text)
                if (SECTION.match(t) or ((q and re.match(r'(?:补写|默写|阅读下面的材料|根据要求写)',q[2].strip()))) or
                    ((POEM.match(t) or POEM_HEADING.match(t)) and i>start+1)):break
                if POEM.match(t):
                    span=QUESTION_RANGE.search(t)
                if q and span and not (int(span[1]) <= int(q[1]) <= int(span[2] or span[1])):
                    break
                if q:wanted[q[1]]='poetry'
                i+=1
            regions.append(('poetry',start,i))
        elif (m and ESSAY_INTRO.match(_tight(m[2]))) or (ESSAY_HEADING.match(text) and i+1<len(rows) and QUESTION.match(rows[i+1].text)):
            if ESSAY_HEADING.match(text):i+=1
            start=i; m=QUESTION.match(rows[start].text);wanted[m[1]]='essay'
            i+=1
            while i<len(rows):
                if ESSAY_HEADING.match(_tight(rows[i].text)) or SECTION.match(_tight(rows[i].text)) or QUESTION.match(rows[i].text):
                    break
                i+=1
            regions.append(('essay',start,i))
        else:i+=1
    keys=_keyblocks(arows,wanted); records=[]
    for kind,start,end in regions:
        rec=(_poetry if kind=='poetry' else _essay)(rows,start,end,meta,keys)
        if rec:records.append(rec)
    return records
