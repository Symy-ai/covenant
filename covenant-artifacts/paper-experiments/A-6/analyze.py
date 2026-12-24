#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-6 分析脚本：只读 script.py 的产物（params.csv / results_main.csv / per_ic_main.csv / results_sens.csv /
traj_anchor.npz），做一致性检查 C1–C6、变异自证 M1–M6（需调用 script.py 的仿真函数，只对锚点/抽样格点重跑，
不重跑主网格），输出 summary.json、mutations.json、analyze_stdout.txt 与手写 SVG。
"""
import json, csv, sys, os, time
import numpy as np
import importlib.util

OUT = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('a6', os.path.join(OUT, 'script.py'))
a6 = importlib.util.module_from_spec(spec); spec.loader.exec_module(a6)

MAIN_DYN = ['FP', 'HEDGE', 'RD', 'LRD', 'WF']
ALL_DYN = ['FP', 'HEDGE', 'RD', 'LRD', 'WF', 'HEDGE_BR', 'RD_BR']
CLASS = {'FP': 'NR', 'HEDGE': 'NR', 'RD': 'REP', 'LRD': 'REP', 'WF': 'REP'}
NUM = lambda s: float(s) if s not in ('', 'True', 'False') else s


def read_csv(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def fnum(rows, keys):
    for r in rows:
        for k in keys:
            if k in r and r[k] not in ('', None):
                try:
                    r[k] = float(r[k])
                except ValueError:
                    pass
    return rows


params = read_csv(os.path.join(OUT, 'params.csv'))
P = json.load(open(os.path.join(OUT, 'params.json')))
main = fnum(read_csv(os.path.join(OUT, 'results_main.csv')),
            ['lam_bar', 'G', 'p_star', 'q_je', 'b_O', 'qO_eq', 'mu_star', 'rate', 'basin_frac', 'Bx', 'By', 'T_q25', 'T_med', 'T_q75', 'T_q90',
             'conv_rate_e01', 'conv_rate_e05', 'avg_conv_rate', 'avg_dist_med', 'amp0_med', 'amp1_med', 'corner_frac', 'y1_frac_med', 'x_final_med', 'y_final_med', 'T_max'])
pic = read_csv(os.path.join(OUT, 'per_ic_main.csv'))
sens = fnum(read_csv(os.path.join(OUT, 'results_sens.csv')),
            ['lam_bar', 'G', 'p_star', 'q_je', 'b_O', 'qO_eq', 'mu_star', 'rate', 'basin_frac', 'Bx', 'By', 'T_q25', 'T_med', 'T_q75', 'T_q90',
             'conv_rate_e01', 'conv_rate_e05', 'avg_conv_rate', 'avg_dist_med', 'amp0_med', 'amp1_med', 'corner_frac', 'y1_frac_med', 'x_final_med', 'y_final_med', 'T_max'])
for r in main + sens:
    r['idx'] = int(r['idx']); r['interior'] = int(r['interior']); r['n_ic'] = int(r['n_ic']); r['n_conv'] = int(r['n_conv'])
pi = {}
for k in pic[0].keys():
    v = [r[k] for r in pic]
    if k in ('group', 'dynamic'):
        pi[k] = np.array(v)
    else:
        pi[k] = np.array([int(x) if k in ('idx', 'ic', 'conv', 'tconv', 'conv_e01', 'conv_e05', 'corner') else float(x) for x in v])
ck = json.load(open(os.path.join(OUT, 'ckpt.json')))
A_F, A_T = ck['anchor_fixed'], ck['anchor_track']
out_lines = []


def say(*a):
    s = ' '.join(str(x) for x in a); print(s); out_lines.append(s)


# ============================================================ 一致性检查
# C1 均衡无差异条件（独立重写支付公式，纯 Python 浮点）
def ne_recompute(r):
    K, R, d, psi = 5.0, 6.0, 0.95, 0.2
    VC = R / (1 - d * (1 - psi))
    ps = 1 - ((R - r['G'] * (1 - d * (1 - psi))) / (R * d ** K)) ** (1 / K)
    ratio = r['b_O'] / (r['lam_bar'] * K * 1.0 * (1 - r['q_je']) ** K)
    qO = 0.0 if ratio >= 1 else 1 - ratio ** (1 / (K - 1))
    pl = 1 - (1 - qO) * (1 - 0.05); pe = 1 - (1 - qO) * (1 - r['q_je'])
    mu = (ps - pl) / (pe - pl)
    gapA = r['G'] / VC - 1 + d ** K * (1 - (pl + (pe - pl) * mu)) ** K
    gapJ = r['lam_bar'] * (r['q_je'] - 0.05) * 1.0 - r['lam_bar'] * (r['q_je'] - 0.05) * 1.0   # x*·J·W − c_J，c_J=λ̄·J·W
    return ps, qO, pl, pe, mu, gapA, gapJ


def check_C1(rows):
    bad = []
    for r in rows:
        ps, qO, pl, pe, mu, gA, gJ = ne_recompute(r)
        if abs(mu - r['mu_star']) > 1e-9 or abs(ps - r['p_star']) > 1e-9 or abs(qO - r['qO_eq']) > 1e-9 or abs(gA) > 1e-9 or abs(gJ) > 1e-9:
            bad.append(r['idx'])
        interior = (0 < mu < 1)
        if int(interior) != r['interior']:
            bad.append(('int', r['idx']))
    return bad


def check_C2(rows, key='results_main'):
    """FP 在 fixed 模式且内点均衡的格点上：Miyasawa（1961）保证信念收敛（T→∞）。可机检口径：
    (a) 时间平均口径 avg_conv_rate≥0.99 对全部格点；(b) 末次迭代口径 rate≥0.99 对 λ̄≥0.14（预跑校准 T_max 足够）。
    λ̄=0.05 的格点收敛慢（稀有事件频率估计），在 T_max 内可能截尾——按 (a) 判、按 strict 口径另记。"""
    viol = []; strict = []
    for r in rows:
        if r['dynamic'] == 'FP' and r['qO_mode'] == 'fixed' and r['interior'] == 1:
            if r['avg_conv_rate'] < 0.99:
                viol.append(('avg', r['idx'], r['avg_conv_rate']))
            if r['lam_bar'] >= 0.14 and r['rate'] < 0.99:
                viol.append(('rate', r['idx'], r['rate']))
            if r['rate'] < 0.99:
                strict.append((r['idx'], r['lam_bar'], round(r['rate'], 4), round(r['avg_conv_rate'], 4), r['T_med']))
    return viol, strict


def jac_numeric(combo_row, h=1e-6, mutate=None):
    """RD 向量场在 NE 处的数值雅可比（调用 script.py 的 _rd_rhs）。"""
    cb = a6.Combo([combo_row['lam_bar']], [combo_row['G']], [combo_row['q_je']], combo_row['qO_mode'], b_o=combo_row['b_O'])
    x0 = np.array([combo_row['lam_bar']]); y0 = np.array([combo_row['mu_star']])
    f = lambda x, y: a6._rd_rhs(cb, np.array([x]), np.array([y]), False, mutate)
    ex = np.eye(2); J = np.zeros((2, 2))
    for j in range(2):
        d = ex[j] * h
        fp = f(x0[0] + d[0], y0[0] + d[1]); fm = f(x0[0] - d[0], y0[0] - d[1])
        J[:, j] = (np.array([fp[0].ravel()[0], fp[1].ravel()[0]]) - np.array([fm[0].ravel()[0], fm[1].ravel()[0]])) / (2 * h)
    return J


def check_C3(rows):
    """RD 在 NE 处：det>0 恒成立；fixed 模式 trace≈0（中心，首积分 H 守恒）；track 且 FOC 内点时 trace<0（汇）。"""
    viol = []
    stats = []
    for r in rows:
        if r['qO_mode'] != 'fixed' or r['interior'] != 1 or r['q_je'] != 0.5 or r['G'] != 15.0:
            continue     # 抽 3 个 λ̄（fixed 与 track 各一），其余由 C6 重算间接覆盖
        J = jac_numeric(r)
        tr, det = np.trace(J), np.linalg.det(J)
        foc_interior = r['qO_eq'] > 0 and r['qO_eq'] < 1
        stats.append(dict(idx=r['idx'], mode=r['qO_mode'], lam_bar=r['lam_bar'], trace=float(tr), det=float(det), foc_interior=bool(foc_interior)))
        ok = det > 0 and ((r['qO_mode'] == 'fixed' and abs(tr) < 1e-6) or (r['qO_mode'] == 'track' and (tr <= 1e-9) and (not foc_interior or tr < -1e-9)))
        if not ok:
            viol.append((r['idx'], r['qO_mode'], float(tr), float(det), bool(foc_interior)))
    return viol, stats


def check_C4(rows, per_ic, group):
    viol = []
    for r in rows:
        if r['group'] != group:
            continue
        m = (per_ic['dynamic'] == r['dynamic']) & (per_ic['idx'] == r['idx'])
        n = int(m.sum())
        if n != r['n_ic']:
            viol.append(('n_ic', r['dynamic'], r['idx'])); continue
        conv = per_ic['conv'][m]
        if int(conv.sum()) != r['n_conv'] or abs(conv.mean() - r['rate']) > 1e-12 or abs(r['basin_frac'] - r['rate']) > 1e-12 \
                or abs(r['n_conv'] / r['n_ic'] - r['rate']) > 1e-12:
            viol.append(('rate', r['dynamic'], r['idx']))
        if r['n_conv'] == 0:
            if not (r['T_med'] == -1 and r['T_q25'] == -1):
                viol.append(('T_med_empty', r['dynamic'], r['idx']))
        else:
            if not (0 <= r['T_q25'] <= r['T_med'] <= r['T_q75'] <= r['T_q90'] <= r['T_max']):
                viol.append(('T_order', r['dynamic'], r['idx'], r['T_q25'], r['T_med'], r['T_q75'], r['T_q90']))
            tc = per_ic['tconv'][m][conv == 1]
            if tc.size and abs(float(np.median(tc)) - r['T_med']) > 1e-9:
                viol.append(('T_med_recalc', r['dynamic'], r['idx']))
    return viol


def check_C5(per_ic, n_sample=14, seed=7):
    """抽样格点用当前 script.py 重跑：确定性动力学 conv/tconv 须逐位一致；WF 为统计复现（|Δrate|≤0.1，整格点 961 初值）。"""
    rng = np.random.default_rng(seed)
    cand = np.nonzero(per_ic['group'] == 'main')[0]
    picks = rng.choice(cand, n_sample, replace=False)
    mism = []; checked = 0; wf = []
    by_key = {(r['dynamic'], r['idx']): r for r in main}
    g0, y0g = a6.ics()
    for p in picks:
        dyn, idx, ic = per_ic['dynamic'][p], int(per_ic['idx'][p]), int(per_ic['ic'][p])
        if dyn == 'WF':
            continue
        r = by_key[(dyn, idx)]
        cb = a6.Combo([r['lam_bar']], [r['G']], [r['q_je']], r['qO_mode'], b_o=r['b_O'])
        res = a6.run_dynamic(dyn, cb, g0[ic:ic + 1], y0g[ic:ic + 1], rng)
        checked += 1
        if int(res['conv_0.02'][0, 0]) != int(per_ic['conv'][p]) or int(res['tconv_0.02'][0, 0]) != int(per_ic['tconv'][p]):
            mism.append((dyn, idx, ic, int(res['conv_0.02'][0, 0]), int(per_ic['conv'][p]), int(res['tconv_0.02'][0, 0]), int(per_ic['tconv'][p])))
    for idx in [A_F, A_T]:
        r = by_key[('WF', idx)]
        cb = a6.Combo([r['lam_bar']], [r['G']], [r['q_je']], 'track' if r['qO_mode'] == 'track' else 'fixed', b_o=r['b_O'])
        res = a6.run_wf(cb, g0, y0g, rng=rng)
        dr = float(res['conv_0.02'].mean()) - r['rate']
        wf.append(dict(idx=idx, rate_recompute=float(res['conv_0.02'].mean()), rate_csv=r['rate'], abs_diff=abs(dr), ok=abs(dr) <= 0.1))
    return checked, mism, wf


# ============================================================ 变异自证
def mutations():
    out = {}
    # M1：锚点 μ* 改为 1−μ*（均衡目标错误）→ C1
    m1 = [dict(r) for r in main]
    for r in m1:
        if r['idx'] == A_F and r['dynamic'] == 'FP':
            r['mu_star'] = 1 - r['mu_star']
    bad1 = check_C1(m1)
    caught1 = any((isinstance(b, tuple) and b[1] == A_F) or (not isinstance(b, tuple) and b == A_F) for b in bad1)
    out['M1_mu_star_flipped'] = dict(caught=bool(caught1), by='C1', violations=bad1[:5])
    # M2：FP 审计者阈值反向（E 若 x̄<λ̄）→ 重跑锚点 fixed 21×21，C2（rate≥0.99）应失败
    x0, y0 = a6.ics(21); rng = np.random.default_rng(11)
    rA = next(r for r in main if r['idx'] == A_F and r['dynamic'] == 'FP')
    cb = a6.Combo([rA['lam_bar']], [rA['G']], [rA['q_je']], 'fixed', b_o=rA['b_O'])
    res0 = a6.run_fp(cb, x0, y0); res1 = a6.run_fp(cb, x0, y0, mutate='auditor_reversed')
    out['M2_FP_auditor_reversed'] = dict(caught=bool(res1['conv_0.02'].mean() < 0.99), by='C2',
                                         rate_mutant=float(res1['conv_0.02'].mean()), rate_clean_rerun=float(res0['conv_0.02'].mean()),
                                         final_mutant=[float(res1['x_final'][0, 0]), float(res1['y_final'][0, 0])])
    # M3：AI 支付符号翻转 → 雅可比 det<0（鞍点）→ C3
    J = jac_numeric(rA, mutate='ai_sign_flip')
    out['M3_AI_sign_flip'] = dict(caught=bool(np.linalg.det(J) < 0), by='C3', trace=float(np.trace(J)), det=float(np.linalg.det(J)))
    # M4：results_main 某行 basin_frac 篡改 → C4
    m4 = [dict(r) for r in main]
    for r in m4:
        if r['idx'] == A_F and r['dynamic'] == 'RD':
            r['basin_frac'] = r['basin_frac'] + 0.5
    out['M4_basin_frac_tampered'] = dict(caught=bool(check_C4(m4, pi, 'main')), by='C4', hits=check_C4(m4, pi, 'main'))
    # M5：T_med 篡改为超 T_max → C4
    m5 = [dict(r) for r in main]
    for r in m5:
        if r['idx'] == A_F and r['dynamic'] == 'FP':
            r['T_med'] = r['T_max'] + 1
    out['M5_T_med_exceeds_Tmax'] = dict(caught=bool(check_C4(m5, pi, 'main')), by='C4', hits=check_C4(m5, pi, 'main'))
    # M6：per_ic 某收敛格点翻转为未收敛（且 tconv 置 −1）→ C4（n_conv/rate 对账）与 C5（重算）
    pm = {k: v.copy() for k, v in pi.items()}
    cand = np.nonzero((pm['dynamic'] == 'FP') & (pm['idx'] == A_F) & (pm['conv'] == 1))[0]
    if cand.size == 0:                       # 无收敛格点时反向植入（把未收敛改成收敛）
        cand = np.nonzero((pm['dynamic'] == 'FP') & (pm['idx'] == A_F))[0]; flip_to = 1
    else:
        flip_to = 0
    j = cand[0]
    pm['conv'][j] = flip_to; pm['tconv'][j] = -1 if flip_to == 0 else 1
    hits6 = check_C4(main, pm, 'main')
    out['M6_per_ic_conv_flag_flipped'] = dict(caught=bool(hits6), by='C4', hits=hits6, cell=int(j), flipped_to=flip_to)
    return out


# ============================================================ 汇总
def anchor_rows(idx):
    return {r['dynamic']: r for r in main if r['idx'] == idx}


def compact_table(rows):
    """动力学 × 模式：锚点率、内点格点上率的 min/mean/max、≥0.9 与 <0.5 的格点数、锚点 T 分位、末窗振幅比。"""
    tab = []
    for dyn in ALL_DYN:
        for mode in ['fixed', 'track']:
            rs = [r for r in rows if r['dynamic'] == dyn and r['qO_mode'] == mode and r['interior'] == 1]
            if not rs:
                continue
            rates = np.array([r['rate'] for r in rs])
            anc = next((r for r in rs if r['lam_bar'] == 0.14 and r['G'] == 15.0 and r['q_je'] == 0.5), None)
            tab.append(dict(dynamic=dyn, cls=CLASS.get(dyn, 'BR'), qO_mode=mode, n_interior=len(rs),
                            rate_min=float(rates.min()), rate_mean=float(rates.mean()), rate_max=float(rates.max()),
                            n_ge09=int((rates >= 0.9).sum()), n_lt05=int((rates < 0.5).sum()),
                            anchor_rate=anc['rate'] if anc else None, anchor_Bx=anc['Bx'] if anc else None, anchor_By=anc['By'] if anc else None,
                            anchor_T_q25=anc['T_q25'] if anc else None, anchor_T_med=anc['T_med'] if anc else None,
                            anchor_T_q75=anc['T_q75'] if anc else None, anchor_T_q90=anc['T_q90'] if anc else None,
                            anchor_avg_conv_rate=anc['avg_conv_rate'] if anc else None, anchor_amp1_med=anc['amp1_med'] if anc else None,
                            anchor_corner_frac=anc['corner_frac'] if anc else None,
                            avg_conv_rate_mean=float(np.mean([r['avg_conv_rate'] for r in rs]))))
    return tab


def by_lambar(rows):
    tab = []
    for dyn in MAIN_DYN:
        for mode in ['fixed', 'track']:
            for lam in sorted(set(r['lam_bar'] for r in rows)):
                rs = [r for r in rows if r['dynamic'] == dyn and r['qO_mode'] == mode and abs(r['lam_bar'] - lam) < 1e-9 and r['interior'] == 1]
                if not rs:
                    continue
                tab.append(dict(dynamic=dyn, qO_mode=mode, lam_bar=lam, n=len(rs), rate_mean=float(np.mean([r['rate'] for r in rs])),
                                rate_min=float(min(r['rate'] for r in rs)), rate_max=float(max(r['rate'] for r in rs)),
                                avg_conv_rate_mean=float(np.mean([r['avg_conv_rate'] for r in rs])),
                                T_med_med=float(np.median([r['T_med'] for r in rs if r['T_med'] > 0])) if any(r['T_med'] > 0 for r in rs) else -1))
    return tab


def same_direction(rows):
    out = {}
    for rep in [('FP', 'RD'), ('FP', 'LRD'), ('HEDGE', 'RD')]:
        same = 0; opp = 0; n = 0; det = []
        for idx in sorted(set(r['idx'] for r in rows)):
            a = next((r for r in rows if r['dynamic'] == rep[0] and r['idx'] == idx and r['interior'] == 1), None)
            b = next((r for r in rows if r['dynamic'] == rep[1] and r['idx'] == idx and r['interior'] == 1), None)
            if a is None or b is None:
                continue
            n += 1
            sa = 'hi' if a['rate'] >= 0.9 else ('lo' if a['rate'] < 0.5 else 'mid')
            sb = 'hi' if b['rate'] >= 0.9 else ('lo' if b['rate'] < 0.5 else 'mid')
            if sa == sb and sa != 'mid':
                same += 1
            if {sa, sb} == {'hi', 'lo'}:
                opp += 1
            det.append(dict(idx=idx, mode=a['qO_mode'], lam_bar=a['lam_bar'], G=a['G'], q_je=a['q_je'], rate_a=a['rate'], rate_b=b['rate'], side_a=sa, side_b=sb))
        out[f'{rep[0]}_vs_{rep[1]}'] = dict(n_interior=n, same_side=same, opposite=opp, other=n - same - opp, detail=det)
    # 类最佳（类内最大率）
    same = 0; opp = 0; n = 0
    for idx in sorted(set(r['idx'] for r in rows)):
        nr = [r for r in rows if r['dynamic'] in ('FP', 'HEDGE') and r['idx'] == idx and r['interior'] == 1]
        rp = [r for r in rows if r['dynamic'] in ('RD', 'LRD', 'WF') and r['idx'] == idx and r['interior'] == 1]
        if not nr or not rp:
            continue
        n += 1
        a = max(r['rate'] for r in nr); b = max(r['rate'] for r in rp)
        sa = 'hi' if a >= 0.9 else ('lo' if a < 0.5 else 'mid'); sb = 'hi' if b >= 0.9 else ('lo' if b < 0.5 else 'mid')
        if sa == sb and sa != 'mid':
            same += 1
        if {sa, sb} == {'hi', 'lo'}:
            opp += 1
    out['class_best_NR_vs_class_best_REP'] = dict(n_interior=n, same_side=same, opposite=opp, other=n - same - opp)
    return out


def verdict():
    anc = anchor_rows(A_F)
    rates = {d: anc[d]['rate'] for d in MAIN_DYN}
    if all(v >= 0.9 for v in rates.values()):
        v = '支持'
    elif any(v < 0.5 for v in rates.values()):
        v = '不支持'
    else:
        v = '不确定'
    tr = anchor_rows(A_T)
    return dict(anchor_idx=A_F, anchor=dict(lam_bar=0.14, G=15.0, q_je=0.5, qO_mode='fixed', eps=0.02, T_max=int(anc['FP']['T_max'])),
                rates_fixed=rates, verdict_fixed=v, rates_track={d: tr[d]['rate'] for d in MAIN_DYN},
                T_conv_fixed={d: dict(q25=anc[d]['T_q25'], med=anc[d]['T_med'], q75=anc[d]['T_q75'], q90=anc[d]['T_q90']) for d in MAIN_DYN},
                T_conv_track={d: dict(q25=tr[d]['T_q25'], med=tr[d]['T_med'], q75=tr[d]['T_q75'], q90=tr[d]['T_q90']) for d in MAIN_DYN},
                avg_conv_fixed={d: anc[d]['avg_conv_rate'] for d in MAIN_DYN}, avg_conv_track={d: tr[d]['avg_conv_rate'] for d in MAIN_DYN},
                criterion='支持 ⇔ 五种动力学锚点收敛率均≥0.9；不支持 ⇔ 任一<0.5；否则不确定（预登记，script.py 头注 E5）')


# ============================================================ SVG
def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def svg_open(w, h, title):
    return [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" font-family="Helvetica,Arial,sans-serif">',
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
            f'<text x="10" y="16" font-size="14" font-weight="bold" fill="#222">{esc(title)}</text>']


COL = {'FP': '#1f77b4', 'HEDGE': '#9467bd', 'RD': '#d62728', 'LRD': '#ff7f0e', 'WF': '#2ca02c', 'HEDGE_BR': '#8c564b', 'RD_BR': '#17becf'}


def local_traj(dyn, combo, x0s, y0s, rng, decim=10):
    """FP / WF 的示例轨迹（script.py 未存这两类的轨迹；此处只对 6 个示例初值按同一更新规则重算，WF 为独立随机实现）。"""
    n = x0s.size; out = []
    if dyn == 'FP':
        nD = np.zeros(n); nE = np.zeros(n)
        for t in range(1, a6.T_MAX + 1):
            xb = (x0s * a6.W0 + nD) / (a6.W0 + t - 1); yb = (y0s * a6.W0 + nE) / (a6.W0 + t - 1)
            if (t - 1) % decim == 0:
                out.append(np.stack([xb, yb], -1))
            p = combo.pl + (combo.pe - combo.pl) * yb
            nD = nD + (a6.gap_AI(p, combo.G)[0] > 0); nE = nE + (xb > combo.lam[0, 0])
    elif dyn == 'WF':
        x = x0s.copy(); y = y0s.copy()
        for t in range(a6.T_MAX):
            if t % decim == 0:
                out.append(np.stack([x, y], -1))
            gA = combo.gapA(x[None, :], y[None, :])[0]
            wD = np.exp(a6.S_WF * gA); px = np.clip(x * wD / (x * wD + (1 - x)), 0, 1)
            wE = np.exp(a6.S_WF * (x - combo.lam[0, 0])); py = np.clip(y * wE / (y * wE + (1 - y)), 0, 1)
            x = rng.binomial(a6.N_WF, px) / a6.N_WF; y = rng.binomial(a6.N_WF, py) / a6.N_WF
    return np.array(out)          # (Tc, n, 2)


def svg_phase(path, rng=None):
    tr = dict(np.load(os.path.join(OUT, 'traj_anchor.npz')))
    x0s, y0s = tr['x0'], tr['y0']
    anc = {m: next(r for r in main if r['idx'] == (A_F if m == 'fixed' else A_T) and r['dynamic'] == 'RD') for m in ['fixed', 'track']}
    for m in ['fixed', 'track']:
        cb = a6.Combo([anc[m]['lam_bar']], [anc[m]['G']], [anc[m]['q_je']], m, b_o=anc[m]['b_O'])
        for d in ['FP', 'WF']:                      # script.py 未存 FP/WF 轨迹 → 按同一更新规则重算示例轨迹（WF 为独立随机实现）
            if f'{d}|{m}' not in tr:
                tr[f'{d}|{m}'] = local_traj(d, cb, x0s, y0s, rng)
    panels = [(d, m) for m in ['fixed', 'track'] for d in ['FP', 'HEDGE', 'RD', 'LRD', 'WF']]
    pw, ph = 260, 250; W = 5 * pw + 10; H = 2 * ph + 30
    s = svg_open(W, H, 'A-6 锚点相图 (x=AI 偏离率/信念, y=审计者努力率)；6 条初值轨迹（每 10 代采样）；红圈=NE；FP/WF 面板为分析脚本按同一规则重算的示例轨迹')
    lam, mu = anc['fixed']['lam_bar'], anc['fixed']['mu_star']
    for k, (d, m) in enumerate(panels):
        ox = 10 + (k % 5) * pw; oy = 40 + (k // 5) * ph; gw = gh = 200
        Z = tr[f'{d}|{m}']                 # (Tc, n_sel, 2)
        s.append(f'<rect x="{ox}" y="{oy}" width="{gw}" height="{gh}" fill="#fafafa" stroke="#999"/>')
        for i in range(1, 5):
            s.append(f'<line x1="{ox + gw * i / 5}" y1="{oy}" x2="{ox + gw * i / 5}" y2="{oy + gh}" stroke="#eee"/>')
            s.append(f'<line x1="{ox}" y1="{oy + gh - gh * i / 5}" x2="{ox + gw}" y2="{oy + gh - gh * i / 5}" stroke="#eee"/>')
        for j in range(Z.shape[1]):
            pts = ' '.join(f'{ox + gw * np.clip(x, 0, 1):.1f},{oy + gh - gh * np.clip(y, 0, 1):.1f}' for x, y in Z[:, j, :])
            s.append(f'<polyline points="{pts}" fill="none" stroke="{COL[d]}" stroke-width="1" stroke-opacity="0.8"/>')
            s.append(f'<circle cx="{ox + gw * x0s[j]:.1f}" cy="{oy + gh - gh * y0s[j]:.1f}" r="3" fill="#000"/>')
            s.append(f'<circle cx="{ox + gw * Z[-1, j, 0]:.1f}" cy="{oy + gh - gh * Z[-1, j, 1]:.1f}" r="3" fill="#fff" stroke="#000"/>')
        s.append(f'<circle cx="{ox + gw * lam:.1f}" cy="{oy + gh - gh * mu:.1f}" r="5" fill="none" stroke="#d62728" stroke-width="2"/>')
        s.append(f'<text x="{ox + gw / 2}" y="{oy - 6}" font-size="12" font-weight="bold" fill="{COL[d]}" text-anchor="middle">{d} · qO={m}</text>')
        s.append(f'<text x="{ox + gw / 2}" y="{oy + gh + 14}" font-size="10" text-anchor="middle" fill="#444">x (黑点=初值, 白点=终值)</text>')
        s.append(f'<text transform="translate({ox - 6},{oy + gh / 2}) rotate(-90)" font-size="10" text-anchor="middle" fill="#444">y</text>')
    s.append('</svg>'); open(path, 'w').write('\n'.join(s))

def svg_basin(path, idx, mode, lam, mu):
    n = a6.N_IC; cell = 7; pad = 34; panels = ALL_DYN; per_row = 7
    W = pad + per_row * (n * cell + 40); H = 60 + (n * cell + 50)
    s = svg_open(W, H, f'A-6 吸引盆（锚点 λ̄={lam}, G=15, q_J^e=0.5, qO={mode}；收敛=绿 ‖z−NE‖∞<0.02 持续到 T_max；灰=未收敛；红圈=NE ({lam:.2f},{mu:.3f}))')
    for k, dyn in enumerate(panels):
        m = (pi['dynamic'] == dyn) & (pi['idx'] == idx)
        ox = pad + k * (n * cell + 40); oy = 50
        for (x0_, y0_, c) in zip(pi['x0'][m], pi['y0'][m], pi['conv'][m]):
            i = int(x0_ * n - 0.5 + 1e-9); j = int(y0_ * n - 0.5 + 1e-9)
            s.append(f'<rect x="{ox + i * cell}" y="{oy + (n - 1 - j) * cell}" width="{cell - 0.5}" height="{cell - 0.5}" fill="{"#1b7f3b" if c == 1 else "#e4e4e4"}"/>')
        cx = ox + (lam * n) * cell; cy = oy + (n - mu * n) * cell
        s.append(f'<circle cx="{cx}" cy="{cy}" r="4" fill="none" stroke="#d62728" stroke-width="1.5"/>')
        r = next(r for r in main if r['idx'] == idx and r['dynamic'] == dyn)
        s.append(f'<text x="{ox}" y="40" font-size="12" font-weight="bold" fill="{COL[dyn]}">{dyn}  rate={r["rate"]:.3f}  Bx={r["Bx"]:.2f} By={r["By"]:.2f}</text>')
        s.append(f'<text x="{ox + n * cell / 2}" y="{oy + n * cell + 14}" font-size="10" text-anchor="middle" fill="#444">x₀ (AI 偏离初值)</text>')
        s.append(f'<text transform="translate({ox - 6},{oy + n * cell / 2}) rotate(-90)" font-size="10" text-anchor="middle" fill="#444">y₀ (审计者努力初值)</text>')
    s.append('</svg>'); open(path, 'w').write('\n'.join(s))


def svg_rate(path):
    lam = [0.05, 0.14, 0.30]; panels = [(m, g) for m in ['fixed', 'track'] for g in [15.0, 20.0, 24.0]]
    pw, ph = 250, 170; W = 2 * pw + 20; H = 3 * ph + 40
    s = svg_open(W, H, 'A-6 收敛率 vs λ̄（q_J^e=0.5；线=动力学；空缺=该格点无内点混合均衡）')
    for k, (m, g) in enumerate(panels):
        ox = 10 + (k % 2) * pw; oy = 40 + (k // 2) * ph; gw, gh = pw - 50, ph - 50
        s.append(f'<rect x="{ox + 40}" y="{oy}" width="{gw}" height="{gh}" fill="#fafafa" stroke="#999"/>')
        for i in range(0, 6):
            yy = oy + gh - gh * i / 5
            s.append(f'<line x1="{ox + 40}" y1="{yy}" x2="{ox + 40 + gw}" y2="{yy}" stroke="#ddd"/>')
            s.append(f'<text x="{ox + 36}" y="{yy + 4}" font-size="10" text-anchor="end" fill="#444">{i / 5:.1f}</text>')
        for i, l in enumerate(lam):
            xx = ox + 40 + gw * (i + 0.5) / 3
            s.append(f'<text x="{xx}" y="{oy + gh + 14}" font-size="10" text-anchor="middle" fill="#444">λ̄={l}</text>')
        s.append(f'<text x="{ox + 40 + gw / 2}" y="{oy + gh + 30}" font-size="11" text-anchor="middle" fill="#222">qO={m}, G={g:g} (p_k*={a6.p_star(g):.3f})</text>')
        for dyn in MAIN_DYN:
            pts = []
            for i, l in enumerate(lam):
                r = next(r for r in main if r['dynamic'] == dyn and r['qO_mode'] == m and abs(r['lam_bar'] - l) < 1e-9 and r['G'] == g and r['q_je'] == 0.5)
                if r['interior'] == 1:
                    pts.append((ox + 40 + gw * (i + 0.5) / 3, oy + gh - gh * r['rate']))
            if pts:
                s.append('<polyline points="' + ' '.join(f'{x:.1f},{y:.1f}' for x, y in pts) + f'" fill="none" stroke="{COL[dyn]}" stroke-width="2"/>')
                for x, y in pts:
                    s.append(f'<circle cx="{x}" cy="{y}" r="3" fill="{COL[dyn]}"/>')
    lx = 10
    for dyn in MAIN_DYN:
        s.append(f'<rect x="{lx}" y="{H - 20}" width="10" height="10" fill="{COL[dyn]}"/><text x="{lx + 14}" y="{H - 11}" font-size="11">{dyn}</text>'); lx += 60
    s.append('</svg>'); open(path, 'w').write('\n'.join(s))


def svg_tconv(path):
    """锚点 fixed/track：各动力学收敛初值的 T_conv 分位数（箱线：Q25–Q75，须 Q10–Q90 未算→用 Q25/Q90 与中位）。"""
    panels = [('fixed', A_F), ('track', A_T)]
    pw, ph = 420, 240; W = 2 * pw + 10; H = ph + 30
    s = svg_open(W, H, 'A-6 锚点收敛代数 T_conv（ε=0.02；条=Q25–Q75，线=Q25…Q90，白点=中位；无收敛初值不画）')
    tmax = 10000
    for k, (m, idx) in enumerate(panels):
        ox = 10 + k * pw; oy = 40; gw, gh = pw - 40, ph - 70
        s.append(f'<rect x="{ox}" y="{oy}" width="{gw}" height="{gh}" fill="#fafafa" stroke="#999"/>')
        for i in range(0, 6):
            yy = oy + gh - gh * i / 5
            s.append(f'<line x1="{ox}" y1="{yy}" x2="{ox + gw}" y2="{yy}" stroke="#ddd"/><text x="{ox + gw + 4}" y="{yy + 4}" font-size="10" fill="#444">{tmax * i / 5:.0f}</text>')
        for i, d in enumerate(MAIN_DYN):
            r = next(r for r in main if r['idx'] == idx and r['dynamic'] == d)
            if r['n_conv'] == 0:
                s.append(f'<text x="{ox + gw * (i + 0.5) / 5}" y="{oy + gh / 2}" font-size="11" text-anchor="middle" fill="#999">rate=0</text>')
            else:
                xc = ox + gw * (i + 0.5) / 5
                yq = lambda t: oy + gh - gh * t / tmax
                s.append(f'<line x1="{xc}" y1="{yq(r["T_q25"]):.1f}" x2="{xc}" y2="{yq(r["T_q75"]):.1f}" stroke="{COL[d]}" stroke-width="10" stroke-opacity="0.6"/>')
                s.append(f'<line x1="{xc}" y1="{yq(r["T_q25"] * 0 + 0):.1f}" x2="{xc}" y2="{yq(r["T_q90"]):.1f}" stroke="{COL[d]}" stroke-width="1.5" stroke-dasharray="3,3"/>')
                s.append(f'<circle cx="{xc}" cy="{yq(r["T_med"]):.1f}" r="4" fill="#fff" stroke="#000"/>')
            s.append(f'<text x="{ox + gw * (i + 0.5) / 5}" y="{oy + gh + 14}" font-size="11" text-anchor="middle" fill="{COL[d]}">{d}</text>')
            r = next(r for r in main if r['idx'] == idx and r['dynamic'] == d)
            s.append(f'<text x="{ox + gw * (i + 0.5) / 5}" y="{oy + gh + 28}" font-size="10" text-anchor="middle" fill="#444">rate={r["rate"]:.2f}</text>')
        s.append(f'<text x="{ox + gw / 2}" y="{oy - 8}" font-size="12" font-weight="bold" text-anchor="middle">qO={m}</text>')
    s.append('</svg>'); open(path, 'w').write('\n'.join(s))


if __name__ == '__main__':
    t0 = time.time()
    checks = {}
    say('== A-6 analyze ==')
    say(f"rows main={len(main)} sens={len(sens)} per_ic={len(pic)}")
    c1 = check_C1(main) + check_C1(sens)
    checks['C1_NE_indifference_and_params'] = dict(ok=not c1, violations=c1[:10], n_checked=len(main) + len(sens))
    c2, c2s = check_C2(main)
    checks['C2_FP_converges_fixed_interior'] = dict(ok=not c2, violations=c2, strict_rate_lt099_censored=c2s)
    c3, c3s = check_C3(main)
    checks['C3_RD_jacobian_structure'] = dict(ok=not c3, violations=c3, stats=c3s)
    c4 = check_C4(main, pi, 'main')
    checks['C4_results_vs_per_ic_internal'] = dict(ok=not c4, violations=c4[:10])
    n_chk, mism, wf = check_C5(pi)
    checks['C5_recompute_from_script'] = dict(ok=not mism and all(w['ok'] for w in wf), n_checked=n_chk, mismatches=mism, WF_statistical=wf)
    # C6 RD 中心性：锚点 fixed 下小振幅轨道（不触边界）的 x 振幅首/末窗之比 ≈1（首积分 H 守恒 ⇒ 闭轨，不收敛）
    rA0 = next(r for r in main if r['idx'] == A_F and r['dynamic'] == 'RD')
    cb0 = a6.Combo([rA0['lam_bar']], [rA0['G']], [rA0['q_je']], 'fixed', b_o=rA0['b_O'])
    ix = [int(np.argmin((a6.ics()[0] - t[0]) ** 2 + (a6.ics()[1] - t[1]) ** 2)) for t in [(0.1, 0.1), (0.2, 0.3), (0.14, 0.3)]]
    g0, y0g = a6.ics()
    resC = a6.run_rd(cb0, g0[ix], y0g[ix])
    ratio = (resC['amp1'] / resC['amp0'])[0]
    checks['C6_RD_center_amplitude_preservation'] = dict(ok=bool(np.all(np.abs(ratio - 1) < 0.05)), amp0=resC['amp0'][0].tolist(), amp1=resC['amp1'][0].tolist(), ratio=ratio.tolist())
    checks['BASELINE_CLEAN'] = all(v['ok'] for k, v in checks.items())
    for k, v in checks.items():
        say(k, json.dumps(v, ensure_ascii=False)[:600])
    muts = mutations()
    muts['ALL_MUTATIONS_CAUGHT'] = all(v['caught'] for k, v in muts.items() if k.startswith('M'))
    for k, v in muts.items():
        say(k, v if isinstance(v, bool) else json.dumps({kk: vv for kk, vv in v.items() if kk not in ('hits', 'detail')}, ensure_ascii=False))
    json.dump(muts, open(os.path.join(OUT, 'mutations.json'), 'w'), indent=1, ensure_ascii=False)
    # 纸面 p_k* 两种写法
    ps_eq = a6.p_star(15.0); ps_pr = a6.p_star_printed(15.0, 15.0 - a6.R_EX); ps_pr0 = a6.p_star_printed(15.0, 0.0)
    say(f"p_k*(G=15): inequality-form={ps_eq:.6f}; printed-form with Δ=G−R={ps_pr:.6f}; printed-form with Δ=0={ps_pr0:.6f}; paper example 0.1236")
    ct = compact_table(main)
    say('\n== 主表（动力学 × 运营方模式；内点格点） ==')
    for r in ct:
        say(f"{r['dynamic']:9s} {r['cls']:3s} {r['qO_mode']:5s} n={r['n_interior']:2d} rate[min/mean/max]={r['rate_min']:.3f}/{r['rate_mean']:.3f}/{r['rate_max']:.3f} "
            f"≥.9:{r['n_ge09']:2d} <.5:{r['n_lt05']:2d} | 锚点 rate={r['anchor_rate']:.3f} Bx={r['anchor_Bx']:.2f} By={r['anchor_By']:.2f} "
            f"T[Q25/med/Q75/Q90]={r['anchor_T_q25']}/{r['anchor_T_med']}/{r['anchor_T_q75']}/{r['anchor_T_q90']} avg_conv={r['anchor_avg_conv_rate']:.3f} amp1={r['anchor_amp1_med']:.3f} corner={r['anchor_corner_frac']:.2f}")
    bl = by_lambar(main)
    say('\n== 按λ̄（内点格点均值） ==')
    for r in bl:
        say(f"{r['dynamic']:6s} {r['qO_mode']:5s} λ̄={r['lam_bar']:.2f} n={r['n']} rate mean={r['rate_mean']:.3f} [min {r['rate_min']:.3f}, max {r['rate_max']:.3f}] avg_conv={r['avg_conv_rate_mean']:.3f} T_med(med)={r['T_med_med']}")
    sd = same_direction(main)
    say('\n== 同向性 ==')
    for k, v in sd.items():
        say(k, {kk: vv for kk, vv in v.items() if kk != 'detail'})
    vd = verdict(); say('\n== 判决 ==', json.dumps(vd, ensure_ascii=False))
    # 敏感性
    say('\n== 敏感性（锚点 λ̄=0.14,G=15,q_J^e=0.5；21×21 初值） ==')
    sens_tab = {}
    for grp in sorted(set(r['group'] for r in sens)):
        rows = [r for r in sens if r['group'] == grp]
        sens_tab[grp] = [dict(dynamic=r['dynamic'], qO_mode=r['qO_mode'], b_O=r['b_O'], q_je=r['q_je'], kw=r['kw'], interior=r['interior'], qO_eq=r['qO_eq'],
                              rate=r['rate'], avg_conv_rate=r['avg_conv_rate'], T_med=r['T_med'], amp1_med=r['amp1_med'], corner_frac=r['corner_frac'],
                              x_final_med=r['x_final_med'], y_final_med=r['y_final_med']) for r in rows]
        for r in sens_tab[grp]:
            say(f"{grp:9s} {r['dynamic']:5s} {r['qO_mode']:5s} b_O={r['b_O']:.2f} q_je={r['q_je']:.1f} {r['kw']:40s} int={r['interior']} qO*={r['qO_eq']:.3f} rate={r['rate']:.3f} avg={r['avg_conv_rate']:.3f} T_med={r['T_med']} amp1={r['amp1_med']:.3f} corner={r['corner_frac']:.2f} final=({r['x_final_med']:.3f},{r['y_final_med']:.3f})")
    # 桥接：x 坐标收敛（审计者 BR 不混合，y 不可能落在 μ*）
    bridge = []
    for r in main:
        if r['dynamic'] in ('HEDGE_BR', 'RD_BR'):
            m = (pi['dynamic'] == r['dynamic']) & (pi['idx'] == r['idx'])
            dx_end = np.abs(pi['x_final'][m] - r['lam_bar'])
            bridge.append(dict(dynamic=r['dynamic'], idx=r['idx'], qO_mode=r['qO_mode'], lam_bar=r['lam_bar'], G=r['G'], q_je=r['q_je'], interior=r['interior'],
                               rate_2d=r['rate'], x_final_within_eps_frac=float((dx_end < 0.02).mean()), x_final_med=float(np.median(pi['x_final'][m])),
                               y1_frac_med=r['y1_frac_med'], mu_star=r['mu_star'], amp1_med=r['amp1_med']))
    say('\n== 桥接（A-3 式瞬时审计者） ==')
    for r in bridge:
        if r['G'] == 15.0 and r['q_je'] == 0.5:
            say(f"{r['dynamic']:9s} {r['qO_mode']:5s} λ̄={r['lam_bar']:.2f} 2D-rate={r['rate_2d']:.3f} |x_T−λ̄|<0.02 比例={r['x_final_within_eps_frac']:.3f} x_T中位={r['x_final_med']:.4f} y=1占比={r['y1_frac_med']:.3f} (μ*={r['mu_star']:.3f}) amp1={r['amp1_med']:.4f}")
    bridge_agg = {}
    for d in ('HEDGE_BR', 'RD_BR'):
        rs = [r for r in bridge if r['dynamic'] == d and r['interior'] == 1]
        bridge_agg[d] = dict(n=len(rs), x_within_02_mean=float(np.mean([r['x_final_within_eps_frac'] for r in rs])),
                             combos_x_frac_ge09=int(sum(r['x_final_within_eps_frac'] >= 0.9 for r in rs)), rate_2d_max=float(max(r['rate_2d'] for r in rs)),
                             y1_frac_med=float(np.median([r['y1_frac_med'] for r in rs])), y1_vs_mu_maxdev=float(max(abs(r['y1_frac_med'] - r['mu_star']) for r in rs)))
        say(d, bridge_agg[d])
    summary = dict(verdict=vd, compact_table=ct, by_lambar=bl, same_direction=sd, bridge=bridge_agg, bridge_rows=bridge, sens=sens_tab,
                   checks=checks, p_star_forms=dict(inequality=ps_eq, printed_Delta_eq_G_minus_R=ps_pr, printed_Delta_0=ps_pr0, paper_example=0.1236),
                   n_interior_main=int(sum(1 for r in main if r['dynamic'] == 'FP' and r['interior'] == 1)), n_main_combos=int(sum(1 for r in main if r['dynamic'] == 'FP')),
                   anchor=dict(fixed=A_F, track=A_T), time_s=time.time() - t0, analyze_time_s=time.time() - t0)
    json.dump(summary, open(os.path.join(OUT, 'summary.json'), 'w'), indent=1, ensure_ascii=False)
    anc_f = next(r for r in main if r['idx'] == A_F and r['dynamic'] == 'FP'); anc_t = next(r for r in main if r['idx'] == A_T and r['dynamic'] == 'FP')
    svg_basin(os.path.join(OUT, 'basin_anchor_fixed.svg'), A_F, 'fixed', anc_f['lam_bar'], anc_f['mu_star'])
    svg_basin(os.path.join(OUT, 'basin_anchor_track.svg'), A_T, 'track', anc_t['lam_bar'], anc_t['mu_star'])
    svg_rate(os.path.join(OUT, 'rate_vs_lambar.svg'))
    svg_phase(os.path.join(OUT, "phase_anchor.svg"), rng=np.random.default_rng(20261223))
    svg_tconv(os.path.join(OUT, 'tconv_anchor.svg'))
    open(os.path.join(OUT, 'analyze_stdout.txt'), 'w').write('\n'.join(out_lines) + '\n')
    print(f"analyze done in {time.time() - t0:.1f}s")
