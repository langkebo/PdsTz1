#!/usr/bin/env python3
"""
FOFA/扫描结果 xlsx 筛选脚本 — 从批量扫描结果中提取有效目标
用法:
  python fofa_filter_xlsx.py -i res.xlsx -o filtered.xlsx
  python fofa_filter_xlsx.py -i res.xlsx --min-len 500  (过滤掉小于500字节的页面)

功能:
  1. 过滤 code=200 的有效页面
  2. 按 content-length 去重（相同长度只留第一个）
  3. 可选过滤长度范围
  4. 输出 xlsx + txt 两种格式
"""
import sys, os, json, argparse
from pathlib import Path

try:
    import openpyxl
except ImportError:
    os.system('pip install openpyxl -q')
    import openpyxl

def read_xlsx(path):
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.active
    headers = [cell.value for cell in ws[1]]
    data = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if any(v is not None for v in row):
            data.append(dict(zip(headers, row)))
    wb.close()
    return data

def write_xlsx(path, data):
    if not data:
        print('无数据可导出')
        return
    wb = openpyxl.Workbook()
    ws = wb.active
    headers = list(data[0].keys())
    ws.append(headers)
    for row in data:
        ws.append([row.get(h, '') for h in headers])
    wb.save(path)
    print(f'导出: {path} ({len(data)} 条)')

def main():
    parser = argparse.ArgumentParser(description='FOFA/扫描结果 xlsx 筛选工具')
    parser.add_argument('-i', '--input', required=True, help='输入 xlsx 文件')
    parser.add_argument('-o', '--output', default='filtered.xlsx', help='输出 xlsx 文件')
    parser.add_argument('--txt', help='额外输出 txt 文件（每行一个 URL）')
    parser.add_argument('--code', type=int, default=200, help='过滤 HTTP 状态码 (默认 200)')
    parser.add_argument('--min-len', type=int, default=0, help='最小 content-length')
    parser.add_argument('--max-len', type=int, default=0, help='最大 content-length')
    parser.add_argument('--dedup-len', action='store_true', default=True, help='按 length 去重 (默认开启)')
    parser.add_argument('--title-kw', help='标题包含关键词 (逗号分隔)')
    parser.add_argument('--title-exclude', help='标题排除关键词 (逗号分隔)')
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f'文件不存在: {args.input}')
        sys.exit(1)

    # 读取
    data = read_xlsx(args.input)
    print(f'读取: {len(data)} 条')

    # 过滤状态码
    status_field = 'statuscode' if 'statuscode' in data[0] else 'code'
    code_field = status_field
    if code_field not in data[0]:
        print(f'未找到状态码字段, 可用字段: {list(data[0].keys())}')
        s = [d for d in data if d.get('statuscode', d.get('code', '')) == str(args.code)]

    filtered = [d for d in data if str(d.get(code_field, '')).isdigit() and int(d.get(code_field, 0)) == args.code]
    print(f'code={args.code}: {len(filtered)} 条')

    # 过滤长度
    len_field = 'length' if 'length' in data[0] else 'size'
    if args.min_len > 0:
        filtered = [d for d in filtered if d.get(len_field, 0) and int(d.get(len_field, 0)) >= args.min_len]
        print(f'最小长度 >={args.min_len}: {len(filtered)} 条')
    if args.max_len > 0:
        filtered = [d for d in filtered if d.get(len_field, 0) and int(d.get(len_field, 0)) <= args.max_len]
        print(f'最大长度 <={args.max_len}: {len(filtered)} 条')

    # 按长度去重
    if args.dedup_len:
        seen_lens = set()
        deduped = []
        for d in filtered:
            l = d.get(len_field, 0)
            if l not in seen_lens:
                seen_lens.add(l)
                deduped.append(d)
        filtered = deduped
        print(f'按长度去重: {len(filtered)} 条')

    # 标题过滤
    if args.title_kw:
        kws = [k.strip().lower() for k in args.title_kw.split(',')]
        filtered = [d for d in filtered if any(kw in str(d.get('title', '')).lower() for kw in kws)]
        print(f'标题包含关键词: {len(filtered)} 条')
    if args.title_exclude:
        kws = [k.strip().lower() for k in args.title_exclude.split(',')]
        filtered = [d for d in filtered if not any(kw in str(d.get('title', '')).lower() for kw in kws)]

    # 输出
    if args.output:
        write_xlsx(args.output, filtered)

    if args.txt:
        url_field = 'url' if 'url' in filtered[0] else 'host'
        with open(args.txt, 'w', encoding='utf-8') as f:
            for d in filtered:
                url = d.get(url_field, '')
                if url:
                    # 补全协议
                    if not url.startswith('http'):
                        port = str(d.get('port', 80))
                        proto = 'https' if port in ('443', '8443') else 'http'
                        url = f'{proto}://{url}'
                    f.write(url + '\n')
        print(f'导出: {args.txt} ({len(filtered)} 条)')

    # 打印摘要
    print(f'\n摘要:')
    for d in filtered[:20]:
        title = str(d.get('title', ''))[:40]
        url = d.get('url', d.get('host', ''))
        print(f'  [{d.get(code_field, "")}] {url:50s} {title}')

if __name__ == '__main__':
    main()
