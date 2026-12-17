"""
_filter_http_urls.py — 从 URL 列表中检出真正响应 HTTP 的端口
用法: python _filter_http_urls.py url.txt > _http_urls.txt

对每个 URL 发一次 GET 请求（超时 3s），能收到响应头就算 HTTP 服务。
不猜端口号，不写死列表。
"""
import sys, socket, time
from urllib.parse import urlparse

TIMEOUT = 1

def is_http_alive(url):
    try:
        u = urlparse(url)
        host = u.hostname
        port = u.port or (443 if u.scheme == 'https' else 80)
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(TIMEOUT)
        if s.connect_ex((host, port)) != 0:
            s.close()
            return False
        # TCP 通了，发个简单的 HTTP GET 看响应
        s.sendall(f'GET / HTTP/1.0\r\nHost: {host}\r\n\r\n'.encode())
        resp = s.recv(256, socket.MSG_PEEK)
        s.close()
        # 有响应且以 HTTP/ 开头就算
        return resp.startswith(b'HTTP/')
    except:
        return False

def main():
    input_file = sys.argv[1] if len(sys.argv) > 1 else 'url.txt'
    with open(input_file, 'r') as f:
        urls = [l.strip() for l in f if l.strip()]

    for url in urls:
        alive = is_http_alive(url)
        if alive:
            print(url)
            print(f'  [HTTP] {url}', file=sys.stderr)

if __name__ == '__main__':
    main()
