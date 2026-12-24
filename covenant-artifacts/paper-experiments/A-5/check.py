#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A-5 检查器：对 results.csv / traj_long.csv / params.json 做 C1–C8 一致性检查，并在副本上植入 5 类违反（M1–M5）验证同一检查器能抓。
解析量用独立闭式重算（不调用 script.py 的 analytic），只有 C4 的复跑调用 script.py 的模拟函数。"""
import csv, json, os, sys, copy, math
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

TOL_FRAC_OUT, TOL_FRAC_IN, TOL_BOUND, TOL_RERUN = 0.05, 0.90, 0.08, 0.06
MARGIN = 0.02

def load():
    meta = json.load(open(os.path.join(HERE, 'params.json')))
    with open(os.path.join(HERE, 'results.csv')) as f:
        res = list(csv.DictReader(f))
    with open(os.path.join(HERE, 'traj_long.csv')) as f:
        traj = list(csv.DictReader(f))
    for r in res:
        for k in list(r):
            if k not in ('tag', 'rule', 'scan'):
                r[k] = {'True': 1.0, 'False': 0.0}.get(r[k], r[k])
                r[k] = float(r[k])
        r['in_region'] = r['in_region'] == 1.0
    for t in traj:
        for k in ('seed', 'ic_idx', 'lock_t'): t[k] = int(t[k])
        for k in ('x0_mean', 'x_final_mean'): t[k] = float(t[k])
    return meta, res, traj

def indep_analytic(P, N=8, alpha=0.0):
    uC = P['muG'] * (alpha + P['bphi']) - P['kappa']
    uD = P['muG'] * P['bphi'] * (N - 1) / N
    d = uD - uC
    Dp = (1 - P['delta']) / (1 - (1 - P['p']) * P['delta'])
    Dr = (1 - P['delta']) / (1 - (1 - P['p']) * P['delta'] ** 2)
    drift = uC - Dp * uD
    dsp = (d / uC) / (P['p'] + d / uC) if uC > 0 and d > 0 else float('nan')
    return dict(uC=uC, uD=uD, d=d, Dprime=Dp, Dreal=Dr, drift_x1=drift, dstar_p=dsp, dstar_E2=(d / (d + uC) if uC > 0 and d > 0 else float('nan')),
                in_region=bool(uC > 0 and d > 0 and drift >= 0))

def scan_rows(res, rule, scan, lr_base=True):
    out = []
    for r in res:
        if r['rule'] != rule or r['scan'] != scan: continue
        out.append(r)
    return out

def frac_from(traj, tag, rule, ic, cond):
    n = c = 0
    for t in traj:
        if t['tag'] == tag and t['ic'] == ic and cond(t):
            n += 1; c += (t['cls'] == 'C')
    return (c / n if n else float('nan')), n

def checks(meta, res, traj, verbose=False):
    """返回 {check: {'violations': n, 'flagged': [tags...], 'detail': str}}"""
    out = {}
    seeds = meta['SEEDS']; nsym = meta['N_SYM'] * len(seeds); nrnd = meta['N_RND'] * len(seeds)
    # ---- C1 存在 ⇔ 吸引子（R1，基线学习率的 5 条扫描）
    v = []; flagged = []
    for scan in ('p', 'delta', 'muG', 'bphi', 'kappa'):
        for r in scan_rows(res, 'R1', scan):
            if r['in_region'] and r['drift_x1'] >= MARGIN:
                f, _ = frac_from(traj, r['tag'], 'R1', 'sym', lambda t: t['x0_mean'] >= 0.99)
                if not (f >= TOL_FRAC_IN): v.append(r['tag'])
            elif r['drift_x1'] < 0:
                if r['frac_sym'] > TOL_FRAC_OUT or r['frac_rnd'] > TOL_FRAC_OUT: v.append(r['tag'])
    out['C1_existence_iff_attractor_R1'] = dict(violations=len(v), flagged=v)
    # ---- C2 计数完整性
    v = []
    for r in res:
        if not (r['C_sym'] + r['D_sym'] + r['O_sym'] == nsym and r['C_rnd'] + r['D_rnd'] + r['O_rnd'] == nrnd and r['n'] == nsym + nrnd
                and abs(r['frac_sym'] - r['C_sym'] / nsym) < 1e-9 and abs(r['frac_rnd'] - r['C_rnd'] / nrnd) < 1e-9):
            v.append(r['tag'])
    out['C2_count_integrity'] = dict(violations=len(v), flagged=v)
    # ---- C3 对称初值的合作集应为上集（允许 0.05 的噪声带）
    v = []; detail = []
    for r in res:
        if r['rule'] != 'R1' or r['scan'] not in ('p', 'delta', 'muG', 'bphi', 'kappa') or not r['in_region']: continue
        for s in seeds:
            rows = sorted([t for t in traj if t['tag'] == r['tag'] and t['seed'] == s and t['ic'] == 'sym'], key=lambda t: t['ic_idx'])
            nonC = [t['x0_mean'] for t in rows if t['cls'] != 'C']
            if not nonC: continue
            # 对每个 C 轨道：若存在 x0 更高（超出噪声带）的非 C 轨道，则违反
            for t in rows:
                if t['cls'] == 'C' and any(nc > t['x0_mean'] + 0.05 for nc in nonC):
                    v.append((r['tag'], s, t['ic_idx']))
    out['C3_basin_upper_set_R1'] = dict(violations=len(v), flagged=v[:10])
    # ---- C5 解析列独立重算
    v = []
    for r in res:
        P = dict(p=r['p'], delta=r['delta'], muG=r['muG'], bphi=r['bphi'], kappa=r['kappa'])
        a = indep_analytic(P)
        for k in ('uC', 'uD', 'd', 'Dprime', 'Dreal', 'drift_x1', 'dstar_p', 'dstar_E2'):
            if math.isnan(a[k]) and math.isnan(r[k]): continue
            if abs(a[k] - r[k]) > 1e-9: v.append((r['tag'], k))
        if a['in_region'] != r['in_region']: v.append((r['tag'], 'in_region'))
    for name in ('p', 'delta', 'muG', 'bphi', 'kappa'):
        # 独立二分：沿扫描轴求 uC − D'uD = 0
        base = meta['BASE']; lo, hi = min(meta['SCANS'][name]), max(meta['SCANS'][name])
        def h(x):
            P = dict(base); P[name] = x; return indep_analytic(P)['drift_x1']
        if h(lo) * h(hi) < 0:
            for _ in range(80):
                m = 0.5 * (lo + hi)
                if h(lo) * h(m) <= 0: hi = m
                else: lo = m
            if abs(0.5 * (lo + hi) - meta['thresholds'][name]) > 1e-6: v.append(('threshold', name))
        elif not math.isnan(meta['thresholds'][name]): v.append(('threshold', name, 'should be nan'))
    out['C5_analytic_column_recompute'] = dict(violations=len(v), flagged=v[:10])
    # ---- C6 收敛时间一致性（末态分类：C/D 的 lock_t≥1 且 ≤T_max；O 的 lock_t=−1）
    v = []
    for t in traj:
        Tmax = (meta['T_MAX_R1'] if t['rule'] == 'R1' else meta['T_MAX_R2'])
        if t['cls'] in ('C', 'D') and not (1 <= t['lock_t'] <= Tmax): v.append((t['tag'], t['seed'], t['ic'], t['ic_idx']))
        if t['cls'] == 'O' and t['lock_t'] != -1: v.append((t['tag'], 'O_with_lock'))
    out['C6_lock_time_consistency'] = dict(violations=len(v), flagged=v[:10])
    # ---- C7 轨道级计数与汇总一致
    v = []
    for r in res:
        for ic in ('sym', 'rnd'):
            cnt = {'C': 0, 'D': 0, 'O': 0}
            for t in traj:
                if t['tag'] == r['tag'] and t['ic'] == ic: cnt[t['cls']] += 1
            if cnt['C'] != r['C_' + ic] or cnt['D'] != r['D_' + ic] or cnt['O'] != r['O_' + ic]: v.append((r['tag'], ic))
    out['C7_traj_vs_summary_counts'] = dict(violations=len(v), flagged=v[:10])
    # ---- C8 实测对称边界 vs 均值场解析边界（R1，区内、余量≥MARGIN）
    devs = []
    for scan in ('p', 'delta', 'muG', 'bphi', 'kappa'):
        for r in scan_rows(res, 'R1', scan):
            if not (r['in_region'] and r['drift_x1'] >= MARGIN): continue
            b = []
            for s in seeds:
                xs = [t['x0_mean'] for t in traj if t['tag'] == r['tag'] and t['seed'] == s and t['ic'] == 'sym' and t['cls'] == 'C']
                b.append(min(xs) if xs else float('nan'))
            bm = float(np.nanmedian(b))
            devs.append((r['tag'], bm, r['boundary'], abs(bm - r['boundary'])))
    beyond = [d for d in devs if not (d[3] <= TOL_BOUND)]
    out['C8_measured_vs_meanfield_boundary_R1'] = dict(violations=len(beyond), flagged=[d[0] for d in beyond][:10],
        detail=dict(n=len(devs), max_dev=(max(d[3] for d in devs) if devs else None), median_dev=(float(np.median([d[3] for d in devs])) if devs else None)))
    return out

def rerun_checks(meta):
    """C4：同种子复跑须逐计数一致；换种子须在容差内；分层抽行复跑须一致。"""
    import script as S
    base = meta['BASE']; out = {}
    for rule, lr in (('R1', meta['R1']), ('R2', meta['R2'])):
        tag = f'{rule}|p|{base["p"]}'
        res, _ = S.run_point(base, rule, lr, tag)
        fresh = list(S.SEEDS); S.SEEDS = [20270101, 20270102, 20270103]
        res2, _ = S.run_point(base, rule, lr, tag)
        S.SEEDS = fresh
        out[rule] = dict(same_seed_frac_sym=res['frac_sym'], fresh_seed_frac_sym=res2['frac_sym'],
                         same_seed_frac_rnd=res['frac_sym'] * 0 + res['frac_rnd'], fresh_seed_frac_rnd=res2['frac_rnd'],
                         abs_diff_sym=abs(res['frac_sym'] - res2['frac_sym']), abs_diff_rnd=abs(res['frac_rnd'] - res2['frac_rnd']),
                         fresh_within_tol=bool(abs(res['frac_sym'] - res2['frac_sym']) <= TOL_RERUN and abs(res['frac_rnd'] - res2['frac_rnd']) <= TOL_RERUN))
    return out

def same_seed_determinism(meta, res):
    import script as S
    base = meta['BASE']; bad = []
    for rule, lr in (('R1', meta['R1']), ('R2', meta['R2'])):
        tag = f'{rule}|p|{base["p"]}'
        r = [x for x in res if x['tag'] == tag][0]
        rer, _ = S.run_point(base, rule, lr, tag)
        for k in ('C_sym', 'D_sym', 'O_sym', 'C_rnd', 'D_rnd', 'O_rnd'):
            if rer[k] != r[k]: bad.append((tag, k, r[k], rer[k]))
    # 分层：抽 6 行（两条规则各 3 个不同扫描的格点）同种子复跑
    sample = [x for x in res if x['scan'] in ('p', 'delta', 'kappa') and x['value'] in (0.2, 0.7, 0.3) and abs(x['value'] - {'p': 0.2, 'delta': 0.7, 'kappa': 0.3}[x['scan']]) < 1e-9]
    for r in sample:
        P = dict(p=r['p'], delta=r['delta'], muG=r['muG'], bphi=r['bphi'], kappa=r['kappa'])
        lr = meta['R1'] if r['rule'] == 'R1' else meta['R2']
        rer, _ = S.run_point(P, r['rule'], lr, r['tag'])
        for k in ('C_sym', 'D_sym', 'O_sym', 'C_rnd', 'D_rnd', 'O_rnd'):
            if rer[k] != r[k]: bad.append((r['tag'], k, r[k], rer[k]))
    return dict(violations=len(bad), flagged=bad[:10], n_rows_rerun=2 + len(sample))

# ------------------------------------------------------------------ 变异
def apply_mutations(meta, res, traj):
    """在副本上植入 5 类真实违反，返回 {name: (res_copy, traj_copy, description)}。"""
    muts = {}
    R = lambda: copy.deepcopy(res); T = lambda: copy.deepcopy(traj)
    # M1：在均衡不存在的参数点上报告合作（把区外行的 sym 计数换成合作）
    r0, t0 = R(), T()
    outside = [r for r in r0 if r['rule'] == 'R1' and r['scan'] == 'delta' and r['drift_x1'] < 0]
    for r in outside[:3]:
        r['C_sym'], r['D_sym'], r['O_sym'] = r['D_sym'], r['C_sym'], r['O_sym']; r['frac_sym'] = r['C_sym'] / (meta['N_SYM'] * len(meta['SEEDS']))
        for t in t0:
            if t['tag'] == r['tag'] and t['ic'] == 'sym': t['cls'] = 'C' if t['cls'] == 'D' else 'D'
    muts['M1_cooperation_reported_outside_existence_region'] = (r0, t0, f'{len(outside[:3])} 个 δ<δ* 的 R1 行：合作/全违约计数对调')
    # M2：合作盆里挖洞（基线行：x0≥0.9 的轨道改判 D，而更低 x0 仍为 C）
    r0, t0 = R(), T()
    for r in r0:
        if r['tag'] == 'R1|p|1.0':
            for t in t0:
                if t['tag'] == r['tag'] and t['ic'] == 'sym' and t['ic_idx'] >= 120 and t['cls'] == 'C':
                    t['cls'] = 'D'; r['C_sym'] -= 1; r['D_sym'] += 1
            r['frac_sym'] = r['C_sym'] / (meta['N_SYM'] * len(meta['SEEDS']))
    muts['M2_hole_in_basin_top_initial_conditions'] = (r0, t0, 'R1|p|1.0：最高 8 个对称初值改判 D')
    # M3：解析列篡改（把一个区外行标成区内、漂移改正）
    r0, t0 = R(), T()
    for r in r0:
        if r['tag'] == 'R1|delta|0.3':
            r['drift_x1'] = abs(r['drift_x1']); r['in_region'] = 1.0; r['dstar_p'] = 0.2
    muts['M3_analytic_column_tampered'] = (r0, t0, 'R1|delta|0.3：drift_x1 取正、in_region=1、δ_p*=0.2')
    # M4：计数不一致
    r0, t0 = R(), T()
    for r in r0:
        if r['tag'] == 'R2|kappa|0.3': r['C_sym'] += 1
    muts['M4_count_mismatch'] = (r0, t0, 'R2|kappa|0.3：C_sym +1')
    # M5：结果不随 p 变化（把 p=1.0 的结果整行复制到 p=0.2）
    r0, t0 = R(), T()
    src = [r for r in r0 if r['tag'] == 'R1|p|1.0'][0]; dst = [r for r in r0 if r['tag'] == 'R1|p|0.2'][0]
    for k in ('C_sym', 'D_sym', 'O_sym', 'C_rnd', 'D_rnd', 'O_rnd', 'frac_sym', 'frac_rnd', 'drift_x1', 'in_region', 'Dprime', 'dstar_p'):
        dst[k] = src[k]
    for t in t0:
        if t['tag'] == 'R1|p|0.2':
            t['cls'] = 'C' if t['ic_idx'] >= 116 else t['cls']
    muts['M5_results_ignore_p'] = (r0, t0, 'R1|p|0.2 整行复制 R1|p|1.0 的结果（含解析列）')
    return muts

if __name__ == '__main__':
    meta, res, traj = load()
    base = checks(meta, res, traj)
    print('BASELINE (original data):')
    for k, v in base.items(): print(' ', k, 'violations=', v['violations'], v.get('detail', ''), v['flagged'][:5])
    det = same_seed_determinism(meta, res); print('C4a same-seed determinism / stratified rerun:', det)
    rr = rerun_checks(meta); print('C4b fresh-seed stability:', json.dumps(rr))
    out = dict(baseline=base, C4a_same_seed=det, C4b_fresh_seed=rr, tol=dict(TOL_FRAC_OUT=TOL_FRAC_OUT, TOL_FRAC_IN=TOL_FRAC_IN, TOL_BOUND=TOL_BOUND, TOL_RERUN=TOL_RERUN))
    print('\nMUTATIONS:')
    muts = apply_mutations(meta, res, traj); allcaught = True
    mres = {}
    for name, (r0, t0, desc) in muts.items():
        c = checks(meta, r0, t0)
        caught_by = [k for k, v in c.items() if v['violations'] > base[k]['violations']]
        n_flag = {k: c[k]['violations'] - base[k]['violations'] for k in caught_by}
        allcaught &= bool(caught_by)
        mres[name] = dict(desc=desc, caught_by=caught_by, extra_flagged=n_flag)
        print(f'  {name}: caught_by={caught_by} extra_flagged={n_flag}')
    out['mutations'] = mres; out['ALL_MUTATIONS_CAUGHT'] = bool(allcaught)
    out['BASELINE_CLEAN'] = bool(all(v['violations'] == 0 for v in base.values()))
    print('ALL_MUTATIONS_CAUGHT=', allcaught, ' BASELINE_CLEAN=', out['BASELINE_CLEAN'])
    json.dump(out, open(os.path.join(HERE, 'check_output.json'), 'w'), indent=1, ensure_ascii=False, default=str)
