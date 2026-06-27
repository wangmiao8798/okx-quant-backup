path = '/opt/okx_quant/strategies/futures_hedge.py'
with open(path, 'r') as f:
    lines = f.readlines()
for idx in [851, 855]:
    stripped = lines[idx].lstrip()
    lines[idx] = ' ' * 20 + stripped
with open(path, 'w') as f:
    f.writelines(lines)
print(f'Line 851: {repr(lines[851][:40])}')
print(f'Line 855: {repr(lines[855][:40])}')
print('Done')
