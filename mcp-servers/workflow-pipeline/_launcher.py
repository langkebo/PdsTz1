# -*- coding: utf-8 -*-
"""
====================================================================
 A线 硬核启动器 v2.0 — fs.exe(fscan) 引擎
====================================================================
管道写死：
  IP/域名 → fs.exe(-np -nobr -nopoc) → 等进程退出 → 提URL
  → url.txt → SPRAY+EHole → 等SPRAY退出→filter → 等EHole退出
  → 全部归档到 results/YYYYMMDD_HHMMSS/

每环节独立分目录存档，结果可视化留存。
====================================================================
"""
import os, sys, json, time, re, shutil, subprocess
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG  = os.path.join(BASE, 'config.json')
STAGE_DIR = os.path.join(BASE, 'results', datetime.now().strftime('%Y%m%d_%H%M%S'))

# ============================================================
# 工具启动 / 进程探测 — 跨平台（Windows 新控制台；POSIX 独立会话）
# ============================================================

def launch_async(title, workdir, exe, args):
    """后台启动工具进程，不阻塞主流程"""
    if os.name == 'nt':
        os.system('start "' + title + '" /D "' + workdir + '" ' + exe + ' ' + args)
    else:
        try:
            subprocess.Popen(args if isinstance(args, (list, tuple)) else [exe] + args.split(),
                             cwd=workdir, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            print(f'  [WARN] 启动 {exe} 失败: {e}')

def kill_old():
    for p in ['spray.exe', 'ehole.exe', 'fs.exe']:
        if os.name == 'nt':
            os.system('taskkill /f /im ' + p + ' 2>nul')
        else:
            try:
                subprocess.run(['pkill', '-f', p], capture_output=True)
            except Exception:
                pass

def clean_root():
    for f in ['url.txt', 'result.txt', 'ip.txt', '_fscan_urls.txt',
              'res.json', 'ehole_result.txt', 'ehole_result.xlsx', 'ehole_result.json', 'ehole_second.txt',
              'filtered_targets.txt', 'res_processed.txt', '_spray_200_urls.txt']:
        fp = os.path.join(BASE, f)
        if os.path.exists(fp): os.remove(fp)

# ============================================================
# 辅助
# ============================================================

def is_url(s):
    return s.strip().startswith(('http://', 'https://'))

def is_running(name):
    if os.name == 'nt':
        return os.system('tasklist 2>nul | findstr /i ' + name + ' >nul') == 0
    try:
        out = subprocess.run(['ps', '-eo', 'args='], capture_output=True, text=True, timeout=5).stdout or ''
        return any(name in line for line in out.splitlines())
    except Exception:
        return False

def load_config():
    d = {"spray_extra_args": "", "ehole_extra_args": "", "spray_dict": "dirv2.txt"}
    if os.path.exists(CONFIG):
        try:
            with open(CONFIG) as f: c = json.load(f)
            for k in d: c.setdefault(k, d[k])
            return c
        except:
            pass
    return d

# ============================================================
# 存档
# ============================================================

def archive(stage, pairs):
    d = os.path.join(STAGE_DIR, stage)
    os.makedirs(d, exist_ok=True)
    n = 0
    for label, src in pairs:
        if os.path.exists(src) and os.path.getsize(src) > 0:
            shutil.copy2(src, os.path.join(d, os.path.basename(src)))
            n += 1
    print('  [ARCHIVE] ' + stage + ': ' + str(n) + ' files')
    return d

# ============================================================
# 从 result.txt 提 URL
# ============================================================

def extract_urls(result_path):
    urls = set()
    if not os.path.exists(result_path):
        return urls
    with open(result_path, 'r', encoding='utf-8', errors='ignore') as f:
        text = f.read()

    for m in re.finditer(r'https?://[^\s"\'<>,;\)\]]+', text):
        u = m.group().rstrip(',.;:)}]')
        if u.startswith(('http://', 'https://')):
            urls.add(u)

    for m in re.finditer(r'\((https?)\)\s+(\S+):(\d+)', text):
        scheme, host, port = m.group(1), m.group(2), m.group(3)
        urls.add(scheme + '://' + host + ':' + port)

    # fscan 原生输出: "x.x.x.x:80 open"
    for line in text.split('\n'):
        parts = line.strip().split()
        if len(parts) >= 2 and parts[0].count(':') == 1 and 'open' in line.lower():
            host, port = parts[0].split(':')
            if port.isdigit():
                urls.add(f'http://{host}:{port}')

    return urls

# ============================================================
# 等进程退出（0.5s 间隔）
# ============================================================

def wait_exit(name, timeout=120):
    """等进程退出（0.5s 间隔）。超时自动 kill 继续，不阻塞管线。"""
    waited = 0
    while is_running(name):
        time.sleep(0.5)
        waited += 0.5
        if waited >= timeout:
            print(f'  [WARN] {name} 超时 {timeout}s，强制结束')
            if os.name == 'nt':
                os.system(f'taskkill /f /im {name} 2>nul')
            else:
                try:
                    subprocess.run(['pkill', '-f', name], capture_output=True)
                except Exception:
                    pass
            return False
    return True

# ============================================================
# 主管道 — 写死
# ============================================================

def launch_pipeline(targets_str):
    cfg = load_config()
    targets = [t.strip() for t in targets_str.split() if t.strip()]
    input_urls  = [t for t in targets if is_url(t)]
    input_hosts = [t for t in targets if not is_url(t)]

    print('=' * 58)
    print('  A线 v2.0 (fs.exe)  ' + datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    print('  存档: ' + STAGE_DIR)
    print('=' * 58)
    print('  URL: ' + str(len(input_urls)) + '  |  IP/域名: ' + str(len(input_hosts)))

    kill_old()
    clean_root()
    os.makedirs(STAGE_DIR, exist_ok=True)

    all_urls = set()

    # ── Stage 1: fs.exe ──────────────────────────
    if input_hosts:
        ip_txt = os.path.join(BASE, 'ip.txt')
        with open(ip_txt, 'w') as f:
            for h in input_hosts:
                f.write(h + '\n')
        result_txt = os.path.join(BASE, 'result.txt')
        if os.path.exists(result_txt):
            os.remove(result_txt)

        print('\n>> [Stage 1/5] fs.exe -hf ip.txt -np -nobr -nopoc -p 常用端口(570个)')
        launch_async('A0-fscan', BASE, 'fs.exe',
            '-hf ip.txt -np -nobr -nopoc -p "21,22,23,25,49,50,53,79,80,81,82,83,85,88,90,110,111,135,139,143,286,389,441,443,444,445,465,500,513,514,543,544,554,873,888,990,993,995,1080,1099,1110,1235,1433,1443,1521,1551,1723,1755,1818,1819,1820,1888,1889,1900,2000,2001,2049,2121,2181,2211,2222,2235,2375,2717,2888,2903,2999,3000,3001,3121,3306,3334,3389,3443,3986,4000,4001,4009,4334,4430,4433,4443,4500,4600,4601,4602,4899,5000,5001,5002,5009,5051,5060,5081,5101,5190,5222,5280,5357,5432,5443,5559,5561,5566,5600,5601,5602,5631,5666,5800,5860,5900,5985,6000,6001,6002,6004,6010,6011,6012,6013,6014,6015,6016,6017,6018,6019,6020,6022,6025,6026,6028,6030,6033,6055,6056,6057,6071,6072,6073,6074,6075,6105,6106,6107,6108,6109,6110,6111,6112,6113,6114,6115,6116,6117,6118,6119,6120,6121,6122,6123,6124,6125,6126,6127,6128,6129,6130,6131,6132,6133,6134,6135,6140,6141,6142,6143,6144,6145,6146,6147,6148,6149,6150,6151,6152,6153,6154,6155,6156,6157,6158,6159,6160,6161,6162,6163,6164,6165,6166,6167,6168,6169,6170,6171,6379,6502,6503,6600,6601,6602,6603,6604,6605,6610,6612,6615,6616,6629,6646,6666,6668,6777,6888,7000,7001,7002,7003,7004,7005,7011,7012,7017,7041,7050,7051,7070,7071,7074,7198,7199,7241,7242,7243,7280,7441,7515,7600,7601,7608,7615,7616,7618,7641,7676,7700,7701,7702,7703,7704,7705,7706,7707,7708,7709,7711,7721,7761,7769,7771,7772,7774,7775,7776,7777,7778,7779,7780,7788,7805,8000,8001,8002,8003,8004,8005,8006,8007,8008,8009,8010,8011,8015,8018,8022,8042,8060,8076,8080,8081,8082,8083,8084,8085,8086,8087,8088,8089,8090,8091,8092,8094,8098,8099,8161,8180,8181,8189,8191,8200,8211,8280,8311,8380,8381,8384,8412,8413,8431,8432,8443,8500,8501,8511,8512,8513,8521,8522,8523,8531,8532,8541,8542,8543,8551,8552,8553,8597,8599,8600,8601,8602,8604,8608,8610,8611,8612,8613,8618,8619,8620,8622,8627,8629,8630,8656,8680,8681,8685,8693,8700,8701,8702,8703,8704,8705,8706,8707,8708,8709,8710,8711,8712,8713,8714,8715,8716,8717,8718,8719,8720,8721,8722,8723,8724,8725,8726,8727,8728,8729,8730,8731,8732,8748,8749,8750,8751,8752,8753,8754,8755,8756,8757,8758,8759,8760,8761,8762,8763,8764,8765,8766,8767,8768,8769,8770,8771,8772,8773,8774,8775,8776,8777,8778,8779,8780,8781,8788,8794,8795,8796,8797,8798,8799,8800,8801,8802,8807,8815,8818,8829,8848,8868,8888,8889,8890,8892,8893,8898,8899,8906,8910,8928,8930,8932,8940,8999,9000,9001,9002,9003,9004,9005,9006,9007,9010,9011,9012,9043,9081,9090,9092,9093,9099,9100,9111,9112,9121,9130,9140,9200,9300,9443,9528,9543,9580,9778,9830,9857,9899,9902,9904,9907,9908,9909,9911,9913,9914,9915,9916,9918,9919,9920,9988,9991,9992,9993,9998,9999,10000,10001,10002,10003,10004,10021,10034,10035,10036,10037,10038,10042,10077,10078,10080,10081,10086,10095,10415,10443,10667,10909,11000,11001,11002,11003,11004,11005,11006,11007,11008,11009,11010,11011,11012,11013,11014,11015,11016,11019,11020,11211,11222,11443,11580,12000,12001,12002,12012,12443,13001,13002,13003,13004,13005,13006,13137,13306,13443,13553,13643,13797,13798,13900,13903,14002,14003,14006,14300,14301,14302,14400,14433,14551,14552,14553,14554,14555,14762,15000,15300,15301,15302,15548,15556,15557,15672,15903,15904,15905,15911,15912,15913,15914,15991,15992,15993,15994,15995,16000,16200,16300,16379,16500,16800,16888,17000,17300,17301,17302,17760,17761,17762,17763,17764,17765,17766,17767,17768,17769,17770,17771,17772,17773,17774,17775,17776,17777,17778,17779,17780,18006,18082,18085,18086,18088,18180,18580,18602,18627,18778,18779,19091,19101,19102,19103,19104,19840,19898,19899,19915,19925,19926,19927,19930,19997,19998,19999,20000,20001,20002,20003,20004,20005,20006,20007,20010,20011,20013,20014,20015,20018,20019,20020,20021,20022,20024,20025,20030,20031,20032,20033,20034,20035,20037,20039,20040,20041,20042,20044,20045,20046,20047,20048,20050,20061,20062,20064,20071,20073,20077,20080,20171,20880,20881,20882,21000,21021,21022,21062,21063,21245,21777,22000,22001,22099,22228,22805,22994,23000,23043,23056,23059,23065,23075,23092,23100,24000,24011,24012,24455,25000,25001,25016,25017,25018,25095,25096,25097,25099,27017,27778,27780,27790,27813,28010,28132,28140,28256,28778,28779,28911,28912,28913,29002,29003,29005,29006,29111,29112,29113,29114,29115,29116,29117,29946,29956,29998,29999,30001,30002,30055,30059,30066,30080,30081,30082,30083,30085,30086,30087,30100,30101,30103,30105,30201,30204,30205,30221,30701,30702,30772,30776,30864,30865,30892,30893,30894,30896,30897,30900,31245,31271,31782,31870,32000,32002,32003,32005,32007,32008,32009,32016,32017,32018,32019,32023,32118,32124,32125,32200,32201,32223,32451,32768,33022,33066,33067,34011,35155,35244,37776,37778,37780,37782,38098,38778,38779,39550,40061,40063,40064,40065,40066,40080,40087,40088,40101,40402,40404,40864,40865,42235,43210,44093,45168,47003,47004,47703,47704,48018,48778,48779,49152,49153,49154,49155,49157,50010,50022,51907,54321,55990,56000,56001,56002,56003,57778,57780,58000,58778,58779,59000,59001,59002,59003,59102,59200,59400,59401,60000,60102,61102,63500,63501,63502,63503,19077,17708,14897,7014,4567,3312,9119,7443"')

        print('  [WAIT] fs.exe 进程退出(超时30s)...')
        wait_exit('fs.exe', timeout=30)
        print('  [OK] fs.exe 已退出')

        time.sleep(2)  # 等写盘

        archive('01_fscan', [('ip.txt', ip_txt), ('result.txt', result_txt)])

        if os.path.exists(result_txt) and os.path.getsize(result_txt) > 10:
            urls = extract_urls(result_txt)
            all_urls.update(urls)
            print('  [EXTRACT] result.txt -> ' + str(len(urls)) + ' URLs')
            ue = os.path.join(BASE, '_fscan_urls.txt')
            with open(ue, 'w') as f:
                for u in sorted(urls): f.write(u + '\n')
            archive('01_fscan', [('_fscan_urls.txt', ue)])
        else:
            print('  [WARN] result.txt 无内容')

    # ── Stage 2: url.txt ─────────────────────────
    for u in input_urls:
        all_urls.add(u)
    if not all_urls:
        print('\n  [ERROR] 无 URL')
        return

    url_txt = os.path.join(BASE, 'url.txt')
    with open(url_txt, 'w') as f:
        for u in sorted(all_urls): f.write(u + '\n')
    print('\n>> [Stage 2/5] URL 共 ' + str(len(all_urls)) + ' 个 -> url.txt')
    for u in sorted(all_urls):
        print('    ' + u)
    archive('02_urls', [('url.txt', url_txt)])

    # ── Stage 3: SPRAY + EHole ────────────────────
    print('\n>> [Stage 3/5] SPRAY + EHole')
    # 字典选择: config.spray_dict (默认 dirv2.txt 全量Java组件; 第一轮温润用 route_lite.txt)
    # 缺失时回退 spray 内嵌默认字典 -D，避免 spray 无产出
    spray_dict = cfg.get("spray_dict", "dirv2.txt").strip() or "dirv2.txt"
    dict_arg = os.path.join(BASE, spray_dict)
    if os.path.exists(dict_arg):
        spray_cmd = f'-l url.txt -d {spray_dict} -f res.json '
        print(f'  [OK] 字典: {spray_dict}')
    else:
        print(f'  [WARN] {spray_dict} 缺失，回退 spray 内嵌默认字典 -D')
        spray_cmd = '-l url.txt -D --common --bak -f res.json '
    launch_async('A1-SPRAY', BASE, 'spray.exe',
                 spray_cmd + cfg.get("spray_extra_args", ""))
    print('  [OK] SPRAY 已启动')

    # ── Stage 4: 等 SPRAY 退出 → filter ──────────
    print('\n>> [Stage 4/5] 等 SPRAY 退出...')
    wait_exit('spray.exe')
    time.sleep(1)
    print('  [OK] SPRAY 已退出')

    f_py = os.path.join(BASE, 'filter_results.py')
    f_out = os.path.join(BASE, 'filtered_targets.txt')
    if os.path.exists(f_py):
        subprocess.run([sys.executable, f_py], cwd=BASE, capture_output=True, text=True)
    if os.path.exists(f_out) and os.path.getsize(f_out) > 0:
        print('  [OK] filtered_targets.txt (' + str(os.path.getsize(f_out)) + ' bytes)')
        with open(f_out, 'r', encoding='utf-8') as f:
            for line in f:
                ls = line.strip()
                if ls and ('http' in ls.lower() or ls.startswith('[')):
                    print('    ' + ls[:120])
    else:
        print('  [WARN] filter 无产出')

    # ── EHole 指纹识别（先过滤实际 HTTP 端口） ──
    http_urls = []
    try:
        r = subprocess.run([sys.executable, '_filter_http_urls.py', 'url.txt'],
                           capture_output=True, text=True, timeout=30, cwd=BASE)
        http_urls = [l.strip() for l in r.stdout.strip().split('\n') if l.strip()]
    except Exception as e:
        print(f'  [WARN] HTTP 过滤失败: {e}，直接喂全量')
        http_urls = list(all_urls)
    http_list = os.path.join(BASE, '_http_urls.txt')
    with open(http_list, 'w') as f:
        for u in http_urls:
            f.write(u + '\n')
    print(f'\n>> [EHole] 指纹识别... ({len(http_urls)} URLs)')
    launch_async('A1-EHole', BASE, 'ehole.exe',
                 f'finger -l _http_urls.txt -o ehole_result.json -t 10')
    print('  [WAIT] 等 EHole 退出(超时60s)...')
    wait_exit('ehole.exe', timeout=60)
    time.sleep(1)
    e_out = os.path.join(BASE, 'ehole_result.json')
    if os.path.exists(e_out) and os.path.getsize(e_out) > 100:
        print('  [OK] EHole (' + str(os.path.getsize(e_out)) + ' bytes, json)')
    else:
        print('  [WARN] EHole 无产出')

    # ── Stage 5: 归档 ────────────────────────────
    print('\n>> [Stage 5/5] 归档')
    archive('03_spray', [
        ('res.json', os.path.join(BASE, 'res.json')),
        ('filtered_targets.txt', f_out),
    ])
    archive('04_ehole', [('ehole_result.json', os.path.join(BASE, 'ehole_result.json'))])
    archive('05_final', [('url.txt', url_txt)])

    # 汇总
    s = os.path.join(STAGE_DIR, '_summary.txt')
    with open(s, 'w') as f:
        f.write('A线 v2.0  ' + datetime.now().strftime('%Y-%m-%d %H:%M:%S') + '\n')
        f.write('目标: ' + targets_str + '\n')
        f.write('URL 共 ' + str(len(all_urls)) + '\n')
        for u in sorted(all_urls): f.write('  ' + u + '\n')
        for root, dirs, files in os.walk(STAGE_DIR):
            for fn in files:
                fp = os.path.join(root, fn)
                f.write('  ' + os.path.relpath(fp, STAGE_DIR) + ' (' + str(os.path.getsize(fp)) + ' bytes)\n')

    print('\n' + '=' * 58)
    print('  [OK] A线 v2.0 完成')
    print('  存档: ' + STAGE_DIR)
    print('  url.txt -> spray 传参')
    print('=' * 58)

# ============================================================
# 状态 / 查看 / 收尾
# ============================================================

def check_status():
    print('=' * 40)
    print('  A线 v2.0 状态')
    print('=' * 40)
    for label, f in [
        ('result.txt', 'result.txt'),
        ('url.txt', 'url.txt'),
        ('res.json', 'res.json'),
        ('ehole_result.txt', 'ehole_result.txt'),
        ('filtered_targets.txt', 'filtered_targets.txt'),
    ]:
        p = os.path.join(BASE, f)
        ok = os.path.exists(p) and os.path.getsize(p) > 10
        sz = os.path.getsize(p) if os.path.exists(p) else 0
        print('  ' + ('[OK]' if ok else '[..]') + ' ' + label + ' (' + str(sz) + ' bytes)')
    print('=' * 40)

def show_outputs():
    for label, f in [
        ('url.txt (URL)', 'url.txt'),
        ('result.txt (fscan)', 'result.txt'),
        ('filtered_targets.txt (分级)', 'filtered_targets.txt'),
        ('ehole_result.txt (指纹)', 'ehole_result.txt'),
    ]:
        p = os.path.join(BASE, f)
        print('\n[' + label + ']')
        if not os.path.exists(p) or os.path.getsize(p) == 0:
            print('  (空)')
            continue
        with open(p, 'r', encoding='utf-8') as fh:
            lines = fh.read().strip().split('\n')
        if len(lines) > 100:
            print('  (共' + str(len(lines)) + '行，显示前100行)')
            lines = lines[:100]
        for line in lines:
            print('  ' + line)
        print('-' * 50)

def quick_process():
    print('>> [收尾] filter + 归档...')
    fp = os.path.join(BASE, 'filter_results.py')
    if os.path.exists(fp):
        subprocess.run([sys.executable, fp], cwd=BASE, capture_output=True, text=True)
        print('  [OK] filter 完成')
    print('  [OK] 收尾完成')

# ============================================================
# Entry
# ============================================================

if __name__ == '__main__':
    args = sys.argv[1:]
    if not args:
        ip_txt = os.path.join(BASE, 'ip.txt')
        if os.path.exists(ip_txt) and os.path.getsize(ip_txt) > 5:
            lines = [l.strip() for l in open(ip_txt, 'r') if l.strip() and not l.startswith('#')]
            if lines:
                print('[ip.txt] ' + str(len(lines)) + ' 个目标')
                launch_pipeline(' '.join(lines))
                sys.exit(0)
        print('用法:')
        print('  python _launcher.py "目标1 目标2..."    完整管道')
        print('  python _launcher.py --status            状态')
        print('  python _launcher.py --show              产出')
        print('  python _launcher.py --process           收尾')
        sys.exit(1)

    cmd = args[0]
    if cmd == '--status':
        check_status()
    elif cmd == '--show':
        show_outputs()
    elif cmd == '--process':
        quick_process()
    else:
        launch_pipeline(' '.join(args))
