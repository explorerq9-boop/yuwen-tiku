#!/bin/zsh
tool_dir=${0:A:h}
if [[ -x /usr/bin/python3 ]] && /usr/bin/python3 -c 'import sys;sys.exit(sys.version_info < (3,9))' >/dev/null 2>&1; then
  runner=/usr/bin/python3
else
  runner=$(command -v python3)
fi
if [[ -z "$runner" ]]; then
  print "需要 Python 3.9 或以上版本。安装后再次打开本工具。"
  read -k 1 '?按任意键结束。'
  exit 1
fi
PYTHONDONTWRITEBYTECODE=1 "$runner" "$tool_dir/程序/run_import.py" "$@"
result=$?
if (( result != 0 )); then
  read -k 1 '?按任意键结束。'
fi
exit $result
