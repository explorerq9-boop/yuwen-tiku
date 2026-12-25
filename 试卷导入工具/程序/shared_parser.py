"""Run the bank's own extraction and admission rules in the macOS JavaScript engine."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys


# Only the bank supplies program text. Exam text and the selected paths enter the
# isolated JSContext as a JSON string. This context has no automation/file bindings.
JXA = """
ObjC.import('Foundation');
ObjC.import('JavaScriptCore');
function run(){
  const data=$.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
  const envelope=JSON.parse(ObjC.unwrap($.NSString.alloc.initWithDataEncoding(data,$.NSUTF8StringEncoding)));
  const ctx=$.JSContext.alloc.init;
  function evaluate(script){
    const value=ctx.evaluateScript(script);
    const error=ctx.exception;
    if (error && !error.isNil() && !error.isUndefined) throw Error(String(ObjC.unwrap(error.valueForProperty('message').toObject)));
    return value;
  }
  evaluate(envelope.parser);
  ctx.setObjectForKeyedSubscript($(JSON.stringify(envelope.args)), 'inputJSON');
  evaluate(`const params=JSON.parse(inputJSON);
    const signatures=[];
    params.makeId=(...parts)=>String(signatures.push(parts.join('|'))-1);
    let finished='';
    dropParseExam(params).then(packet=>{
      packet.typeLabels=Object.fromEntries(Object.entries(TYPES).map(([key,t])=>[key,t.label]));
      finished=JSON.stringify({packet,signatures});
    }).catch(error=>{finished=JSON.stringify({error:String(error)});});`);
  return ObjC.unwrap(evaluate('finished').toObject);
}
"""


class SharedParserUnavailable(RuntimeError):
    pass


def parser_from_bank(bank):
    if sys.platform != 'darwin' or not Path('/usr/bin/osascript').is_file():
        raise SharedParserUnavailable('当前系统未提供 macOS JavaScriptCore')
    try:
        source = Path(bank).read_text(encoding='utf-8')
        def part(start, end):
            a = source.index(start)
            return source[a:source.index(end, a)]
        # These spans only contain type definitions, source checks, and the parser.
        schema = part('const TYPES = {', 'function fld(label,')
        source_check = part('function dropNamedSource(', 'async function dropOpenSource(')
        checks = part('const examEmptyContent=', 'function examAddition(')
        start = source.index('const dropParseExam = (() => {')
        parser = source[start:source.index('\n})();', start)+len('\n})();')]
        if 'makeId=recordId' not in parser or 'Object.assign(TYPES,' not in schema:
            raise ValueError('题库尚未支持通用题型')
        return '\n'.join([schema, source_check, checks, parser])
    except (OSError, ValueError) as exc:
        raise SharedParserUnavailable('无法取得关联题库的通用解析器') from exc


def parse_with_bank(script, **args):
    payload = json.dumps({'parser': script, 'args': args}, ensure_ascii=False)
    result = subprocess.run(['/usr/bin/osascript', '-l', 'JavaScript', '-e', JXA],
                            input=payload, capture_output=True, text=True)
    if result.returncode or not result.stdout.strip():
        raise SharedParserUnavailable(result.stderr.strip() or 'JavaScriptCore 未返回结果')
    try:
        reply = json.loads(result.stdout)
    except ValueError as exc:
        raise SharedParserUnavailable('JavaScriptCore 返回了未知格式') from exc
    if 'error' in reply:
        raise SharedParserUnavailable(reply['error'])
    packet = reply['packet']
    for q in packet['questions']:
        # Native hashlib gives the same bytes as browser crypto.subtle.digest.
        temporary = q['id']
        signature = reply['signatures'][int(temporary)].encode('utf-8')
        q['id'] = 'exam-' + hashlib.sha256(signature).hexdigest()[:32]
        for sub in q.get('subs', []):
            if not sub['id'].startswith(temporary+'-s'):
                raise ValueError('原试题编号无法校验')
            sub['id'] = q['id'] + sub['id'][len(temporary):]
    return packet
