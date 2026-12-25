"""Local exam importer. Produces review files without writing to the question bank."""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import sys
import tempfile
import unicodedata
from urllib.parse import quote

from exam_files import ROLE_DIRS, discover, extract
from exam_parse import parse_exam
from shared_parser import SharedParserUnavailable, parser_from_bank, parse_with_bank

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
BANK = TOOL.parent / '语文题库.html'
PACKET_NAME = '待审试题.json'
PREVIEW_NAME = '试导预览.html'


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def document(path, corrections, signature):
    pages, unit, notes = extract(path)
    repaired = set()
    entries = corrections.get(signature, {})
    if entries and unit == '页':
        working = []
        for num, content in pages:
            replacement = entries.get(str(num))
            if not content.strip() and replacement:
                content = replacement
                repaired.add(num)
            working.append((num, content))
        pages = working
        if repaired:
            notes = [n for n in notes if '整份 PDF 未读到文字层' not in n and '页无可提取文字' not in n]
            remaining = [str(n) for n, value in pages if not value.strip()]
            if remaining:
                notes.append('第 ' + '、'.join(remaining) + ' 页无可提取文字，需查看原件。')
            positions = '、'.join(str(n) for n in sorted(repaired))
            notes.append('第 ' + positions + ' 页的目标题段已对照扫描图手工校录，仅补入本次诗歌、作文涉及的部分。')
    return pages, unit, notes, repaired


def locator(evidence, prefix, unit):
    start = evidence.get(prefix + '_start')
    end = evidence.get(prefix + '_end')
    if not start:
        return ''
    span = str(start) if not end or start == end else f'{start}–{end}'
    return f'第 {span} {unit}'


def includes_transcription(evidence, kind, positions):
    start = evidence.get(kind + '_start')
    end = evidence.get(kind + '_end') or start
    return bool(start) and any(start <= p <= end for p in positions)


def prepare(records, doc_id, qpath, apath, qunit, aunit, qfixed, afixed):
    seen = Counter()
    for rec in records:
        meta = rec['meta']
        key = (rec['type'], meta['number'])
        seen[key] += 1
        signature = '|'.join((doc_id, *key, str(seen[key])))
        rec['id'] = 'exam-' + hashlib.sha256(signature.encode('utf-8')).hexdigest()[:32]
        evidence = rec.pop('evidence')
        notes = rec.pop('warnings', [])
        meta.update(questionFile=str(qpath), questionLocator=locator(evidence, 'question', qunit),
                    answerFile=str(apath or (qpath if evidence['answer_start'] else '')),
                    answerLocator=locator(evidence, 'answer', aunit))
        for kind, pages, name in [('question', qfixed, '题面'), ('answer', afixed, '答案')]:
            if includes_transcription(evidence, kind, pages):
                notes.append(name + '含手工校录的扫描页题段。')
        rec['reviewWarnings'] = list(dict.fromkeys(notes))
        sub_counts = Counter()
        for sub in rec.get('subs', []):
            num = sub['number']
            sub_counts[num] += 1
            sub['id'] = f"{rec['id']}-s{num}-{sub_counts[num]}"
            bounds = sub.pop('evidence', {})
            sub.update(questionFile=meta['questionFile'], answerFile=meta['answerFile'],
                       questionLocator=locator(bounds, 'question', qunit),
                       answerLocator=locator(bounds, 'answer', aunit))
    return records


def content_key(value):
    """Ignore wrappers, line breaks and punctuation when checking placeholders or repeats."""
    text = unicodedata.normalize('NFKC', str(value or '')).lower()
    return ''.join(c for c in text if c.isalnum())


EMPTY_CONTENT = re.compile(
    r'(?:(?:参考)?(?:答案|详解|解析|解答|分析|审题分析|审题解析|参考立意|范文|评分说明))?'
    r'(?:略|详略|省略|无|暂无|未提供|未找到|未查到|暂无提供|未收录|暂缺|待补|待补充|待补录|'
    r'待完善|待核实|未知|同上|见上|见下|不详|没有提供|示例略|无内容|'
    r'(?:见|详见|参见)(?:详解|解析|答案|原卷|原文|上文|下文|附件|评分标准)|x+|none|null|na)?'
    r'(?:(?:相应|相关)?(?:答案|解析|详解))?'
)
SCORING_TERMS = re.compile(
    r'评分(?:标准|细则|说明|参考|办法)?|赋分|给分|得分|不得分|扣分|酌情|酌|答案合理|言之有理|'
    r'意思对即可|意对即可|意思相近即可|即可|均可|亦可|均|可|得|给|共|满分|本小题|每小题|本题|'
    r'答对|答出|答错|选对|选错|错选|漏选|多选|每点|每条|每项|一点|两点|三点|本项|最高|最多|'
    r'按照?|参照|高考|作文|当年|今年|执行|评阅|标准|不超过|分|[0-9一二三四五六七八九十]+'
)
CHOICE_RESTATEMENT = re.compile(r'(?:(?:本题|正确|参考|故|应)?(?:答案|选择|选|为|是|应选|故选|选项)*)?[a-h](?:选项|项)?(?:错误|正确|不正确|符合题意)?')


def has_content(value):
    key = content_key(value)
    if not key or EMPTY_CONTENT.fullmatch(key):
        return False
    if re.match(r'^(?:作文)?评分(?:标准|细则|说明|参考|办法)', key):
        return False
    return bool(SCORING_TERMS.sub('', key))


def eligibility(record, item, duplicate_number):
    essay = record['type'] == 'essay'
    meta = record['meta']
    if essay:
        answers = [a for a in (record['ideas'], record['sample']) if has_content(a)]
        loc = meta['answerLocator']
    else:
        value = item['answer']
        answers = [value] if has_content(value) else []
        if item['options'] and content_key(value).upper() not in list('ABCDEFGH'[:len(item['options'])]):
            answers = []
        loc = item['answerLocator']
    why = []
    if not answers:
        why.append('缺少可核实的参考立意或范文' if essay else '缺少可核实的答案')
    analysis = item['analysis']
    analysis_key = content_key(analysis)
    if (not has_content(analysis) or CHOICE_RESTATEMENT.fullmatch(analysis_key) or
        any(analysis_key == content_key(a) for a in answers)):
        why.append('缺少独立的审题解析' if essay else '缺少独立解析')
    if (answers or has_content(analysis)) and not (meta['answerFile'] and loc):
        why.append('未定位到对应答案及解析的出处')
    if duplicate_number:
        why.append('原卷题号重复，无法确认对应答案')
    return why


def filter_candidates(records, detail):
    """Remove missing subquestions *after* preparing stable record and subquestion IDs."""
    eligible = []
    numbers = Counter(s['number'] for rec in records if rec['type']=='poetry' for s in rec['subs'])
    for rec in records:
        if rec['type']=='essay':
            numbers[rec['meta']['number']] += 1
    for rec in records:
        meta = rec['meta']
        poetry = rec['type']=='poetry'
        kept = []
        rejected = {}
        for item in rec['subs'] if poetry else [rec]:
            number = item['number'] if poetry else meta['number']
            reasons = eligibility(rec, item, numbers[number] > 1)
            if not reasons:
                kept.append(item)
                continue
            excluded = dict(type=rec['type'], number=number, reasons=reasons,
                            questionLocator=item['questionLocator'] if poetry else meta['questionLocator'])
            detail['excluded'].append(excluded)
            rejected[number] = reasons
        if rejected and poetry:
            warnings = []
            for warning in rec['reviewWarnings']:
                match = re.match(r'第(\d+)题', warning)
                if match and match[1] in rejected:
                    if '暂缺可核实的答案' not in warning:
                        rejected[match[1]].append(warning)
                else:
                    warnings.append(warning)
            rec['reviewWarnings'] = warnings
        if not kept:
            continue
        if poetry and rejected:
            rec['subs'] = kept
            meta['number'] = '、'.join(s['number'] for s in kept)
            spans = [int(n) for s in kept for n in re.findall(r'\d+', s['answerLocator'])]
            meta['answerLocator'] = locator({'answer_start': min(spans), 'answer_end': max(spans)},
                                            'answer', kept[0]['answerLocator'][-1])
        eligible.append(rec)
    return eligible


def merge_duplicates(records):
    """Keep one copy per original item; sibling subquestions may cite different files."""
    unique = {}
    for rec in records:
        existing = unique.get(rec['id'])
        if existing is None:
            unique[rec['id']] = rec
            continue
        if 'subs' in rec:
            known = {s['id'] for s in existing['subs']}
            new_subs = [s for s in rec['subs'] if s['id'] not in known]
            if new_subs:
                existing['subs'].extend(new_subs)
                existing['subs'].sort(key=lambda s: int(s['number']))
                existing['meta']['number'] = '、'.join(s['number'] for s in existing['subs'])
                existing['reviewWarnings'] = list(dict.fromkeys(existing['reviewWarnings'] + rec['reviewWarnings']))
    return list(unique.values())


def batch(entries, corrections, bank=BANK, types=None):
    questions, files = [], []
    type_labels = {}
    try:
        script = parser_from_bank(bank)
        fallback_note = ''
    except SharedParserUnavailable as exc:
        script = None
        fallback_note = str(exc)
    for index, entry in enumerate(entries, 1):
        qp, ap = entry['question_path'], entry['answer_path']
        notes = list(entry['warnings'])
        detail = dict(title=entry['title'], questionFile=str(qp or ''), answerFile=str(ap or ''),
                      notes=notes, ids=[], excluded=[], eligibleSubIds={})
        files.append(detail)
        print(f"[{index}/{len(entries)}] {entry['title']}", flush=True)
        if not qp or entry['status'] == 'unsupported':
            detail['status'] = '仅有答案' if not qp else '未拆题'
            continue
        try:
            qid = digest(qp)
            pages, qunit, qnotes, qfixed = document(qp, corrections, qid)
            notes.extend('原卷 · ' + w for w in qnotes)
            if not any(t.strip() for _, t in pages):
                detail['status'] = '待识别文字'
                continue
            answers, aunit, afixed = [], qunit, qfixed
            usable_answer = None
            aid = qid
            if ap:
                try:
                    aid = digest(ap)
                    answers, aunit, anotes, afixed = document(ap, corrections, aid)
                    notes.extend('答案 · ' + w for w in anotes)
                    if any(t.strip() for _, t in answers):
                        usable_answer = ap
                    else:
                        aunit, afixed = qunit, qfixed
                except Exception as exc:
                    notes.append('答案文件读取失败，可先审阅题面。' + str(exc))
            meta = dict(paper=entry['title'], year=entry['year'], cohort=entry['cohort'], region=entry['region'])
            packet = None
            if script:
                try:
                    parse_args = dict(pages=pages, answers=answers, meta={**meta, 'questionFile':str(qp), 'answerFile':str(usable_answer or qp)},
                                      questionDigest=qid, answerDigest=aid if usable_answer else qid,
                                      questionUnit=qunit, answerUnit=aunit, questionCorrectedPages=sorted(qfixed), answerCorrectedPages=sorted(afixed))
                    if types:
                        parse_args['enabledTypes'] = types
                    packet = parse_with_bank(script, **parse_args)
                except SharedParserUnavailable as exc:
                    fallback_note = str(exc)
            if packet is not None:
                recs = packet['questions']
                detail['excluded'] = packet['excluded']
                notes.extend(packet['notes'])
                type_labels.update(packet['typeLabels'])
            else:
                notes.append('本次使用兼容解析器，仅识别诗歌和作文。' + fallback_note)
                recs = prepare(parse_exam(pages, answers, meta), qid, qp, usable_answer, qunit, aunit, qfixed, afixed)
                if types:
                    recs = [r for r in recs if r['type'] in types]
                recs = filter_candidates(recs, detail)
            if not recs and not detail['excluded']:
                detail['status'] = '未识别到所选题型'
                continue
            detail['ids'] = [r['id'] for r in recs]
            detail['eligibleSubIds'] = {r['id']: [s['id'] for s in r['subs']] for r in recs if 'subs' in r}
            detail['status'] = f'{len(recs)} 条待审' if recs else '无符合入库条件的题目'
            questions.extend(recs)
        except Exception as exc:
            detail['status'] = '读取失败'
            notes.append(str(exc))
    return {'format': 'shiti-exam-import-v1', 'questions': merge_duplicates(questions), 'files': files, 'typeLabels': type_labels}


def js_value(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c').replace('\u2028', r'\u2028').replace('\u2029', r'\u2029')


def write_batch(packet, directory, bank):
    directory.mkdir(parents=True, exist_ok=True)
    preview = directory / PREVIEW_NAME
    payload = directory / PACKET_NAME
    if payload.exists() or preview.exists():
        raise FileExistsError('该位置已经有另一批待审资料，请选择新目录。')
    url = quote(os.path.relpath(bank, directory), safe='/')
    layout = (HERE / 'preview.html').read_text(encoding='utf-8')
    layout = layout.replace('/*BANK_URL*/', js_value(url)).replace('/*SESSION*/', js_value(secrets.token_hex(16))).replace('/*DATA*/', js_value(packet))
    payload.write_text(json.dumps(packet, ensure_ascii=False, indent=2), encoding='utf-8')
    preview.write_text(layout, encoding='utf-8')
    return preview


PICKER = r"""
ObjC.import('AppKit');
function run() {
    const app = $.NSApplication.sharedApplication;
    app.setActivationPolicy($.NSApplicationActivationPolicyAccessory);
    app.activateIgnoringOtherApps(true);
    const alert = $.NSAlert.alloc.init;
    alert.messageText = '这次想整理哪些试卷？';
    alert.informativeText = '可先选几份试卷试导，也可一次处理整个文件夹。';
    for (const label of ['选几份试卷', '选整个文件夹', '取消']) alert.addButtonWithTitle(label);
    const choice = Number(alert.runModal);
    if (choice !== 1000 && choice !== 1001) return 'null';
    const folder = choice === 1001;
    const panel = $.NSOpenPanel.openPanel;
    panel.canChooseDirectories = folder;
    panel.canChooseFiles = !folder;
    panel.allowsMultipleSelection = !folder;
    panel.prompt = folder ? '选择文件夹' : '选择试卷';
    panel.message = folder ? '将同时检查子文件夹。' : '按住 Command 可多选。只选原卷，也会匹配同目录下的答案。';
    if (Number(panel.runModal) !== 1) return 'null';
    const paths = [];
    for (let i=0; i<panel.URLs.count; i++) paths.push(ObjC.unwrap(panel.URLs.objectAtIndex(i).path));
    return JSON.stringify({folder:folder, paths:paths});
}
"""


def choose_input():
    result = subprocess.run(['/usr/bin/osascript', '-l', 'JavaScript', '-e', PICKER], capture_output=True, text=True)
    if result.returncode:
        if not sys.stdin.isatty():
            raise RuntimeError('无法打开系统文件选择器，可通过 --files 或目录参数指定试卷。' + result.stderr.strip())
        print('系统选取窗口没有打开。可以从访达把试卷文件夹或几份原卷拖到此窗口。')
        value = input('拖入后按回车，直接回车取消：').strip()
        if not value:
            return None, []
        direct = Path(value).expanduser()
        paths = [direct] if len(value) < 1000 and direct.exists() else [Path(s).expanduser() for s in shlex.split(value)]
        if len(paths) == 1 and paths[0].is_dir():
            return paths[0], []
        if not paths or not all(p.is_file() for p in paths):
            raise ValueError('请选择一个已有目录，或一组已有试卷文件。')
        return None, paths
    selected = json.loads(result.stdout)
    if not selected or not selected['paths']:
        return None, []
    paths = [Path(p) for p in selected['paths']]
    return (paths[0], []) if selected['folder'] else (None, paths)


def selected_entries(paths):
    wanted = {p.expanduser().resolve() for p in paths}
    roots = {p.parent.parent if p.parent.name in ROLE_DIRS else p.parent for p in wanted}
    results = {}
    for root in sorted(roots):
        for entry in discover(root):
            pair = entry['question_path'], entry['answer_path']
            if any(p in wanted for p in pair):
                results[pair] = entry
    return list(results.values())


def main():
    parser = argparse.ArgumentParser(description='按题型将本地试卷拆成待审资料。')
    parser.add_argument('folder', nargs='?', type=Path, help='试卷目录，省略时用访达选择')
    parser.add_argument('--files', nargs='+', type=Path, help='只处理这些原卷或答案，并匹配对应文件')
    parser.add_argument('--types', nargs='+', help='仅处理指定题型，如 modern classical poetry recitation language essay；默认处理全部')
    parser.add_argument('--only', action='append', default=[], help='仅处理此文件名所在的试卷组，可重复指定')
    parser.add_argument('--output', type=Path, help='写入指定的新目录')
    parser.add_argument('--bank', type=Path, default=BANK, help='本地题库 HTML 的路径')
    parser.add_argument('--no-open', action='store_true', help='生成结果后不启动浏览器')
    args = parser.parse_args()
    folder, files = args.folder, args.files or []
    if folder and files:
        parser.error('可以指定一个目录，或使用 --files 选文件。')
    if not folder and not files:
        folder, files = choose_input()
    if not folder and not files:
        return 0
    entries = selected_entries(files) if files else discover(folder)
    if args.only:
        names = set(args.only)
        entries = [e for e in entries if any(p and p.name in names for p in (e['question_path'], e['answer_path']))]
    if not args.bank.is_file():
        print('未找到关联的题库 HTML。可用题库的「本地数据」手动打开待审 JSON。')
    corrections_path = HERE / '已校录扫描页.json'
    corrections = json.loads(corrections_path.read_text(encoding='utf-8')) if corrections_path.is_file() else {}
    packet = batch(entries, corrections, args.bank.expanduser().resolve(), args.types)
    if args.output:
        out = args.output.expanduser().resolve()
    else:
        base = TOOL / '待审结果'
        base.mkdir(exist_ok=True)
        out = Path(tempfile.mkdtemp(prefix=datetime.now().strftime('%Y-%m-%d %H时%M分-'), dir=base))
    preview = write_batch(packet, out, args.bank.expanduser().resolve())
    print(f"共 {len(entries)} 组文件，生成 {len(packet['questions'])} 条候选资料。\n预览：{preview}", flush=True)
    if not args.no_open and sys.platform == 'darwin':
        subprocess.run(['/usr/bin/open', str(preview)], check=True)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print('已取消。')
        sys.exit(130)
    except Exception as exc:
        print('导入未完成：' + str(exc), file=sys.stderr)
        sys.exit(1)
