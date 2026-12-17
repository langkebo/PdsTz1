#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
captcha_ocr.py — 通用验证码识别工具 v1.0
=====================================
供子 agent 爆破脚本 import 复用的纯识别模块。
只做"识别", 不含爆破主循环(爆破只能子线程跑, 20分钟硬超时)。

验证场景(2026-08-03 实战):
  - 8081 GVA: 3位数字, base64Captcha, ddddocr def+beta+灰度放大, 83.2%识别率
  - 财务站若依: 4位字母数字带干扰线, ddddocr ~37%识别率
  - 中台/健康 SIIMS: 算术验证码(6+4=?), 双模型+运算符候选

用法:
  python captcha_ocr.py <img文件或base64>          # 命令行单张识别
  或 import 后调用:
    from captcha_ocr import CaptchaOCR
    ocr = CaptchaOCR()
    ocr.recognize(img_bytes)          # -> 识别候选列表(已按置信度排序)
    ocr.recognize_digits(img_bytes)   # -> 数字候选列表(纯数字, 已去重)
    ocr.recognize_arithmetic(img_bytes) # -> 算术验证码候选(返回可能的表达式)
"""
import io
import re
import sys
import base64

try:
    from PIL import Image, ImageOps, ImageFilter
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

import ddddocr


class CaptchaOCR:
    """通用验证码识别器: 多模型 + 多预处理投票"""

    def __init__(self):
        self.ocr_def = ddddocr.DdddOcr(show_ad=False)
        self.ocr_beta = ddddocr.DdddOcr(show_ad=False, beta=True)

    def _to_image(self, data):
        """bytes 或 base64 str -> PIL Image"""
        if isinstance(data, str):
            if ',' in data[:30]:  # data:image/png;base64,...
                data = data.split(',', 1)[1]
            data = base64.b64decode(data)
        return Image.open(io.BytesIO(data)).convert('RGB')

    def _raw_candidates(self, img):
        """多模型 + 多预处理, 收集全部识别结果"""
        cands = []
        # 原图 + 双模型
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        raw = buf.getvalue()
        for ocr in (self.ocr_def, self.ocr_beta):
            try:
                cands.append(ocr.classification(raw))
            except Exception:
                pass
        if HAS_PIL:
            # 灰度
            g = ImageOps.grayscale(img)
            # 放大2x/3x
            for scale in (2, 3):
                e = g.resize((g.width * scale, g.height * scale), Image.LANCZOS)
                b = io.BytesIO()
                e.save(b, format='PNG')
                try:
                    cands.append(self.ocr_def.classification(b.getvalue()))
                except Exception:
                    pass
            # 二值化
            try:
                b = io.BytesIO()
                img.point(lambda x: 255 if x > 140 else 0).convert('L').save(b, format='PNG')
                cands.append(self.ocr_def.classification(b.getvalue()))
            except Exception:
                pass
        return [c for c in cands if c]

    def recognize(self, data):
        """通用识别: 返回候选列表(投票去重)"""
        img = self._to_image(data)
        cands = self._raw_candidates(img)
        # 投票: 出现次数多的优先, 同票按长度优先
        from collections import Counter
        cnt = Counter(cands)
        return [c for c, _ in cnt.most_common()]

    def recognize_digits(self, data):
        """数字验证码: 只留纯数字, 按长度3/4优先"""
        cands = self.recognize(data)
        digits = []
        seen = set()
        for c in cands:
            d = re.sub(r'\D', '', c)
            if d and d not in seen:
                seen.add(d)
                digits.append(d)
        # 优先3位/4位(最常见的验证码长度)
        digits.sort(key=lambda x: (0 if len(x) in (3, 4) else 1, -len(x)))
        return digits

    def recognize_arithmetic(self, data):
        """算术验证码: 返回可能的表达式候选(如 6+4, 8*4)"""
        cands = self.recognize(data)
        results = []
        seen = set()
        for c in cands:
            # 提取 数字 运算符 数字
            m = re.search(r'(\d+)\s*([+\-x×*/])\s*(\d+)', c)
            if m:
                exp = f'{m.group(1)}{m.group(2)}{m.group(3)}'
                if exp not in seen:
                    seen.add(exp)
                    results.append(exp)
        return results

    @staticmethod
    def solve_arithmetic(exp):
        """解算术表达式, 返回答案(支持 + - x × * /)"""
        try:
            if 'x' in exp or '×' in exp:
                exp = exp.replace('x', '*').replace('×', '*')
            return str(int(eval(exp)))
        except Exception:
            return None


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    arg = sys.argv[1]
    if arg.startswith('data:') or arg.endswith(('.png', '.jpg', '.jpeg', '.gif', '.bmp')):
        if arg.startswith('data:'):
            data = arg
        else:
            data = open(arg, 'rb').read()
    else:
        data = arg  # 可能是 base64

    ocr = CaptchaOCR()
    print('=== 通用识别候选 ===')
    for c in ocr.recognize(data):
        print(f'  {c}')
    print('=== 数字候选 ===')
    for c in ocr.recognize_digits(data):
        print(f'  {c}')
    print('=== 算术候选 ===')
    for c in ocr.recognize_arithmetic(data):
        print(f'  {c} = {ocr.solve_arithmetic(c)}')


if __name__ == '__main__':
    main()
