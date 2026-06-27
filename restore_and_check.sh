#!/bin/bash
set -e
cd /opt/okx_quant/strategies
cp futures_hedge.py.bak4 futures_hedge.py
cd /opt/okx_quant
python3 -c "import py_compile; py_compile.compile('strategies/futures_hedge.py', doraise=True); print('SYNTAX OK')"
echo 'RESTORE_DONE'
