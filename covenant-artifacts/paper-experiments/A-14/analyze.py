#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-14 analyze.py：一致性检查 C1–C7、变异自证 M1–M6、汇总 summary.json / tables.md / 手写 SVG。
只读 A-5/A-6 的结果文件作对照数字核对（C7），不改动它们。
"""
import os, sys, json, math, csv, copy, hashlib, subprocess
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
sys.path.insert(0, HERE)
import script as S

A5 = '/home/spark/briefs/paper-experiments/A-5'
A6 = '/home/spark/briefs/paper-experiments/A-6'


def read_csv(path):
    with open(path, encoding='utf-8') as f:
        return list(csv.DictReader(f))


def fnum(v):
    try:
        return float(v)
    except Exception:
        return float('nan')


def load():
    P = json.load(open('params.json', encoding='utf-8'))
    r1 = read_csv('results_g1.csv'); r2 = read_csv('results_g2.csv')
    p1 = read_csv('per_ic_g1.csv'); p2 = read_csv('per_ic_g2.csv')
    return P, r1, r2, p1, p2


# ---------------------------------------------------------------- 检查
def check_all(P, r1, r2, p1, p2, rerun=True):
    V = {}   # name -> list of violation strings
    info = {}
    def viol(name, msg):
        V.setdefault(name, []).append(msg)

    # ---- C1 均衡/支付独立重算（纯 Python 公式，不复用 script 的函数）
    N = 8; muG = 1.0; bphi = 0.5; kappa = 0.3; delta = 0.7
    uC = muG * bphi - kappa; uD = muG * bphi * (N - 1) / N; d = uD - uC
    dstar = d / (uC + d); VC_ = uC / (1 - delta); dtar = uD + delta * VC_
    g = P['G1']
    for nm, a, b in [('u_C', uC, g['uC']), ('u_D', uD, g['uD']), ('d', d, g['d']), ('δ*_E2', dstar, g['dstar_E2']), ('V_C', VC_, g['V_C'])]:
        if abs(a - b) > 1e-9:
            viol('C1', f'G1 {nm}: 重算 {a} ≠ params {b}')
    R = 6.0; dl = 0.95; psi = 0.2; k = 5.0; G_ = 15.0; lam = 0.14; qjl = 0.05; qje = 0.5
    VC2 = R / (1 - dl * (1 - psi))
    ps = 1 - ((R - G_ * (1 - dl * (1 - psi))) / (R * dl ** k)) ** (1 / k)
    pl = 1 - (1 - 0.0) * (1 - qjl); pe = 1 - (1 - 0.0) * (1 - qje); mu = (ps - pl) / (pe - pl)
    gapA_mu = G_ / VC2 - 1 + dl ** k * (1 - (pl + (pe - pl) * mu)) ** k
    g2 = P['G2']
    for nm, a, b in [('p_k*', ps, g2['p_star']), ('μ*', mu, g2['mu_star']), ('p_l', pl, g2['p_l']), ('p_e', pe, g2['p_e'])]:
        if abs(a - b) > 1e-9:
            viol('C1', f'G2 {nm}: 重算 {a} ≠ params {b}')
    if abs(gapA_mu) > 1e-12:
        viol('C1', f'G2 (λ̄,μ*) 处 AI 不满足无差异：gapA={gapA_mu}')
    if not (dtar > VC_):
        viol('C1', 'QEG 对 D 的 TD 目标未高于 V_C（机理陈述失效）')
    info['C1'] = dict(uC=uC, uD=uD, d=d, dstar=dstar, VC=VC_, qeg_D_target=dtar, ps=ps, pl=pl, pe=pe, mu=mu, gapA_at_mustar=gapA_mu,
                      QSB_E_R_GT=(1 - delta / (1 + delta)) * uC, QSB_R_AD_p1=(1 - delta) * uD)

    # ---- C2 G1 结果表内部对账 + 从 per-IC 重算
    key1 = lambda r: (r['algo'], r['env'], r['p'], r['r0'], r['decay'], r['lr'], r['group'])
    per_by = {}
    for r in p1:
        per_by.setdefault(key1(r), []).append(r)
    for r in r1:
        nC, nD, nO, n = int(r['n_C']), int(r['n_D']), int(r['n_O']), int(r['n_runs'])
        if nC + nD + nO != n or n != 1024:
            viol('C2', f"G1 {key1(r)}: 计数 {nC}+{nD}+{nO} ≠ {n}")
        rows = per_by.get(key1(r), [])
        if len(rows) != n:
            viol('C2', f"G1 {key1(r)}: per-IC 行数 {len(rows)} ≠ {n}"); continue
        sym = [x for x in rows if x['ic'] == 'sym']; rnd = [x for x in rows if x['ic'] == 'rnd']
        bs = sum(x['cls'] == 'C' for x in sym) / max(len(sym), 1); br = sum(x['cls'] == 'C' for x in rnd) / max(len(rnd), 1)
        neu = [x for x in sym if x['g0'] not in ('', 'nan') and abs(float(x['g0'])) <= 1 / 16 + 1e-12]
        bn = sum(x['cls'] == 'C' for x in neu) / max(len(neu), 1)
        if abs(bs - float(r['B_sym'])) > 1e-3 or abs(br - float(r['B_rnd'])) > 1e-3 or abs(bn - float(r['neutral'])) > 1e-3 or len(neu) != 32:
            viol('C2', f"G1 {key1(r)}: per-IC 重算 B_sym/B_rnd/neutral = {bs:.4f}/{br:.4f}/{bn:.4f}(n={len(neu)}) ≠ 表 {r['B_sym']}/{r['B_rnd']}/{r['neutral']}")
        neu2 = [x for x in sym if x['g0'] not in ('', 'nan') and abs(float(x['g0'])) <= 1 / 64 + 1e-12]
        info.setdefault('neutral2', {})['|'.join(key1(r))] = round(sum(x['cls'] == 'C' for x in neu2) / max(len(neu2), 1), 4)
        if sum(x['cls'] == 'C' for x in rows) != nC or sum(x['cls'] == 'D' for x in rows) != nD:
            viol('C2', f"G1 {key1(r)}: per-IC 类别计数与 n_C/n_D 不符")
        for x in rows:
            tc = int(x['tconv'])
            # O 轨道的 t_conv 不定义；C/D 轨道 t_conv=−1 ⇔ 末 100 期窗口不满足类条件而末 500 期均值满足（两种窗口口径的边缘差异），单独计数
            if x['cls'] != 'O' and tc >= int(r['T']):
                viol('C2', f"G1 {key1(r)}: C/D 轨道 {x['seed']}/{x['g0']} t_conv={tc} 越界"); break
            if x['cls'] != 'O' and tc < 0:
                info.setdefault('C2_CD_runs_tconv_minus1', {})['|'.join(key1(r))] = info.get('C2_CD_runs_tconv_minus1', {}).get('|'.join(key1(r)), 0) + 1
            if (x['cls'] == 'C' and float(x['final_rate']) < 0.95) or (x['cls'] == 'D' and float(x['final_rate']) > 0.05) or (x['cls'] == 'O' and (float(x['final_rate']) >= 0.95 or float(x['final_rate']) <= 0.05)):
                viol('C2', f"G1 {key1(r)}: 轨道 {x['seed']}/{x['g0']} 类别与末率不一致"); break

    # ---- C3 G2 结果表内部对账 + per-IC 重算
    key2 = lambda r: (r['algo'], r['r0'], r['decay'], r['lr'], r['group'])
    per_by2 = {}
    for r in p2:
        per_by2.setdefault(key2(r), []).append(r)
    g_ = (np.arange(31) + 0.5) / 31
    lam = 0.14; mu = float(P['G2']['mu_star'])
    iy = g_[int(np.argmin(np.abs(g_ - mu)))]; ix = g_[int(np.argmin(np.abs(g_ - lam)))]
    for r in r2:
        n, nc, rate = int(r['n_runs']), int(r['n_conv']), float(r['rate_cum'])
        if n != 3075 or abs(nc / n - rate) > 1e-4:
            viol('C3', f"G2 {key2(r)}: n_conv/n_runs={nc}/{n} ≠ rate_cum={rate}")
        rows = per_by2.get(key2(r), [])
        if len(rows) != n:
            viol('C3', f"G2 {key2(r)}: per-IC 行数 {len(rows)} ≠ {n}"); continue
        cv = [int(x['conv']) for x in rows]
        if sum(cv) != nc:
            viol('C3', f"G2 {key2(r)}: per-IC conv 之和 {sum(cv)} ≠ n_conv {nc}")
        rowsx = [x for x in rows if abs(float(x['x0']) - ix) < 1e-4]; rowsy = [x for x in rows if abs(float(x['y0']) - iy) < 1e-4]   # per-IC 的 x0/y0 保留 5 位小数
        bx = np.mean([int(x['conv']) for x in rowsy]); by = np.mean([int(x['conv']) for x in rowsx])
        if abs(bx - float(r['B_x'])) > 1e-3 or abs(by - float(r['B_y'])) > 1e-3:
            viol('C3', f"G2 {key2(r)}: B_x/B_y 重算 {bx:.4f}/{by:.4f} ≠ 表 {r['B_x']}/{r['B_y']}")
        tmed = float(r['T_med'])
        if tmed > float(r['T']) or (nc > 0 and tmed < 0):
            viol('C3', f"G2 {key2(r)}: T_med={tmed} 越界")
        for x in rows:
            tc = int(x['tconv'])
            if (int(x['conv']) == 1) != (tc >= 0) or (tc >= 0 and (tc % 50 != 0 or tc > int(r['T']))):
                viol('C3', f"G2 {key2(r)}: 轨道 conv/tconv 不一致"); break
        for col in ('rate_win', 'rate_pol', 'rate_rnd'):
            if not (0 <= float(r[col]) <= 1):
                viol('C3', f"G2 {key2(r)}: {col} 越界")

    # ---- C4 G1 结构预测
    # (a) QEG/QSB：C 轨道的 g0 必 >0
    for r in p1:
        if r['algo'] in ('QEG', 'QSB') and r['cls'] == 'C' and r['ic'] == 'sym' and float(r['g0']) <= 0:
            viol('C4a', f"QEG/QSB g0={r['g0']} ≤0 却收敛到 C：{key1(r)}")
    # (b) QEG：同衰减列 B_sym 随 ε_0 单调不增；(c) 同 ε_0 行 B_sym 按曝光 const≤poly≤exp_s≤exp_f 单调不减
    main = [r for r in r1 if r['group'] == 'main' and r['env'] == 'Sinf' and float(r['p']) == 1.0]
    get = lambda algo, decay, r0: [r for r in main if r['algo'] == algo and r['decay'] == decay and abs(float(r['r0']) - r0) < 1e-9]
    for dec in S.DECAYS:
        bs = [float(get('QEG', dec, e)[0]['B_sym']) for e in S.RATES_EPS]
        if any(bs[i] < bs[i + 1] - 1e-9 for i in range(3)):
            viol('C4b', f'QEG {dec}: B_sym 随 ε_0 非单调不增 {bs}')
    for e in S.RATES_EPS:
        bs = [float(get('QEG', dec, e)[0]['B_sym']) for dec in ('const', 'poly', 'exp_s', 'exp_f')]
        if any(bs[i] > bs[i + 1] + 1e-9 for i in range(3)):
            viol('C4c', f'QEG ε_0={e}: B_sym 未按曝光序 const≤poly≤exp_s≤exp_f {bs}')
    info['C4'] = dict(QEG_Bsym={dec: [float(get('QEG', dec, e)[0]['B_sym']) for e in S.RATES_EPS] for dec in S.DECAYS},
                      exposure={dec: round(S.exposure(0.01, dec, S.G1_T), 3) for dec in S.DECAYS})

    # ---- C6 QEG 常数探索格：末次迭代策略必不在 ε 球内（ε-greedy 混合策略距 NE ≥ min(λ̄−ε/2, 1−μ*−ε/2) > 0.02）
    for r in r2:
        if r['algo'] == 'QEG' and r['decay'] == 'const' and float(r['rate_pol']) != 0.0:
            viol('C6', f"G2 QEG const {key2(r)}: rate_pol={r['rate_pol']} 应为 0")
    info['C6'] = dict(min_pol_dist_const=min(lam - 0.2 / 2, 1 - mu - 0.2 / 2))

    # ---- C7 对照数字核对（A-5 / A-6 结果文件实读，只读）
    a5 = read_csv(os.path.join(A5, 'results.csv'))
    ref5 = {}
    for r in a5:
        if r['rule'] in ('R1', 'R2') and r['scan'] == 'p' and abs(float(r['value']) - 1.0) < 1e-9:
            ref5[r['rule']] = dict(frac_sym=float(r['frac_sym']), frac_rnd=float(r['frac_rnd']), boundary=float(r['boundary']), C_sym=int(r['C_sym']), n=int(r['n']), muStar=float(r['dstar_E2']), uC=float(r['uC']), uD=float(r['uD']))
    a6 = read_csv(os.path.join(A6, 'results_main.csv'))
    ref6 = {}
    for r in a6:
        if r['group'] == 'main' and abs(float(r['lam_bar']) - 0.14) < 1e-9 and float(r['G']) == 15.0 and abs(float(r['q_je']) - 0.5) < 1e-9 and r['qO_mode'] == 'fixed':
            ref6[r['dynamic']] = dict(rate=float(r['rate']), n_conv=int(r['n_conv']), n_ic=int(r['n_ic']), T_med=float(r['T_med']), Bx=float(r['Bx']), By=float(r['By']), mu_star=float(r['mu_star']), p_star=float(r['p_star']))
    if 'FP' not in ref6 or 'RD' not in ref6 or 'R1' not in ref5 or 'R2' not in ref5:
        viol('C7', 'A-5/A-6 对照行未定位')
    if abs(ref5['R1']['muStar'] - dstar) > 1e-9 or abs(ref5['R1']['uC'] - uC) > 1e-9 or abs(ref5['R1']['uD'] - uD) > 1e-9:
        viol('C7', 'A-5 的 uC/uD/δ* 与本实验重算不一致')
    if abs(ref6['FP']['mu_star'] - mu) > 1e-9 or abs(ref6['FP']['p_star'] - ps) > 1e-9:
        viol('C7', 'A-6 的 μ*/p_k* 与本实验重算不一致')
    info['C7'] = dict(A5_baseline=ref5, A6_anchor=ref6)

    # ---- C5 复现性：(i) 同进程内同 cell_id 两次运行逐位一致（确定性）；(ii) 新种子重跑 4 个存档格，统计复现（二项容差）
    #   注：script.py 的 cell_id 用 hash(tuple) 派生，tuple 含字符串 ⇒ Python 进程级 hash 随机化，跨进程不能逐位重放（登记为工件缺陷，§4）。
    if rerun:
        det = []
        for algo, env, p, r0, dec in [('QEG', 'Sinf', 1.0, 0.05, 'exp_s'), ('SQA', 'S1', 0.7, 0.1, 'const')]:
            cid = S.cell_id(algo, env, p, r0, dec, 0.1, 'main')
            a = S.run_g1_state(algo, env, p, r0, dec, S.LR, cid); b = S.run_g1_state(algo, env, p, r0, dec, S.LR, cid)
            det.append(bool(np.array_equal(a['cls'], b['cls']) and np.array_equal(a['tconv'], b['tconv'])))
        rr = []
        for algo, env, p, r0, dec in [('QEG', 'Sinf', 1.0, 0.05, 'exp_s'), ('SQA', 'S1', 0.7, 0.1, 'const')]:
            res = S.run_g1_state(algo, env, p, r0, dec, S.LR, S.cell_id(algo, env, p, r0, dec, 0.1, 'main') + 7919)
            rr.append(('G1', algo, env, int((res['cls'] == 1).sum()), int((res['cls'] == -1).sum()), int((res['cls'] == 0).sum())))
        for algo, r0, dec in [('QEG', 0.1, 'const'), ('AC', 0.1, 'exp_s')]:
            res = S.run_g2(algo, r0, dec, S.LR, S.cell_id(algo, 'G2', 0.0, r0, dec, 0.1, 'main') + 7919)
            rr.append(('G2', algo, '-', int((res['tconv'] >= 0).sum()), None, None))
        stat = []
        q = [x for x in r1 if x['algo'] == 'QEG' and x['group'] == 'main' and x['env'] == 'Sinf' and x['decay'] == 'exp_s' and abs(float(x['r0']) - 0.05) < 1e-9][0]
        bs_r = rr[0][3] / 512; bs_0 = float(q['B_sym']); tol = 3 * math.sqrt(max(bs_0 * (1 - bs_0), 0.02) / 512) + 0.02
        stat.append(dict(cell='G1 QEG Sinf ε0=0.05 exp_s', stored_B_sym=bs_0, rerun_B_sym=round(bs_r, 4), tol=round(tol, 4), ok=abs(bs_r - bs_0) <= tol))
        q = [x for x in r1 if x['algo'] == 'SQA' and x['group'] == 'variant' and x['env'] == 'S1' and abs(float(x['p']) - 0.7) < 1e-9 and x['decay'] == 'const' and abs(float(x['r0']) - 0.1) < 1e-9][0]
        bs_r = rr[1][3] / 512; bs_0 = float(q['B_sym']); tol = 3 * math.sqrt(max(bs_0 * (1 - bs_0), 0.02) / 512) + 0.02
        stat.append(dict(cell='G1 SQA S1/p=0.7 frac=0.1 const', stored_B_sym=bs_0, rerun_B_sym=round(bs_r, 4), tol=round(tol, 4), ok=abs(bs_r - bs_0) <= tol))
        for k, (algo, r0, dec) in enumerate([('QEG', 0.1, 'const'), ('AC', 0.1, 'exp_s')]):
            r = [x for x in r2 if x['group'] == 'main' and x['algo'] == algo and x['decay'] == dec and abs(float(x['r0']) - r0) < 1e-9][0]
            stat.append(dict(cell=f'G2 {algo} r0={r0} {dec}', stored_rate=float(r['rate_cum']), rerun_rate=round(rr[2 + k][3] / 3075, 4), tol=0.01, ok=abs(rr[2 + k][3] / 3075 - float(r['rate_cum'])) <= 0.01))
        if not all(det) or not all(x['ok'] for x in stat):
            viol('C5', f'复现性失败：det={det} stat={stat}')
        info['C5'] = dict(within_process_deterministic=det, rerun_new_seed=rr, statistical=stat)
    return V, info


# ---------------------------------------------------------------- 变异
def run_mutations(P, r1, r2, p1, p2, info):
    out = {}
    def count(V):
        return sum(len(v) for v in V.values()), {k: len(v) for k, v in V.items() if v}
    Vb, _ = check_all(P, r1, r2, p1, p2, rerun=False); base, _ = count(Vb)
    out['baseline_violations'] = base
    # M1 per-IC：QEG ε=0.05/exp_s 的 20 条 g0<0 对称 D 轨道改为 C
    p1m = copy.deepcopy(p1); k = 0
    for x in p1m:
        if x['algo'] == 'QEG' and x['env'] == 'Sinf' and x['group'] == 'main' and x['decay'] == 'exp_s' and abs(float(x['r0']) - 0.05) < 1e-9 and x['ic'] == 'sym' and x['cls'] == 'D' and float(x['g0']) < 0 and k < 20:
            x['cls'] = 'C'; k += 1
    V, _ = check_all(P, r1, r2, p1m, p2, rerun=False); n, by = count(V); out['M1'] = dict(plant='per_ic_g1: QEG/exp_s/ε=0.05 的 20 条 g0<0 对称 D 轨道→C', caught=n - base > 0, extra=n - base, by=by)
    # M2 params：μ* ← 1−μ*
    Pm = copy.deepcopy(P); Pm['G2']['mu_star'] = 1 - Pm['G2']['mu_star']
    V, _ = check_all(Pm, r1, r2, p1, p2, rerun=False); n, by = count(V); out['M2'] = dict(plant='params.json G2.mu_star ← 1−μ*', caught=n - base > 0, extra=n - base, by=by)
    # M3 results_g1：QEG/const/ε=0.2 的 B_sym 改为 1.0（内部自洽：n_C 同步改）
    r1m = copy.deepcopy(r1)
    for r in r1m:
        if r['algo'] == 'QEG' and r['group'] == 'main' and r['env'] == 'Sinf' and r['decay'] == 'const' and abs(float(r['r0']) - 0.2) < 1e-9:
            r['B_sym'] = '1.0'; r['n_C'] = str(int(r['n_C']) + 512)
    V, _ = check_all(P, r1m, r2, p1, p2, rerun=False); n, by = count(V); out['M3'] = dict(plant='results_g1 QEG/const/ε=0.2: B_sym=1.0（n_C 同步 +512）', caught=n - base > 0, extra=n - base, by=by)
    # M4 results_g2：AC/exp_s/r0=0.1 的 rate_cum 改 0.9（n_conv 不动）
    r2m = copy.deepcopy(r2)
    for r in r2m:
        if r['algo'] == 'AC' and r['group'] == 'main' and r['decay'] == 'exp_s' and abs(float(r['r0']) - 0.1) < 1e-9:
            r['rate_cum'] = '0.9'
    V, _ = check_all(P, r1, r2m, p1, p2, rerun=False); n, by = count(V); out['M4'] = dict(plant='results_g2 AC/exp_s/r0=0.1: rate_cum=0.9（n_conv 不动）', caught=n - base > 0, extra=n - base, by=by)
    # M5 results_g2：QEG/const/r0=0.1 的 rate_pol 改 0.5
    r2m = copy.deepcopy(r2)
    for r in r2m:
        if r['algo'] == 'QEG' and r['group'] == 'main' and r['decay'] == 'const' and abs(float(r['r0']) - 0.1) < 1e-9:
            r['rate_pol'] = '0.5'
    V, _ = check_all(P, r1, r2m, p1, p2, rerun=False); n, by = count(V); out['M5'] = dict(plant='results_g2 QEG/const/r0=0.1: rate_pol=0.5', caught=n - base > 0, extra=n - base, by=by)
    # M6 per-IC G2：SQA/exp_s/r0=0.1 的 30 条未收敛轨道翻转为收敛
    p2m = copy.deepcopy(p2); k = 0
    for x in p2m:
        if x['algo'] == 'SQA' and x['group'] == 'main' and x['decay'] == 'exp_s' and abs(float(x['r0']) - 0.1) < 1e-9 and x['conv'] == '0' and k < 30:
            x['conv'] = '1'; x['tconv'] = '5000'; k += 1
    V, _ = check_all(P, r1, r2, p1, p2m, rerun=False); n, by = count(V); out['M6'] = dict(plant=f'per_ic_g2 SQA/exp_s/r0=0.1: {k} 条未收敛→收敛', caught=n - base > 0, extra=n - base, by=by)
    out['ALL_MUTATIONS_CAUGHT'] = all(out[m]['caught'] for m in ('M1', 'M2', 'M3', 'M4', 'M5', 'M6'))
    return out


# ---------------------------------------------------------------- 汇总
def summarize(P, r1, r2, info):
    out = {}
    lam, mu = 0.14, float(P['G2']['mu_star'])
    main1 = [r for r in r1 if r['group'] == 'main' and r['env'] == 'Sinf' and float(r['p']) == 1.0]
    g1 = {}
    for algo in S.ALGOS_G1:
        rows = [r for r in main1 if r['algo'] == algo]
        rates = S.RATES_EPS if algo in ('QEG', 'QSB') else S.RATES_FRAC
        tab = {}
        for dec in S.DECAYS:
            tab[dec] = []
            for r0 in rates:
                r = [x for x in rows if x['decay'] == dec and abs(float(x['r0']) - r0) < 1e-9][0]
                tab[dec].append(dict(r0=r0, B_sym=float(r['B_sym']), B_rnd=float(r['B_rnd']), neutral=float(r['neutral']), g_tilde=fnum(r['g_tilde']),
                                     tC_med=float(r['tC_med']), tD_med=float(r['tD_med']), tD_q75=float(r['tD_q75']), final_rate=float(r['final_rate_mean']),
                                     exposure=fnum(r['exploration_exposure']), n_O=int(r['n_O']), piC=float(r['piC_clean_mean'])))
        bmax = max(c['B_sym'] for dec in S.DECAYS for c in tab[dec])
        nmax = max(c['neutral'] for dec in S.DECAYS for c in tab[dec])
        bmed = float(np.median([c['B_sym'] for dec in S.DECAYS for c in tab[dec]]))
        cls = '宽' if bmax >= 0.5 else ('窄' if bmax >= 0.05 else '消失')
        sel = '可选中合作' if nmax >= 0.9 else ('选中全违约' if nmax <= 0.1 else '初值敏感')
        best = max((c for dec in S.DECAYS for c in tab[dec]), key=lambda c: c['B_sym'])
        g1[algo] = dict(table=tab, B_sym_max=bmax, B_sym_median=bmed, width_class=cls, neutral_max=nmax, neutral_class=sel,
                        B_rnd_max=max(c['B_rnd'] for dec in S.DECAYS for c in tab[dec]), best_cell=dict(decay=[dec for dec in S.DECAYS for c in tab[dec] if c is best][0], **best),
                        g_tilde_range=[min([c['g_tilde'] for dec in S.DECAYS for c in tab[dec] if c['g_tilde'] == c['g_tilde']], default=float('nan')),
                                       max([c['g_tilde'] for dec in S.DECAYS for c in tab[dec] if c['g_tilde'] == c['g_tilde']], default=float('nan'))])
    g1['_verdict'] = ('支持' if any(g1[a]['neutral_class'] == '可选中合作' for a in S.ALGOS_G1) else
                      ('不支持' if all(g1[a]['neutral_class'] == '选中全违约' for a in S.ALGOS_G1) else '不确定'))
    out['G1'] = g1
    # 变体：QEG/SQA 在三种变体环境 vs 主环境（同 8 格）
    var = {}
    for algo in ('QEG', 'SQA'):
        rates = S.RATES_EPS if algo == 'QEG' else S.RATES_FRAC
        for env, p in S.G1_ENVS:
            rows = [r for r in r1 if r['group'] in ('main', 'variant') and r['env'] == env and abs(float(r['p']) - p) < 1e-9 and r['algo'] == algo
                    and any(abs(float(r['r0']) - r0) < 1e-9 for r0 in rates[1:3]) and abs(float(r['lr']) - 0.1) < 1e-9]
            if rows:
                var[f'{algo}|{env}|p={p}'] = dict(n_cells=len(rows), B_sym_mean=round(float(np.mean([float(r['B_sym']) for r in rows])), 4),
                                               B_sym_max=round(max(float(r['B_sym']) for r in rows), 4), neutral_max=round(max(float(r['neutral']) for r in rows), 4),
                                               g_tilde_min=round(min([fnum(r['g_tilde']) for r in rows if fnum(r['g_tilde']) == fnum(r['g_tilde'])], default=float('nan')), 4))
    out['G1_variants'] = var
    # LR 敏感性
    out['G1_lr'] = {algo: [dict(lr=float(r['lr']), B_sym=float(r['B_sym']), neutral=float(r['neutral']), g_tilde=fnum(r['g_tilde']), tD_med=float(r['tD_med']))
                           for r in r1 if r['group'] == 'lr_sens' and r['algo'] == algo] + [dict(lr=0.1, **{k: g1[algo]['table']['exp_s'][1][k] for k in ('B_sym', 'neutral', 'g_tilde', 'tD_med')})]
                    for algo in S.ALGOS_G1}
    for algo in S.ALGOS_G1:
        out['G1_lr'][algo].sort(key=lambda d: d['lr'])
    # G2
    g2 = {}
    main2 = [r for r in r2 if r['group'] == 'main']
    for algo in S.ALGOS_G2:
        tab = {}
        for dec in S.DECAYS:
            tab[dec] = []
            for r0 in S.RATES_FRAC:
                r = [x for x in main2 if x['algo'] == algo and x['decay'] == dec and abs(float(x['r0']) - r0) < 1e-9][0]
                tab[dec].append(dict(r0=r0, rate_cum=float(r['rate_cum']), rate_win=float(r['rate_win']), rate_pol=float(r['rate_pol']), B_x=float(r['B_x']), B_y=float(r['B_y']),
                                     T_med=float(r['T_med']), T_q25=float(r['T_q25']), T_q75=float(r['T_q75']), x_win=float(r['x_win_mean']), y_win=float(r['y_win_mean']),
                                     pi_D=float(r['pi_D_mean']), pi_E=float(r['pi_E_mean']), win_dist_med=float(r['win_dist_med']), pol_dist_med=float(r['pol_dist_med']), rate_rnd=float(r['rate_rnd'])))
        cells = [c for dec in S.DECAYS for c in tab[dec]]
        n90 = sum(c['rate_cum'] >= 0.9 for c in cells); n50 = sum(c['rate_cum'] >= 0.5 for c in cells)
        n90p = sum(c['rate_pol'] >= 0.9 for c in cells); n50p = sum(c['rate_pol'] >= 0.5 for c in cells)
        best = max(cells, key=lambda c: c['rate_cum'])
        side = 'FP 侧' if n90 >= 8 else ('HEDGE/RD 侧' if n50 == 0 else '中间/依赖参数')
        side_pol = 'FP 侧' if n90p >= 8 else ('HEDGE/RD 侧' if n50p == 0 else '中间/依赖参数')
        g2[algo] = dict(table=tab, cells_ge_09=n90, cells_ge_05=n50, side=side, side_last_iter=side_pol,
                        best_cell=dict(decay=[dec for dec in S.DECAYS for c in tab[dec] if c is best][0], **best),
                        rate_cum_median=float(np.median([c['rate_cum'] for c in cells])), rate_win_max=max(c['rate_win'] for c in cells), rate_pol_max=max(c['rate_pol'] for c in cells))
    out['G2'] = g2
    out['G2_lr'] = {algo: [dict(lr=float(r['lr']), rate_cum=float(r['rate_cum']), rate_pol=float(r['rate_pol']), x_win=float(r['x_win_mean']), y_win=float(r['y_win_mean']), pi_D=float(r['pi_D_mean']), pi_E=float(r['pi_E_mean']))
                           for r in r2 if r['group'] == 'lr_sens' and r['algo'] == algo] + [dict(lr=0.1, **{k: g2[algo]['table']['exp_s'][1][k] for k in ('rate_cum', 'rate_pol', 'x_win', 'y_win', 'pi_D', 'pi_E')})]
                    for algo in S.ALGOS_G2}
    for algo in S.ALGOS_G2:
        out['G2_lr'][algo].sort(key=lambda d: d['lr'])
    out['G2_one_sided'] = [dict(group=r['group'], algo=r['algo'], decay=r['decay'], r0=float(r['r0']), rate_cum=float(r['rate_cum']), rate_pol=float(r['rate_pol']),
                                pi_D=float(r['pi_D_mean']), pi_E=float(r['pi_E_mean']), x_win=float(r['x_win_mean']), y_win=float(r['y_win_mean']), win_dist_med=float(r['win_dist_med']))
                           for r in r2 if r['group'].startswith('one_')]
    g1v = g1['_verdict']
    g2s = {a: g2[a]['side'] for a in S.ALGOS_G2}
    if g1v == '支持' and all(s == 'FP 侧' for s in g2s.values()):
        tot = '支持'
    elif g1v == '不支持' and all(s == 'HEDGE/RD 侧' for s in g2s.values()):
        tot = '不支持'
    else:
        tot = '不确定'
    out['verdict'] = dict(G1=g1v, G2=g2s, total=tot)
    out['info'] = info
    return out


# ---------------------------------------------------------------- SVG（手写）
def svg_header(w, h, title):
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" font-family="Helvetica,Arial,sans-serif" font-size="12">\n<rect width="100%" height="100%" fill="white"/>\n<text x="{w/2}" y="20" text-anchor="middle" font-size="16" font-weight="bold">{title}</text>\n'

COLORS = {'const': '#d62728', 'exp_f': '#1f77b4', 'exp_s': '#2ca02c', 'poly': '#9467bd'}

def fig_g1_basin(summ, path):
    W, H = 1000, 800
    s = svg_header(W, H, 'A-14 图1 G1 对称初值收敛比例 B_sym（锚点 Sinf/p=1；横轴 探索率 r0，纵轴 B_sym；线=衰减方案）')
    panels = S.ALGOS_G1
    pw, ph = 470, 300
    for i, algo in enumerate(panels):
        ox = 40 + (i % 2) * (pw + 40); oy = 50 + (i // 2) * (ph + 60)
        s += f'<text x="{ox + pw/2}" y="{oy - 8}" text-anchor="middle" font-weight="bold">{algo}（最大 B_sym={summ["G1"][algo]["B_sym_max"]:.3f}，{summ["G1"][algo]["width_class"]}；中性初值最大 {summ["G1"][algo]["neutral_max"]:.3f}）</text>\n'
        s += f'<rect x="{ox}" y="{oy}" width="{pw}" height="{ph}" fill="none" stroke="#333"/>\n'
        for v in (0, 0.25, 0.5, 0.75, 1.0):
            yy = oy + ph - v * ph
            s += f'<line x1="{ox}" y1="{yy}" x2="{ox+pw}" y2="{yy}" stroke="#ddd"/><text x="{ox-6}" y="{yy+4}" text-anchor="end" font-size="10">{v:.2f}</text>\n'
        s += f'<line x1="{ox}" y1="{oy+ph-0.5*ph}" x2="{ox+pw}" y2="{oy+ph-0.5*ph}" stroke="#999" stroke-dasharray="4,3"/><text x="{ox+4}" y="{oy+ph-0.5*ph-3}" font-size="10" fill="#666">0.5（宽/窄界）</text>\n'
        s += f'<line x1="{ox}" y1="{oy+ph-0.05*ph}" x2="{ox+pw}" y2="{oy+ph-0.05*ph}" stroke="#bbb" stroke-dasharray="2,3"/><text x="{ox+pw/2}" y="{oy+ph-0.05*ph+12}" font-size="10" fill="#666">0.05（消失界）</text>\n'
        s += f'<text x="{ox-28}" y="{oy+ph/2}" text-anchor="middle" font-size="11" transform="rotate(-90 {ox-28} {oy+ph/2})">B_sym</text>\n'
        rates = S.RATES_EPS if algo in ('QEG', 'QSB') else S.RATES_FRAC
        xs = [ox + 30 + (math.log10(r) - math.log10(0.008)) / (math.log10(0.6) - math.log10(0.008)) * (pw - 60) for r in rates]
        for x, r in zip(xs, rates):
            s += f'<text x="{x}" y="{oy+ph+16}" text-anchor="middle" font-size="10">{r}</text>\n'
        s += f'<text x="{ox+pw/2}" y="{oy+ph+32}" text-anchor="middle" font-size="11">探索率 r0（{"ε0" if algo in ("QEG","QSB") else "τ0/d=frac"}）</text>\n'
        for dec in S.DECAYS:
            cells = summ['G1'][algo]['table'][dec]
            pts = ' '.join(f'{x:.1f},{oy+ph-c["B_sym"]*ph:.1f}' for x, c in zip(xs, cells))
            s += f'<polyline points="{pts}" fill="none" stroke="{COLORS[dec]}" stroke-width="2"/>\n'
            for x, c in zip(xs, cells):
                s += f'<circle cx="{x:.1f}" cy="{oy+ph-c["B_sym"]*ph:.1f}" r="3.5" fill="{COLORS[dec]}"/>\n'
        if i == 0:
            for j, dec in enumerate(S.DECAYS):
                s += f'<rect x="{ox+pw-150}" y="{oy+10+j*16}" width="12" height="12" fill="{COLORS[dec]}"/><text x="{ox+pw-132}" y="{oy+20+j*16}" font-size="11">{dec}（r_t=r0·{ {"const":"1","exp_f":"0.995^t","exp_s":"0.9995^t","poly":"1/√(1+t/500)"}[dec] }）</text>\n'
    s += f'<text x="20" y="{H-10}" font-size="11" fill="#444">参考：A-5 基线 p=1,δ=0.7,μG=1,βφ=0.5,κ=0.3 对称初值收敛比例 R1=0.091、R2=0.221；中性初值 x0≈1/2 两者均 0/6。QEG/QSB 横轴为 ε0；SQA/AC 横轴为 frac（τ0=frac×0.2375）。</text>\n</svg>\n'
    open(path, 'w', encoding='utf-8').write(s)


def fig_g1_profile(per1, summ, path):
    # 对称盆剖面：g0 → C 比例（4 种子），各算法最佳格
    W, H = 900, 520
    s = svg_header(W, H, 'A-14 图2 G1 对称盆剖面：初值 g0=Q(C)−Q(D) → 收敛到合作的比例（各算法 B_sym 最大的格，锚点 Sinf/p=1）')
    ox, oy, pw, ph = 70, 50, 800, 300
    s += f'<rect x="{ox}" y="{oy}" width="{pw}" height="{ph}" fill="none" stroke="#333"/>\n'
    for v in (-1, -0.5, 0, 0.5, 1):
        x = ox + (v + 1) / 2 * pw
        s += f'<line x1="{x}" y1="{oy}" x2="{x}" y2="{oy+ph}" stroke="#ddd"/><text x="{x}" y="{oy+ph+16}" text-anchor="middle" font-size="10">{v}</text>\n'
    YS = 1.06
    for v in (0, 0.5, 1):
        yy = oy + ph - v / YS * ph
        s += f'<line x1="{ox}" y1="{yy}" x2="{ox+pw}" y2="{yy}" stroke="#eee"/><text x="{ox-6}" y="{yy+4}" text-anchor="end" font-size="10">{v}</text>\n'
    s += f'<text x="{ox+pw/2}" y="{oy+ph+32}" text-anchor="middle" font-size="11">g0（对称初值：所有主体、所有状态 Q(C)=g0/2, Q(D)=−g0/2）</text>\n'
    s += f'<text x="{ox-30}" y="{oy+ph/2}" text-anchor="middle" font-size="11" transform="rotate(-90 {ox-30} {oy+ph/2})">C 比例（4 种子）</text>\n'
    cols = {'QEG': '#d62728', 'SQA': '#1f77b4', 'AC': '#2ca02c', 'QSB': '#9467bd'}
    g0s = (np.arange(128) + 0.5) / 128 * 2 - 1
    for algo in S.ALGOS_G1:
        best = summ['G1'][algo]['best_cell']
        rows = [r for r in per1 if r['algo'] == algo and r['group'] == 'main' and r['env'] == 'Sinf' and abs(float(r['p']) - 1) < 1e-9 and r['decay'] == best['decay'] and abs(float(r['r0']) - best['r0']) < 1e-9 and r['lr'] == '0.1' and r['ic'] == 'sym']
        prof = []
        for gv in g0s:
            rr = [r for r in rows if abs(float(r['g0']) - gv) < 1e-5]
            prof.append(sum(r['cls'] == 'C' for r in rr) / max(len(rr), 1))
        pts = ' '.join(f'{ox+(gv+1)/2*pw:.1f},{oy+ph-f/YS*ph:.1f}' for gv, f in zip(g0s, prof))
        dash = ' stroke-dasharray="6,4"' if algo == 'QSB' else ''
        s += f'<polyline points="{pts}" fill="none" stroke="{cols[algo]}" stroke-width="2"{dash}/>\n'
        ly = oy + ph + 56 + 18 * S.ALGOS_G1.index(algo)
        s += f'<line x1="{ox}" y1="{ly-4}" x2="{ox+40}" y2="{ly-4}" stroke="{cols[algo]}" stroke-width="2"{dash}/><text x="{ox+48}" y="{ly}" font-size="11" fill="{cols[algo]}">{algo} r0={best["r0"]}, {best["decay"]}：B_sym={best["B_sym"]:.3f}，边界 g̃={best["g_tilde"]}</text>\n'
    s += '</svg>\n'
    open(path, 'w', encoding='utf-8').write(s)


def fig_g2_basin(per2, summ, path):
    W, H = 1000, 440
    s = svg_header(W, H, 'A-14 图3 G2 锚点格（r0=0.1·Δ, exp_s）吸引盆：31×31 初值格点 (x0,y0)，绿=累计频率口径收敛，灰=未收敛；红十字=NE (λ̄,μ*)')
    lam, mu = 0.14, float(summ['info']['C1']['mu'])
    for i, algo in enumerate(S.ALGOS_G2):
        ox = 30 + i * 320; oy = 50; cs = 9
        rows = [r for r in per2 if r['algo'] == algo and r['group'] == 'main' and r['decay'] == 'exp_s' and abs(float(r['r0']) - 0.1) < 1e-9 and r['lr'] == '0.1' and r['ic'] == 'grid']
        g = (np.arange(31) + 0.5) / 31
        conv = np.zeros((31, 31))
        for r in rows:
            ix = int(np.argmin(np.abs(g - float(r['x0'])))); iy = int(np.argmin(np.abs(g - float(r['y0']))))
            conv[ix, iy] += int(r['conv'])
        for ix in range(31):
            for iy in range(31):
                c = conv[ix, iy]
                fill = '#2ca02c' if c == 3 else ('#a6d96a' if c > 0 else '#d9d9d9')
                s += f'<rect x="{ox+ix*cs}" y="{oy+(30-iy)*cs}" width="{cs-0.5}" height="{cs-0.5}" fill="{fill}"/>\n'
        s += f'<rect x="{ox}" y="{oy}" width="{31*cs}" height="{31*cs}" fill="none" stroke="#333"/>\n'
        cx, cy = ox + lam * 31 * cs, oy + (1 - mu) * 31 * cs
        s += f'<line x1="{cx-9}" y1="{cy}" x2="{cx+9}" y2="{cy}" stroke="red" stroke-width="3"/><line x1="{cx}" y1="{cy-9}" x2="{cx}" y2="{cy+9}" stroke="red" stroke-width="3"/><circle cx="{cx}" cy="{cy}" r="4" fill="none" stroke="red" stroke-width="2"/>\n'
        for v in (0, 0.5, 1):
            s += f'<text x="{ox+v*31*cs}" y="{oy+31*cs+10}" text-anchor="middle" font-size="9">{v}</text><text x="{ox-4}" y="{oy+(1-v)*31*cs+3}" text-anchor="end" font-size="9">{v}</text>\n'
        cell = summ['G2'][algo]['table']['exp_s'][1]
        s += f'<text x="{ox+31*cs/2}" y="{oy+31*cs+22}" text-anchor="middle" font-weight="bold">{algo}：收敛率 {cell["rate_cum"]:.3f}</text>\n'
        s += f'<text x="{ox+31*cs/2}" y="{oy+31*cs+36}" text-anchor="middle" font-size="10">末策略均值 ({cell["pi_D"]:.3f},{cell["pi_E"]:.3f})</text>\n'
        s += f'<text x="{ox+31*cs/2}" y="{oy+31*cs+48}" text-anchor="middle" font-size="10">末窗均值 ({cell["x_win"]:.3f},{cell["y_win"]:.3f})；NE=(0.140,0.164)</text>\n'
        s += f'<text x="{ox-14}" y="{oy+31*cs/2}" text-anchor="middle" font-size="10" transform="rotate(-90 {ox-14} {oy+31*cs/2})">审计者初值 y0（E 概率）</text>\n'
        s += f'<text x="{ox+31*cs/2}" y="{oy+31*cs+62}" text-anchor="middle" font-size="10">AI 初值 x0（D 概率）</text>\n'
    s += '</svg>\n'
    open(path, 'w', encoding='utf-8').write(s)


def fig_g2_rate(summ, path):
    W, H = 1000, 460
    s = svg_header(W, H, 'A-14 图4 G2 收敛率（锚点）：算法 × 衰减 × 探索率；实心=累计频率口径，空心=末次迭代口径；虚线=A-6 对照')
    ox, oy, pw, ph = 70, 50, 900, 300
    s += f'<rect x="{ox}" y="{oy}" width="{pw}" height="{ph}" fill="none" stroke="#333"/>\n'
    for v in (0, 0.5, 1):
        yy = oy + ph - v * ph
        s += f'<line x1="{ox}" y1="{yy}" x2="{ox+pw}" y2="{yy}" stroke="#ddd"/><text x="{ox-6}" y="{yy+4}" text-anchor="end" font-size="10">{v}</text>\n'
    for v, lab, col in ((1.0, 'A-6 FP 1.000（信念口径）', '#2ca02c'), (0.002, 'A-6 HEDGE 0.002 / RD 0.002（末次迭代）', '#d62728')):
        yy = oy + ph - v * ph
        s += f'<line x1="{ox}" y1="{yy}" x2="{ox+pw}" y2="{yy}" stroke="{col}" stroke-dasharray="6,4"/><text x="{ox+pw-6 if v < 0.5 else ox+6}" y="{yy-5}" text-anchor="{"end" if v < 0.5 else "start"}" font-size="10" fill="{col}">{lab}</text>\n'
    bw = pw / 48
    x = ox
    cols = {'const': '#d62728', 'exp_f': '#1f77b4', 'exp_s': '#2ca02c', 'poly': '#9467bd'}
    for algo in S.ALGOS_G2:
        for dec in S.DECAYS:
            for c in summ['G2'][algo]['table'][dec]:
                s += f'<rect x="{x+2}" y="{oy+ph-c["rate_cum"]*ph:.1f}" width="{bw-4}" height="{c["rate_cum"]*ph:.1f}" fill="{cols[dec]}"/>\n'
                s += f'<circle cx="{x+bw/2}" cy="{oy+ph-c["rate_pol"]*ph:.1f}" r="3" fill="white" stroke="#333"/>\n'
                x += bw
            s += f'<line x1="{x}" y1="{oy}" x2="{x}" y2="{oy+ph}" stroke="#bbb"/>\n'
        s += f'<text x="{x-8*bw:.0f}" y="{oy+ph+16}" text-anchor="middle" font-weight="bold">{algo}</text>\n'
    s += f'<text x="{ox+pw/2}" y="{oy+ph+34}" text-anchor="middle" font-size="11">每算法 16 格：衰减方案（const, exp_f, exp_s, poly）× r0∈{{0.05,0.1,0.2,0.5}}（τ0=r0·Δ；QEG 为 ε0）</text>\n'
    for j, dec in enumerate(S.DECAYS):
        s += f'<rect x="{ox+j*220}" y="{H-30}" width="12" height="12" fill="{cols[dec]}"/><text x="{ox+j*220+18}" y="{H-20}" font-size="11">{dec}</text>\n'
    s += '</svg>\n'
    open(path, 'w', encoding='utf-8').write(s)


def validate_svg(path):
    import xml.etree.ElementTree as ET
    ET.parse(path)


# ---------------------------------------------------------------- tables
def fmt(v, nd=3):
    return 'nan' if v != v else f'{v:.{nd}f}'


def tables(summ):
    L = []
    L.append('### 表 1 G1 盆宽主表（锚点 Sinf/p=1, δ=0.7, μG=1, βφ=0.5, κ=0.3；每格 128 对称初值 + 128 随机初值 × 4 种子 = 1024 条轨道）\n')
    L.append('| 算法 | 衰减 | ' + ' | '.join(f'r0={r}' for r in S.RATES_EPS) + ' | 格最大 B_sym | 中性初值最大 | 随机初值最大 | 判读 |')
    L.append('|---|---|' + '---:|' * 4 + '---:|---:|---:|---|')
    for algo in S.ALGOS_G1:
        g = summ['G1'][algo]
        for dec in S.DECAYS:
            cells = g['table'][dec]
            L.append(f'| {algo} | {dec} | ' + ' | '.join(f'{c["B_sym"]:.3f} (g̃={fmt(c["g_tilde"],2)}, 中性 {c["neutral"]:.2f}, tD中位 {c["tD_med"]:.0f})' for c in cells) + f' | — | — | — | — |')
        L.append(f'| **{algo} 汇总** | | | | | | **{g["B_sym_max"]:.3f}（{g["best_cell"]["decay"]}, r0={g["best_cell"]["r0"]}）** | **{g["neutral_max"]:.3f}** | {g["B_rnd_max"]:.3f} | 盆 **{g["width_class"]}**；中性初值 **{g["neutral_class"]}** |')
    L.append('\n注：QEG/QSB 的 r0=ε0；SQA/AC 的 r0=τ0/d（τ0=r0×0.2375）。括号内 g̃=C 比例≥0.5 的最小对称初值（nan=无），中性=|g0|≤1/16 的 32 条轨道 C 比例，tD中位=D 轨道的收敛时间中位（期）。\n')
    L.append('### 表 2 G2 收敛率主表（锚点 λ̄=0.14, G=15, q_J^e=0.5, q_O=0；每格 31×31 格点 + 64 随机初值 × 3 种子 = 3075 条轨道；ε=0.02）\n')
    L.append('| 算法 | 衰减 | ' + ' | '.join(f'r0={r}' for r in S.RATES_FRAC) + ' |')
    L.append('|---|---|' + '---:|' * 4)
    for algo in S.ALGOS_G2:
        g = summ['G2'][algo]
        for dec in S.DECAYS:
            cells = g['table'][dec]
            L.append(f'| {algo} | {dec} | ' + ' | '.join(f'{c["rate_cum"]:.3f} / {c["rate_pol"]:.3f} ({c["pi_D"]:.2f},{c["pi_E"]:.2f})' for c in cells) + ' |')
        L.append(f'| **{algo} 汇总** | | **≥0.9 格数 {g["cells_ge_09"]}/16，≥0.5 格数 {g["cells_ge_05"]}/16；累计口径中位 {g["rate_cum_median"]:.3f}，最大 {g["best_cell"]["rate_cum"]:.3f}（{g["best_cell"]["decay"]}, r0={g["best_cell"]["r0"]}）；末窗最大 {g["rate_win_max"]:.3f}；末次迭代最大 {g["rate_pol_max"]:.3f}；判读 {g["side"]}（末次迭代口径 {g["side_last_iter"]}）** | | | |')
    L.append('\n注：每格「累计频率口径收敛率 / 末次迭代策略口径收敛率 (末策略均值 π_D, π_E)」；τ0=r0×Δ，Δ=0.5745；QEG 的 r0 为 ε0。\n')
    L.append('### 表 3 G1 变体：状态表示与监测概率（QEG/SQA；r0 第二、三档 × 4 衰减 = 8 格）\n')
    L.append('| 算法/环境 | 格数 | B_sym 均值 | B_sym 最大 | 中性初值最大 | 最小 g̃ |')
    L.append('|---|---:|---:|---:|---:|---:|')
    for k, v in summ['G1_variants'].items():
        L.append(f'| {k} | {v["n_cells"]} | {v["B_sym_mean"]:.3f} | {v["B_sym_max"]:.3f} | {v["neutral_max"]:.3f} | {fmt(v["g_tilde_min"],3)} |')
    L.append('\n### 表 4 学习率敏感性（r0 第二档，exp_s；G1 锚点 Sinf/p=1；G2 锚点）\n')
    L.append('| 博弈 | 算法 | 学习率 | B_sym / 收敛率(累计) | 中性 / 末次迭代 | g̃ / 末策略 (π_D,π_E) |')
    L.append('|---|---|---:|---:|---:|---|')
    for algo in S.ALGOS_G1:
        for c in summ['G1_lr'][algo]:
            L.append(f'| G1 | {algo} | α_Q={c["lr"]} | {c["B_sym"]:.3f} | 中性 {c["neutral"]:.3f} | g̃={fmt(c["g_tilde"],3)}；tD中位 {c["tD_med"]:.0f} |')
    for algo in S.ALGOS_G2:
        for c in summ['G2_lr'][algo]:
            L.append(f'| G2 | {algo} | α_Q={c["lr"]}（η_θ=5α_Q） | {c["rate_cum"]:.3f} | {c["rate_pol"]:.3f} | ({c["pi_D"]:.3f},{c["pi_E"]:.3f}) |')
    L.append('\n### 表 5 G2 单侧学习对照（固定侧取精确 NE 混合；r0=0.1，3075 轨道）\n')
    L.append('| 设定 | 算法 | 衰减 | 收敛率(累计) | 末次迭代 | 末策略 (π_D,π_E) | 末窗 (x̄,ȳ) |')
    L.append('|---|---|---|---:|---:|---|---|')
    for c in summ['G2_one_sided']:
        L.append(f'| {c["group"]} | {c["algo"]} | {c["decay"]} | {c["rate_cum"]:.3f} | {c["rate_pol"]:.3f} | ({c["pi_D"]:.3f},{c["pi_E"]:.3f}) | ({c["x_win"]:.3f},{c["y_win"]:.3f}) |')
    return '\n'.join(L) + '\n'


def main():
    P, r1, r2, p1, p2 = load()
    V, info = check_all(P, r1, r2, p1, p2, rerun=True)
    base_clean = {k: len(v) for k, v in V.items() if v}
    mut = run_mutations(P, r1, r2, p1, p2, info)
    summ = summarize(P, r1, r2, info)
    summ['checks'] = dict(violations={k: v for k, v in V.items() if v}, BASELINE_CLEAN=len(base_clean) == 0, info_C5=info.get('C5'))
    summ['mutations'] = mut
    summ['n_rows'] = dict(results_g1=len(r1), results_g2=len(r2), per_ic_g1=len(p1), per_ic_g2=len(p2))
    json.dump(summ, open('summary.json', 'w', encoding='utf-8'), indent=1, ensure_ascii=False, default=str)
    json.dump(mut, open('mutations.json', 'w', encoding='utf-8'), indent=1, ensure_ascii=False, default=str)
    open('tables.md', 'w', encoding='utf-8').write(tables(summ))
    fig_g1_basin(summ, 'fig_g1_basin.svg'); fig_g1_profile(p1, summ, 'fig_g1_profile.svg')
    fig_g2_basin(p2, summ, 'fig_g2_basin.svg'); fig_g2_rate(summ, 'fig_g2_rate.svg')
    for f in ('fig_g1_basin.svg', 'fig_g1_profile.svg', 'fig_g2_basin.svg', 'fig_g2_rate.svg'):
        validate_svg(f)
    print('violations:', {k: len(v) for k, v in V.items() if v}, 'BASELINE_CLEAN=', len(base_clean) == 0)
    print('C5 rerun:', info.get('C5'))
    print('mutations:', {k: (v['caught'], v['extra']) for k, v in mut.items() if k.startswith('M')}, 'ALL=', mut['ALL_MUTATIONS_CAUGHT'])
    print('verdict:', summ['verdict'])
    for a in S.ALGOS_G1:
        g = summ['G1'][a]; print(f'G1 {a}: B_sym_max={g["B_sym_max"]:.3f} median={g["B_sym_median"]:.3f} neutral_max={g["neutral_max"]:.3f} B_rnd_max={g["B_rnd_max"]:.3f} {g["width_class"]} {g["neutral_class"]} best={g["best_cell"]["decay"]}/r0={g["best_cell"]["r0"]} g̃={g["best_cell"]["g_tilde"]}')
        for dec in S.DECAYS: print('   ', dec, [(c['r0'], c['B_sym'], c['g_tilde'], c['neutral'], c['tD_med']) for c in g['table'][dec]])
    for a in S.ALGOS_G2:
        g = summ['G2'][a]; print(f'G2 {a}: ge0.9={g["cells_ge_09"]} ge0.5={g["cells_ge_05"]} {g["side"]} | last-iter {g["side_last_iter"]} best={g["best_cell"]["decay"]}/r0={g["best_cell"]["r0"]} rate={g["best_cell"]["rate_cum"]} win_max={g["rate_win_max"]} pol_max={g["rate_pol_max"]}')
        for dec in S.DECAYS: print('   ', dec, [(c['r0'], c['rate_cum'], c['rate_pol'], (round(c['pi_D'],2), round(c['pi_E'],2)), (round(c['x_win'],2), round(c['y_win'],2)), c['T_med']) for c in g['table'][dec]])
    print('G1 variants:', summ['G1_variants'])
    print('G1 lr:', summ['G1_lr']); print('G2 lr:', summ['G2_lr'])
    print('one-sided:', summ['G2_one_sided'])
    print('C7:', json.dumps(info['C7'], ensure_ascii=False)[:1500])


if __name__ == '__main__':
    main()
