"""Read documents from a selected directory and match test papers to answer sheets.

The macOS PDFKit adapter needs only Python's standard library and osascript.
No source file is modified. DOCX positions are paragraph numbers, not guessed pages.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict


READABLE = {'.docx', '.pdf'}
OTHER_DOCUMENTS = {'.doc', '.wps', '.jpg', '.jpeg', '.png', '.tif', '.tiff', '.heic', '.xls', '.xlsx'}
ANSWER = re.compile(r'(?:参考答案|答案(?:解析|详解|详析)?|解答|解析版|详解版|评分(?:说明|标准|参考|细则)|教师版)')
COMBINED = re.compile(r'(?:含|附|内附)(?:参考)?(?:答案|解析)|(?:试[卷题]|问卷|原卷|真题|语文)\s*(?:及|与|附|含|和|\+)\s*(?:参考)?(?:答案|解析)')
ROLE_TERMS = re.compile(r'答案及评分(?:细则|标准|参考)|答案(?:与|及|和)解析|参考答案|答案详解|答案解析|答案|评分(?:说明|标准|参考|细则)|详析|解析版|详解版|教师版|原卷版|学生版|原卷|试题卷|试题|试卷|问卷|题本|答案卷|答卷')
ROLE_DIRS = {'试题', '试卷', '原卷', '题目', '答案', '参考答案', '答案卷', '解析', '题本', '问卷', '评分参考'}
PDFKIT = r"""
ObjC.import('Foundation');
ObjC.import('PDFKit');
function run(argv) {
  const document = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath($(argv[0])));
  if (!document || !document.pageCount) throw Error('PDF无法打开或没有页面');
  if (document.isLocked) throw Error('PDF已加密');
  const pages = [];
  for (let i = 0; i < document.pageCount; i++) {
    const text = ObjC.unwrap(document.pageAtIndex(i).string);
    pages.push(typeof text === 'string' ? text : '');
  }
  return JSON.stringify(pages);
}
"""


def _fold(text):
    return unicodedata.normalize('NFKC', text).strip()


def _role(path):
    stem = _fold(path.stem)
    # Some downloaded bundles prepend the full package name to each file. The actual
    # document title is repeated after whitespace, with its own final question/answer suffix.
    chunks = re.split(r'\s+', stem)
    if len(chunks) > 1 and COMBINED.search(stem):
        last = chunks[-1]
        if len(last) > 5 and last[:5] in ' '.join(chunks[:-1]):
            stem = last
    if COMBINED.search(stem):
        return 'combined'
    if ANSWER.search(stem) or _fold(path.parent.name) in {'答案', '参考答案', '解析', '答案卷', '评分参考'}:
        return 'answer'
    return 'question'


def _key(path, root):
    name = _fold(path.stem).casefold()
    name = COMBINED.sub(' ', name)
    name = ROLE_TERMS.sub(' ', name)
    # Keep dates, exam numbers, A/B, and other subject names. All explicitly matched
    # papers must also share a directory, except sibling directories named only by role.
    name = re.sub(r'语文|word版|pdf版', '', name)
    name = ''.join(c for c in name if c.isalnum())
    directory = path.parent
    if directory != root and _fold(directory.name) in ROLE_DIRS:
        directory = directory.parent
    return directory, name


def _title(path):
    name = _fold(path.stem)
    # Only remove a role at the end. Embedded markers sometimes belong to bundle names.
    return re.sub(r'(?:[+\-—_\s(（]*(?:含|附)?(?:参考)?(?:答案(?:解析)?|解析版|原卷版)[）)]?)$', '', name).strip() or name


def _meta(title):
    cohort = re.search(r'(?<!\d)((?:19|20)\d\d)届', title)
    years = re.sub(r'(?<!\d)(?:19|20)\d\d\s*[-–—~至/]\s*(?:19|20)\d\d(?:学年度?|年度?)?', '', title)
    matches = set(re.findall(r'(?<!\d)((?:19|20)\d\d)年(?!度|级)', years))
    matches.update(re.findall(r'(?<!\d)((?:19|20)\d\d)[./-](?:0?[1-9]|1[012])(?:[./-]\d\d?)?(?!\d)', years))
    places = re.findall(r'北京|天津|上海|重庆|河北|山西|辽宁|吉林|黑龙江|江苏|浙江|安徽|福建|江西|山东|河南|湖北|湖南|广东|海南|四川|贵州|云南|陕西|甘肃|青海|内蒙古|广西|西藏|宁夏|新疆|成都|郴州|赤峰|广州|武汉|杭州|南京|济南|长沙|深圳|南昌|合肥|沈阳|长春|福州|厦门|青岛|太原', title)
    return {'cohort': cohort.group(1) if cohort else '',
            'year': next(iter(matches)) if len(matches) == 1 else '',
            'region': '·'.join(dict.fromkeys(places))}


def _entry(question, answer, status, warnings=None):
    p = question or answer
    title = _title(p)
    return dict(question_path=question, answer_path=answer, status=status, title=title,
                warnings=list(warnings or ()), **_meta(title))


def discover(folder):
    """List documents under folder. Ambiguous groups and standalone answers stay visible."""
    root = Path(folder).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    groups = defaultdict(list)
    results = []
    for parent, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith('.') and not (Path(parent) / d).is_symlink())
        for filename in sorted(files):
            if filename.startswith(('.', '~$', '.~')):
                continue
            p = Path(parent) / filename
            suffix = p.suffix.lower()
            if suffix not in READABLE | OTHER_DOCUMENTS or p.is_symlink() or not p.is_file():
                continue
            if suffix not in READABLE:
                results.append(_entry(p, None, 'unsupported', ['该格式暂不拆题。Word 旧格式可另存为 DOCX 后再试。']))
                continue
            if re.search(r'答题(?:卡|纸)|空白答卷', _fold(p.stem)):
                results.append(_entry(p, None, 'unsupported', ['答题卡或答题纸，仅列出文件。']))
                continue
            role = _role(p)
            if role == 'combined':
                results.append(_entry(p, None, 'combined', []))
            else:
                groups[_key(p, root)].append((role, p))
    for (_, name), items in groups.items():
        questions = [p for r, p in items if r == 'question']
        answers = [p for r, p in items if r == 'answer']
        if len(questions) == len(answers) == 1 and name:
            results.append(_entry(questions[0], answers[0], 'paired'))
            continue
        ambiguous = bool(answers and questions)
        note = ['同一标记对应多个文件，或卷名缺少考试标识；未自动配对。'] if ambiguous else []
        for p in questions:
            results.append(_entry(p, None, 'ambiguous' if ambiguous else 'single',
                                  note or ['未配到独立答案文件，仍会检查卷末是否附答案。']))
        for p in answers:
            results.append(_entry(None, p, 'answer_only', note or ['未配到同次考试题卷。']))
    return sorted(results, key=lambda e: str(e['question_path'] or e['answer_path']))


_W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def _paragraph_text(p):
    parts = []
    def visit(n):
        for child in n:
            tag = child.tag
            if tag == _W + 't':
                parts.append(child.text or '')
            elif tag in (_W + 'br', _W + 'cr'):
                parts.append('\n')
            elif tag == _W + 'tab':
                parts.append('\t')
            elif tag not in (_W + 'p', _W + 'del', _W + 'pPr'):
                visit(child)
    visit(p)
    return ''.join(parts).strip()


def _word(path):
    with zipfile.ZipFile(path) as package:
        with package.open('word/document.xml') as document:
            body = ET.parse(document).find(_W+'body')
    if body is None:
        raise ValueError('DOCX 缺少正文。')
    paras = [(i, _paragraph_text(p)) for i, p in enumerate(body.iter(_W+'p'), 1)]
    notes = []
    if any(e.tag in (_W+'drawing', _W+'pict', _W+'object') for e in body.iter()):
        notes.append('文档含图片或嵌入对象，图中文字和图形需对照原件。')
    if not any(t.strip() for _,t in paras):
        notes.append('Word 未读到正文文字，请核对是否为扫描材料。')
    # Word pagination varies by device, font set and printer. Return paragraph positions.
    return paras, '段', notes


def _run(args):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if p.returncode:
        raise RuntimeError(p.stderr.decode('utf8','replace').strip()[-600:] or 'PDF 文字提取失败。')
    return p.stdout.decode('utf8', 'replace')


def _pdfkit(path):
    text = _run(['/usr/bin/osascript', '-l', 'JavaScript', '-e', PDFKIT, str(path)])
    return json.loads(text)


def _pypdf(path):
    from pypdf import PdfReader
    with open(path, 'rb') as f:
        return [p.extract_text() or '' for p in PdfReader(f, strict=False).pages]


def _poppler(path):
    text = _run([shutil.which('pdftotext'), '-layout', '-enc', 'UTF-8', str(path), '-'])
    # Exactly one page break per page, including blank pages.
    return text.removesuffix('\f').split('\f')


def _pdf(path):
    readers = []
    if sys.platform == 'darwin' and os.path.isfile('/usr/bin/osascript'):
        readers.append(_pdfkit)
    if importlib.util.find_spec('pypdf'):
        readers.append(_pypdf)
    if shutil.which('pdftotext'):
        readers.append(_poppler)
    errors = []
    for reader in readers:
        try:
            strings = reader(path)
            if not isinstance(strings,list) or not strings or not all(isinstance(t,str) for t in strings):
                raise ValueError('PDF 页结构无法识别。')
            break
        except (OSError, ValueError, RuntimeError, ImportError) as ex:
            errors.append(str(ex))
        except Exception as ex:
            # Third-party PDF engines expose different exceptions for malformed/encrypted input.
            errors.append(str(ex))
    else:
        raise ValueError('；'.join(errors) or '未找到 PDF 文字读取器。macOS 使用系统 PDFKit；其他系统可安装 pypdf 或 pdftotext。')
    pages = [(i,t.replace('\r\n','\n').replace('\r','\n')) for i,t in enumerate(strings,1)]
    empty = [str(i) for i,t in pages if not t.strip()]
    notes = []
    if len(empty) == len(pages):
        notes.append('整份 PDF 未读到文字层，可能是扫描件，需 OCR 后再导入。')
    elif empty:
        notes.append('第 ' + '、'.join(empty) + ' 页无可提取文字，可能是空白页或扫描页，请核对。')
    if any('\ufffd' in t for _,t in pages):
        notes.append('PDF 中出现无法辨认的字符，请与原卷逐题核对。')
    return pages, '页', notes


def extract(path):
    """Return ([(original_1based_page_or_paragraph, text), ...], unit, warnings)."""
    path = Path(path).resolve()
    if path.suffix.lower() == '.docx':
        return _word(path)
    if path.suffix.lower() == '.pdf':
        return _pdf(path)
    raise ValueError('暂不支持读取 ' + path.suffix + '。')
