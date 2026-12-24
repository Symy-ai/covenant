#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A-5 图件：手写 SVG（本机无 matplotlib）。只读 results.csv，产出 fig_basin_scans.svg 与 fig_heatmap_p_delta.svg。"""
import csv, os, math
HERE = os.path.dirname(os.path.abspath(__file__))

def load():
    with open(os.path.join(HERE, 'results.csv')) as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in list(r):
            if k not in ('tag', 'rule', 'scan'):
                r[k] = {'True': 1.0, 'False': 0.0}.get(r[k], r[k])
                r[k] = float(r[k])
        r['in_region'] = r['in_region'] == 1.0
    return rows

W, H = 1600, 900
def svg_doc(body, h=None):
    h = H if h is None else h
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
            f'font-family="Noto Sans CJK SC, Noto Sans SC, WenQuanYi Micro Hei, sans-serif" font-size="13">'
            f'<rect width="{W}" height="{H}" fill="#0e1117"/>{body}</svg>')

def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

class Panel:
    def __init__(self, x, y, w, h, xr, yr, xlabel, ylabel, title):
        self.x, self.y, self.w, self.h = x, y, w, h; self.xr, self.yr = xr, yr
        self.xlabel, self.ylabel, self.title = xlabel, ylabel, title; self.parts = []
    def px(self, v): return self.x + (v - self.xr[0]) / (self.xr[1] - self.xr[0]) * self.w
    def py(self, v): return self.y + self.h - (v - self.yr[0]) / (self.yr[1] - self.yr[0]) * self.h
    def axes(self, xt, yt):
        s = [f'<rect x="{self.x}" y="{self.y}" width="{self.w}" height="{self.h}" fill="none" stroke="#8899a6"/>']
        for v in xt:
            X = self.px(v); s.append(f'<line x1="{X:.1f}" y1="{self.y}" x2="{X:.1f}" y2="{self.y+self.h}" stroke="#2a3140"/>')
            s.append(f'<text x="{X:.1f}" y="{self.y+self.h+18}" fill="#c9d1d9" text-anchor="middle">{v:g}</text>')
        for v in yt:
            Y = self.py(v); s.append(f'<line x1="{self.x}" y1="{Y:.1f}" x2="{self.x+self.w}" y2="{Y:.1f}" stroke="#2a3140"/>')
            s.append(f'<text x="{self.x-8}" y="{Y+4:.1f}" fill="#c9d1d9" text-anchor="end">{v:g}</text>')
        s.append(f'<text x="{self.x+self.w/2}" y="{self.y+self.h+40}" fill="#c9d1d9" text-anchor="middle">{esc(self.xlabel)}</text>')
        s.append(f'<text transform="translate({self.x-48},{self.y+self.h/2}) rotate(-90)" fill="#c9d1d9" text-anchor="middle">{esc(self.ylabel)}</text>')
        s.append(f'<text x="{self.x}" y="{self.y-10}" fill="#e6edf3" font-weight="bold">{esc(self.title)}</text>')
        self.parts += s
    def vline(self, v, color, label, dash='6,4'):
        X = self.px(v)
        self.parts.append(f'<line x1="{X:.1f}" y1="{self.y}" x2="{X:.1f}" y2="{self.y+self.h}" stroke="{color}" stroke-dasharray="{dash}" stroke-width="1.5"/>')
        anchor = 'start' if X < self.x + self.w - 110 else 'end'
        self.parts.append(f'<text x="{X+4 if anchor=="start" else X-4:.1f}" y="{self.y+14}" fill="{color}" font-size="11" text-anchor="{anchor}">{esc(label)}</text>')
    def hline(self, v, color, label, dash='3,3'):
        Y = self.py(v)
        self.parts.append(f'<line x1="{self.x}" y1="{Y:.1f}" x2="{self.x+self.w}" y2="{Y:.1f}" stroke="{color}" stroke-dasharray="{dash}"/>')
        self.parts.append(f'<text x="{self.x+self.w-4}" y="{Y-3:.1f}" fill="{color}" text-anchor="end" font-size="11">{esc(label)}</text>')
    def line(self, xs, ys, color, dash='', width=2.0, markers=True):
        if not xs: return
        pts = ' '.join(f'{self.px(a):.1f},{self.py(b):.1f}' for a, b in zip(xs, ys))
        self.parts.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="{width}" {("stroke-dasharray=" + chr(34) + dash + chr(34)) if dash else ""}/>')
        if markers:
            for a, b in zip(xs, ys):
                self.parts.append(f'<circle cx="{self.px(a):.1f}" cy="{self.py(b):.1f}" r="3.2" fill="{color}"/>')
    def svg(self): return ''.join(self.parts)

def sel(rows, rule, scan):
    return sorted([r for r in rows if r['rule'] == rule and r['scan'] == scan], key=lambda r: r['value'])

def fig_scans(rows, thr):
    cols = {'p': '#58a6ff', 'delta': '#58a6ff', 'muG': '#58a6ff', 'bphi': '#58a6ff', 'kappa': '#58a6ff'}
    labels = {'p': '审计公开概率 p', 'delta': '贴现因子 δ', 'muG': '市场选择强度×生态规模 μG', 'bphi': '生态信道×塑形弹性 βφ', 'kappa': '策展成本 κ'}
    body = [f'<text x="20" y="28" fill="#e6edf3" font-size="18" font-weight="bold">图 A-5-1 正策展合作均衡的吸引域宽度随参数变化（收敛到合作的初值比例）</text>',
            f'<text x="20" y="50" fill="#9da7b3" font-size="12">N=8, α=0，其余参数固定于基线 p=1, δ=0.7, μG=1, βφ=0.5, κ=0.3；每点 128 对称初值 + 128 随机初值 × 3 种子。</text>',
            f'<text x="20" y="68" fill="#9da7b3" font-size="12">实线圆点：R1 对称初值；虚线：R1 随机初值；点线方块：R2 对称初值。竖虚线：论文均衡存在区的解析边界（卷四 E2 的 p 弱化版 δ≥δ_p*）。</text>']
    pw, ph, gap = 450, 250, 40
    for i, name in enumerate(['p', 'delta', 'muG', 'bphi', 'kappa']):
        cx, cy = 70 + (i % 3) * (pw + gap), 110 + (i // 3) * (ph + 110)
        rs = sel(rows, 'R1', name); r2 = sel(rows, 'R2', name)
        xs = [r['value'] for r in rs]
        xr = (min(xs) - 0.03 * (max(xs) - min(xs)), max(xs) + 0.03 * (max(xs) - min(xs)))
        P = Panel(cx, cy, pw, ph, xr, (-0.03, 1.03), labels[name], '收敛到合作的比例', f'({chr(97 + i)}) 扫描 {labels[name]}')
        # 自适应刻度：相邻标签至少隔 48px（约 6 字符）
        xt = []; last = None
        for v in xs:
            if last is None or P.px(v) - P.px(last) >= 48: xt.append(v); last = v
        P.axes(xt, [0, 0.25, 0.5, 0.75, 1.0])
        P.hline(0.5, '#6e7681', '')
        t = thr.get(name)
        if t is not None and not math.isnan(t):
            P.vline(t, '#f0883e', f'解析边界 {t:.3f}')
        P.line(xs, [r['frac_sym'] for r in rs], '#58a6ff', '', 2.2)
        P.line(xs, [r['frac_rnd'] for r in rs], '#58a6ff', '5,4', 1.6, False)
        P.line([r['value'] for r in r2], [r['frac_sym'] for r in r2], '#3fb950', '2,3', 1.8, False)
        for r in r2:
            P.parts.append(f'<rect x="{P.px(r["value"])-3:.1f}" y="{P.py(r["frac_sym"])-3:.1f}" width="6" height="6" fill="#3fb950"/>')
        body.append(P.svg())
    # 图例 + 边界数值
    lx, ly = 70 + 2 * (pw + gap), 110 + (ph + 110) + 20
    body.append(f'<text x="{lx}" y="{ly}" fill="#e6edf3" font-weight="bold">读数（R1 对称初值：实测合作盆边界 x̃ / 解析均值场边界）</text>')
    body.append(f'<text x="{lx}" y="{ly+22}" fill="#58a6ff">━━● R1 对称初值</text><text x="{lx+170}" y="{ly+22}" fill="#58a6ff">╌╌ R1 随机初值 [0,1]^8</text><text x="{lx+400}" y="{ly+22}" fill="#3fb950">▪ R2 对称初值</text>')
    body.append(f'<text x="{lx}" y="{ly+44+len(["p","delta","muG","bphi","kappa"])*20+10}" fill="#9da7b3" font-size="12">x̃ = 对称初值的合作盆边界（左滑向全违约，右滑向合作）；</text>')
    body.append(f'<text x="{lx}" y="{ly+64+len(["p","delta","muG","bphi","kappa"])*20+10}" fill="#9da7b3" font-size="12">区内随机初值收敛比例≈0 ⇒ 合作盆在 [0,1]^8 中体积近零。</text>')
    for i, name in enumerate(['p', 'delta', 'muG', 'bphi', 'kappa']):
        rs = sel(rows, 'R1', name)
        inside = [r for r in rs if r['in_region']]
        bb = [r["boundary"] for r in rs if abs(r["value"] - {"p":1.0,"delta":0.7,"muG":1.0,"bphi":0.5,"kappa":0.3}[name]) < 1e-9][0]
        txt = f'{name}: 区内 {len(inside)}/{len(rs)} 格点；区内随机初值最大 {max((r["frac_rnd"] for r in inside), default=float("nan")):.3f}；基线 x̃={bb:.3f}'
        body.append(f'<text x="{lx}" y="{ly+44+i*20}" fill="#9da7b3" font-size="12">{esc(txt)}</text>')
    with open(os.path.join(HERE, 'fig_basin_scans.svg'), 'w') as f:
        f.write(svg_doc(''.join(body)))

def fig_heat(rows, r_ratio=0.2375 / 0.2):
    body = [f'<text x="20" y="28" fill="#e6edf3" font-size="18" font-weight="bold">图 A-5-2 p×δ 切片：对称初值收敛到合作的比例（10×10 格，每格 128 对称初值×3 种子；R1 10×10，R2 6×6）</text>',
            f'<text x="20" y="50" fill="#9da7b3" font-size="12">橙线：解析存在边界 δ=δ_p*=r/(p+r)，r=d/u_C=1.1875（基线 μG=1, βφ=0.5, κ=0.3, N=8, α=0）。色标：0（暗）→1（亮）。</text>']
    cw, ch = 26, 26
    for k, rule in enumerate(['R1', 'R2']):
        ps = sorted({r['p'] for r in rows if r['scan'] == '2d' and r['rule'] == rule}); ds = sorted({r['delta'] for r in rows if r['scan'] == '2d' and r['rule'] == rule})
        x0, y0 = 120 + k * 700, 110
        body.append(f'<text x="{x0}" y="{y0-10}" fill="#e6edf3" font-weight="bold">{rule}：{"价值复制动态" if rule=="R1" else "实现回报强化"}（行 δ，列 p）</text>')
        for j, dv in enumerate(ds):
            for i, pv in enumerate(ps):
                m = [r for r in rows if r['rule'] == rule and r['scan'] == '2d' and abs(r['p'] - pv) < 1e-9 and abs(r['delta'] - dv) < 1e-9]
                if not m: continue
                v = m[0]['frac_sym']
                col = f'hsl({v*60:.0f},85%,{15 + 55*v:.0f}%)'
                X, Y = x0 + i * cw, y0 + (len(ds) - 1 - j) * ch
                body.append(f'<rect x="{X}" y="{Y}" width="{cw-1}" height="{ch-1}" fill="{col}"/>')
                body.append(f'<text x="{X+cw/2}" y="{Y+ch/2+4}" fill="{"#0e1117" if v>0.55 else "#c9d1d9"}" text-anchor="middle" font-size="10">{v:.2f}</text>')
        for i, pv in enumerate(ps):
            body.append(f'<text x="{x0+i*cw+cw/2}" y="{y0+len(ds)*ch+18}" fill="#c9d1d9" text-anchor="middle" font-size="11">{pv:g}</text>')
        for j, dv in enumerate(ds):
            Y = y0 + (len(ds) - 1 - j) * ch + ch/2 + 4
            body.append(f'<text x="{x0-6}" y="{Y}" fill="#c9d1d9" text-anchor="end" font-size="11">{dv:g}</text>')
        body.append(f'<text x="{x0+len(ps)*cw/2}" y="{y0+len(ds)*ch+40}" fill="#c9d1d9" text-anchor="middle">审计公开概率 p</text>')
        body.append(f'<text transform="translate({x0-50},{y0+len(ds)*ch/2}) rotate(-90)" fill="#c9d1d9" text-anchor="middle">贴现因子 δ</text>')
        # 解析曲线 δ=r/(p+r)：把 p 映射到格心、δ 连续映射
        pts = []
        for k2 in range(101):
            pv = ps[0] + (ps[-1] - ps[0]) * k2 / 100
            dv = r_ratio / (pv + r_ratio)
            X = x0 + (k2 / 100) * (len(ps) - 1) * cw + cw / 2
            Y = y0 + (len(ds) - 1 - (dv - ds[0]) / (ds[-1] - ds[0]) * (len(ds) - 1)) * ch + ch / 2
            if y0 <= Y <= y0 + len(ds) * ch: pts.append(f'{X:.1f},{Y:.1f}')
        body.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="#f0883e" stroke-width="2.5"/>')
        body.append(f'<text x="{x0+len(ps)*cw+12}" y="{y0+14}" fill="#f0883e" font-size="12">橙线 δ=δ_p*：</text>')
        body.append(f'<text x="{x0+len(ps)*cw+12}" y="{y0+30}" fill="#f0883e" font-size="12">线上方 = 均衡存在区</text>')
        body.append(f'<text x="{x0+len(ps)*cw+12}" y="{y0+56}" fill="#9da7b3" font-size="12">色标 0(暗)→1(亮)，格内数字=收敛比例</text>')
        body.append(f'<text x="{x0+len(ps)*cw+12}" y="{y0+82}" fill="#9da7b3" font-size="12">R1：线下方全为 0.00（区外无合作吸引子）</text>' if rule=="R1" else f'<text x="{x0+len(ps)*cw+12}" y="{y0+82}" fill="#9da7b3" font-size="12">R2：线下方仍有 0.15–0.19（吸引子存在与 δ_p* 脱钩）</text>')
    with open(os.path.join(HERE, 'fig_heatmap_p_delta.svg'), 'w') as f:
        f.write(svg_doc(''.join(body), h=110 + 10 * ch + 70))

if __name__ == '__main__':
    rows = load()
    import json
    meta = json.load(open(os.path.join(HERE, 'params.json')))
    fig_scans(rows, meta['thresholds'])
    fig_heat(rows)
    print('ok', len(rows), 'rows')
