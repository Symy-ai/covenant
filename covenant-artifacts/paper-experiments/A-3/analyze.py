#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A-3 报告用汇总分析（只读已落盘数据；不重跑大网格）。
输出：summary.json（全部数值）、supplement_long_run.csv（4 个 T=1000 周期≥38 组合 + 1 个 L_max>0 组合的 2×10^4 步补核）、
      consistency_and_mutation.json（一致性检查 + 植入错分类的变异自证）、spotcheck_rerun.json（当前 script.py 复算 60 行与 CSV 对账）。
"""
import json, os, sys, time, hashlib
import numpy as np, pandas as pd
A = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, A)
import script as S

t0 = time.time()
df = pd.read_csv(os.path.join(A, 'attractor_map.csv'))
dg = pd.read_csv(os.path.join(A, 'diagnosis_long_run.csv'))
bl = pd.read_csv(os.path.join(A, 'baseline_J0_random.csv'))
LB = 0.14
ICS = S.ICS
N_IC = ICS.size
ic_cols = [f'class_ic{j}' for j in range(N_IC)]
out = {}

def coll(c):
    return S.collapse_class(c)

def agg(row):
    return S.agg_class(list(row))

df['cc'] = df['class_agg'].map(coll)
CATS = ['fp', 'cycle2', 'cycle3', 'cycle4', 'cycle', 'multi', 'unsettled', 'chaos', 'diverged']

# ---------- 1. 吸引子类型占比 ----------
dist = {k: int((df.cc == k).sum()) for k in CATS}
out['class_dist'] = dict(count=dist, frac={k: round(v / len(df), 4) for k, v in dist.items()},
                         raw_class_agg=df['class_agg'].value_counts().to_dict())
out['n_grid'] = int(len(df)); out['lam_bar_values'] = sorted(df.lam_bar.unique().tolist())

# 按单参数分层
def by(param):
    g = df.groupby(param)['cc'].value_counts().unstack(fill_value=0)
    g = g.reindex(columns=[c for c in CATS if c in g.columns])
    return {f'{k:.4f}': {c: int(g.loc[k, c]) for c in g.columns} for k in g.index}
out['by_J'] = by('J'); out['by_beta'] = by('beta'); out['by_alpha'] = by('alpha'); out['by_rho'] = by('rho')

# J=0 vs J>0
out['J0_vs_Jpos'] = {'J0': df.loc[df.J == 0, 'cc'].value_counts().to_dict(),
                     'Jpos': df.loc[df.J > 0, 'cc'].value_counts().to_dict(),
                     'cycle_frac_by_J': {f'{j:.4f}': round(float((df.loc[df.J == j, 'cc'] != 'fp').mean()), 4) for j in sorted(df.J.unique())}}

# λ̄ 维度：主网格 λ̄ 固定 = 0.14，无 λ̄ 扫描数据（相图切片 phase_slice_*.csv 未落盘）
out['lam_bar_scan_available'] = bool(df.lam_bar.nunique() > 1)

# ---------- 2. 跳变活跃（末 100 步轨道跨越 λ̄）与分支 ----------
cyc = df[df.cc.str.startswith('cycle')]
out['jump_active'] = {
    'definition': 'iterate(): 末 100 步内 effort 分支发生过切换（λ 跨越 λ̄）',
    'by_cc': {k: dict(active=int(df.loc[df.cc == k, 'jump_active_any_ic'].sum()), total=int((df.cc == k).sum())) for k in CATS if (df.cc == k).any()},
    'cycle2_by_J_and_jump': {f'{j:.4f}': dict(jump=int(df.loc[(df.cc == 'cycle2') & (df.J == j) & (df.jump_active_any_ic == 1)].shape[0]),
                                              no_jump=int(df.loc[(df.cc == 'cycle2') & (df.J == j) & (df.jump_active_any_ic == 0)].shape[0]))
                             for j in sorted(df.J.unique())},
    'cycle_high_period_jump': df.loc[df.cc.isin(['cycle', 'cycle3', 'cycle4']), 'jump_active_any_ic'].value_counts().to_dict(),
}
# 周期范围
per = cyc['period_max']
out['period_range_T1000'] = dict(min=int(per.min()), max=int(per.max()), hist=cyc['period_max'].value_counts().sort_index().to_dict(),
                                 odd_periods=cyc.loc[cyc.period_max % 2 == 1, 'period_max'].value_counts().to_dict())
out['period_by_multi'] = df.loc[df.cc == 'multi', 'class_agg'].value_counts().to_dict()

# ---------- 3. 与解析不动点的一致性 ----------
n_fp = df.n_fp_analytic; n_st = df.n_fp_stable
has_reb = df.fp_branch.fillna('').str.contains('reb'); has_supp = df.fp_branch.fillna('').str.contains('supp')
out['analytic_fp'] = {
    'n_fp_hist': n_fp.value_counts().sort_index().to_dict(),
    'n_stable_hist': n_st.value_counts().sort_index().to_dict(),
    'branch_combos': df.fp_branch.value_counts().to_dict(),
    'rows_with_stable_fp': int((n_st > 0).sum()),
    'rows_fp_exists_none_stable': int(((n_fp > 0) & (n_st == 0)).sum()),
    'cc_when_fp_exists_none_stable': df.loc[(n_fp > 0) & (n_st == 0), 'cc'].value_counts().to_dict(),
    'cc_when_stable_fp_exists': df.loc[n_st > 0, 'cc'].value_counts().to_dict(),
}
all_ic_fp = df[ic_cols].eq('fp').all(axis=1); any_ic_fp = df[ic_cols].eq('fp').any(axis=1)
out['iteration_vs_analytic'] = {
    'iter_fp_but_no_analytic_fp(nofp_but_iter_fp)': int(((df.cc == 'fp') & (n_fp == 0)).sum()),
    'iter_fp_but_no_stable_fp': int(((df.cc == 'fp') & (n_st == 0)).sum()),
    'any_ic_fp_but_no_stable_fp': int((any_ic_fp & (n_st == 0)).sum()),
    'stable_fp_exists_but_no_ic_reaches_it(fp_stable_but_not_iter)': int(((n_st > 0) & (~any_ic_fp)).sum()),
    'cc_of_those': df.loc[(n_st > 0) & (~any_ic_fp), 'cc'].value_counts().to_dict(),
    'stable_fp_exists_and_all_ic_reach_it': int(((n_st > 0) & all_ic_fp).sum()),
    'stable_fp_exists_some_ic_reach_it': int(((n_st > 0) & any_ic_fp & (~all_ic_fp)).sum()),
    'two_stable_fp_rows': int((n_st == 2).sum()),
    'two_stable_fp_rows_all_ic_fp': int(((n_st == 2) & all_ic_fp).sum()),
    'two_stable_fp_rows_L_min_eq_L_max(same_fp_for_all_ic)': int(((n_st == 2) & (np.abs(df.L_min - df.L_max) < 1e-9)).sum()),
    'two_stable_fp_rows_ics_split_between_the_two_roots(L_min!=L_max)': int(((n_st == 2) & (np.abs(df.L_min - df.L_max) >= 1e-9)).sum()),
    'fp_rows_that_are_really_ic_dependent(2 stable roots, split)': 'class_agg 记为 fp，但不同初值收敛到不同根；真正的初值依赖格点数 = multi 64 + 这部分',
}
# 多不动点（2 个）时：各 IC 收敛到哪个？
two = df[(n_st == 2)]
which = {}
for _, r in two.iterrows():
    v = [float(x) for x in str(r.fp_values).split(';')]
    which.setdefault('both_branches' if (min(v) < LB <= max(v)) else 'same_branch', 0)
    which['both_branches' if (min(v) < LB <= max(v)) else 'same_branch'] += 1
out['two_stable_fp_branch_layout'] = which

# Lyapunov 与线性化：fp 行 L 应等于 log|F'(λ*)|（向量化；fp_values 只有 6 位小数，先按分支用 F 迭代 200 步把根精化到机器精度）
def logFp_table(d):
    """返回 {行号: np.array(log|F'(λ*_k)|)}，仅含被标为稳定的根。"""
    fpr = d[d['class_agg'].map(coll) == 'fp']
    fpr = fpr[fpr.fp_values.map(lambda x: isinstance(x, str))]
    rec = []   # (idx, k, lam, stable)
    for i, r in fpr.iterrows():
        v = [float(x) for x in str(r.fp_values).split(';')]; st = [int(x) for x in str(r.fp_stable).split(';')]
        for k, (x, s) in enumerate(zip(v, st)): rec.append((i, k, x, s))
    tab = {}
    if not rec: return tab
    idx = np.array([r[0] for r in rec]); lam = np.array([r[2] for r in rec]); stab = np.array([r[3] for r in rec], bool)
    sub = d.loc[idx]
    beta, alpha, rho, J, lb = [sub[c].to_numpy().astype(float) for c in ('beta', 'alpha', 'rho', 'J', 'lam_bar')]
    eff = lam >= lb
    x = lam.copy()
    for _ in range(200): x, _ = S.F_map(x, beta, alpha, rho, J, lb, force_effort=eff)
    _, Fp, _ = S.F_map(x, beta, alpha, rho, J, lb, want_der=True, force_effort=eff)
    with np.errstate(divide='ignore'):
        lg = np.where(Fp != 0, np.log(np.abs(Fp)), -np.inf)
    for (i, k, _, s), val in zip(rec, lg):
        if s: tab.setdefault(i, []).append(float(val))
    return {i: np.array(v) for i, v in tab.items()}

def L_dev(r, cands):
    """fp 行的 L_min/L_max 与稳定根 log|F'| 的最小偏差。"""
    if cands is None or len(cands) == 0: return np.inf
    if len(cands) == 1: return max(abs(r.L_min - cands[0]), abs(r.L_max - cands[0]))
    # 两根皆稳定：各 IC 可落到任一根；取「L_min、L_max 都能对应到某个根」的最小偏差
    return min(max(abs(r.L_min - c), abs(r.L_max - c)) for c in cands) if abs(r.L_min - r.L_max) < 1e-12 else \
           min(max(abs(r.L_min - cands[0]), abs(r.L_max - cands[1])), max(abs(r.L_min - cands[1]), abs(r.L_max - cands[0])))

_tab = logFp_table(df)
_devs = {i: L_dev(df.loc[i], c) for i, c in _tab.items()}
dev_max = float(max(_devs.values())); dev_rows = [i for i, v in _devs.items() if v > 1e-6]
out['lyap_vs_linearization_at_fp'] = dict(rows_checked=int(len(_tab)), max_abs_dev=dev_max, n_dev_gt_1em6=len(dev_rows),
                                          n_dev_gt_1em3=int(sum(v > 1e-3 for v in _devs.values())), n_dev_gt_1em4=int(sum(v > 1e-4 for v in _devs.values())), n_dev_gt_1em2=int(sum(v > 1e-2 for v in _devs.values())),
                                          abs_Fp_median_of_dev_gt_1em3=float(np.median(np.exp([df.loc[i, 'L_min'] for i, v in _devs.items() if v > 1e-3]))) if any(v > 1e-3 for v in _devs.values()) else None,
                                          median_dev=float(np.median(list(_devs.values()))),
                                          note='CSV 的 L 列由生成数据的 script 版本计算；当前 script.py（mtime 晚于数据）重算的 log|F\'| 与之有 ~1e-5 漂移，类别判定不受影响（chaos 阈值 0.01）')
out['lyap_summary'] = dict(L_min=float(df.L_min.min()), L_max=float(df.L_max.max()), rows_L_max_gt_0=int((df.L_max > 0).sum()),
                           rows_L_max_gt_0p01=int((df.L_max > 0.01).sum()), idx_L_max_gt_0=df.index[df.L_max > 0].tolist())

# 位型前提（论文：压制分支 F<λ，回潮分支 F>λ）
out['position_premise'] = dict(pos_supp_ok=int(df.pos_supp_ok.sum()), pos_reb_ok=int(df.pos_reb_ok.sum()), both=int((df.pos_supp_ok & df.pos_reb_ok).sum()),
                               n=len(df), mono=df.F_monotone.value_counts().to_dict())

# ---------- 4. 无不动点格点是否都被 dc<λ̄ 解释 ----------
nofp = n_fp == 0
dc_below = df.dc_fp_min < LB
out['nofp_mechanism'] = {
    'n_nofp': int(nofp.sum()),
    'nofp_explained_by_dc_root_below_lambar(flag)': int(df.loc[nofp, 'nofp_explained_by_dc_below_lambar'].sum()),
    'nofp_with_dc_root_at_or_above_lambar': int((nofp & ~dc_below).sum()),
    'nofp_without_dc_root': int((nofp & (df.dc_n_fp == 0)).sum()),
    'nofp_cc': df.loc[nofp, 'cc'].value_counts().to_dict(),
    'nofp_all_jump_active': int(df.loc[nofp, 'jump_active_any_ic'].sum()),
    'nofp_by_J': {f'{j:.4f}': int(((df.J == j) & nofp).sum()) for j in sorted(df.J.unique())},
    'nofp_param_box': df.loc[nofp, ['beta', 'alpha', 'rho', 'J']].agg(['min', 'max']).to_dict(),
    'dc_hist': df.dc_n_fp.value_counts().to_dict(),
    # 必要性/充分性
    'dc_below_total': int(dc_below.sum()), 'dc_below_and_nofp': int((dc_below & nofp).sum()),
    'dc_below_but_fp_exists': int((dc_below & ~nofp).sum()),
    'fp_exists_but_dc_below': int((~nofp & dc_below).sum()),
    'fp_above_lambar_total(has_supp_root)': int(has_supp.sum()),
    'has_supp_root_iff_dc_root_ge_lambar': bool(((~has_supp) == dc_below).all()),
    'no_reb_root_total': int((~has_reb).sum()),
    'no_reb_root_iff_pos_reb_ok': bool(((~has_reb) == (df.pos_reb_ok == 1)).all()),
    'nofp_iff_no_supp_root_and_no_reb_root': bool((nofp == (~has_supp & ~has_reb)).all()),
    'reb_only_rows': int((has_reb & ~has_supp).sum()),
    'reb_only_rows_stable': int((has_reb & ~has_supp & (n_st >= 1)).sum()),
    'reb_only_rows_cc': df.loc[has_reb & ~has_supp, 'cc'].value_counts().to_dict(),
    'reb_only_fp_below_lambar_mean': float(df.loc[has_reb & ~has_supp, 'fp_values'].astype(float).mean()),
}

# ---------- 5. 长程诊断（T=1000 → T=20000） ----------
ct = pd.crosstab(dg.class_T1000, dg.class_T20000)
out['diagnosis_long_run'] = {
    'n_combos': int(dg.grid_index.nunique()), 'n_rows': int(len(dg)),
    'transition_T1000_to_T20000': {k: {c: int(ct.loc[k, c]) for c in ct.columns if ct.loc[k, c] > 0} for k in ct.index},
    'class_T20000': dg.class_T20000.value_counts().to_dict(),
    'periods_T20000': sorted(int(x) for x in dg.period.unique() if x >= 2),
    'L_max': float(dg.L.max()), 'rows_L_gt_0': int((dg.L > 0).sum()),
    'unsettled_at_T1000_rows': int((dg.class_T1000 == 'unsettled').sum()),
    'unsettled_at_T1000_L_range': [float(dg.loc[dg.class_T1000 == 'unsettled', 'L'].min()), float(dg.loc[dg.class_T1000 == 'unsettled', 'L'].max())],
    'combos_with_ge2_classes_at_T20000': int((dg.groupby('grid_index').class_T20000.nunique() > 1).sum()),
    'multi_combos_at_T1000_in_diag': int((dg.groupby('grid_index').class_T1000.nunique() > 1).sum()),
    'multi_combos_at_T1000_still_multi_at_T20000': int(((dg.groupby('grid_index').class_T1000.nunique() > 1) & (dg.groupby('grid_index').class_T20000.nunique() > 1)).sum()),
    'diag_reason_counts': dict(unsettled_any=int(dg.groupby('grid_index').class_T1000.apply(lambda s: (s == 'unsettled').any()).sum()), multi=int(dg.groupby('grid_index').class_T1000.nunique().gt(1).sum())),
    'cycle2_T1000_to_fp_at_T20000_rows': int(((dg.class_T1000 == 'cycle2') & (dg.class_T20000 == 'fp')).sum()),
    'idx_Lmax_gt_0_in_diag': dg[dg.grid_index == out['lyap_summary']['idx_L_max_gt_0'][0]][['ic_index', 'class_T1000', 'class_T20000', 'period', 'L']].to_dict('records') if out['lyap_summary']['idx_L_max_gt_0'] else [],
}
# 高周期（≥38）格点未进入长程诊断
big = df.index[(df.cc == 'cycle') & (df.period_max >= 38)].tolist()
out['high_period_not_in_diag'] = dict(idx=big, params=df.loc[big, ['beta', 'alpha', 'rho', 'J']].to_dict('records'), period=df.loc[big, 'period_max'].tolist(),
                                      in_diag=[int(i in set(dg.grid_index)) for i in big])

# ---------- 6. J=0 随机基线 ----------
out['baseline_J0'] = dict(n=int(len(bl)), mono=bl.F_monotone.value_counts().to_dict(), n_fp_hist=bl.n_fp.value_counts().to_dict(),
                          class_agg=bl.class_agg.value_counts().to_dict(), stable_hist=bl.stable.value_counts().to_dict(),
                          rows_with_2plus_fp=int((bl.n_fp >= 2).sum()), decreasing_rows=int((bl.F_monotone == 'decreasing').sum()),
                          note='「递减连续映射 ⇒ 不动点至多一个」在 J=0 下无法检验：2000 组随机参数无一给出递减映射；但全部 n_fp=1、唯一根皆稳定、迭代全部收敛到 fp')

# ---------- 7. 一致性检查 + 变异自证（植入应被抓的错分类） ----------
def reiterate_rows(d, idx):
    """用当前 script.py 对指定行重跑迭代，返回逐 IC 类别不一致的行号（C13）。"""
    idx = [int(i) for i in idx]
    if not idx: return []
    sub = d.loc[idx]
    prm = {k: sub[k].to_numpy().astype(float) for k in ('beta', 'alpha', 'rho', 'J', 'lam_bar')}
    tail, L, cross = S.iterate(ICS, prm); cls, per, Lya = S.classify_grid(tail, L, cross)
    return [idx[a] for a in range(len(idx)) if [str(x) for x in cls[a]] != [str(x) for x in sub.iloc[a][ic_cols].tolist()]
            or int(per[a].max()) != int(sub.iloc[a]['period_max'])]


def consistency(d, reiterate=(), L_tol=1.0):
    """返回违反字典 {check: [indices]}。d 需含原 CSV 全列。reiterate: 需要 C13 重跑迭代对账的行号。"""
    cc = d['class_agg'].map(coll)
    v = {}
    recompute = d[ic_cols].apply(lambda r: S.agg_class(list(r)), axis=1)
    v['C1_class_agg_equals_reaggregated_per_ic'] = d.index[recompute != d['class_agg']].tolist()
    v['C2_fp_rows_have_period1_single_class_all_ic_fp'] = d.index[(cc == 'fp') & ((d.period_min != 1) | (d.period_max != 1) | (d.n_distinct_classes != 1) | ~d[ic_cols].eq('fp').all(axis=1))].tolist()
    iscyc = cc.str.startswith('cycle')
    raw = d['class_agg'].astype(str)
    pn = raw[iscyc].str.slice(5).astype(int)   # 单一周期轨时 class_agg = 'cycleN'（未折叠）
    v['C3_cycleN_rows_have_period_min_max_N'] = iscyc[iscyc].index[((d.loc[iscyc, 'period_min'] != pn) | (d.loc[iscyc, 'period_max'] != pn)).values].tolist()
    v['C4_iter_fp_implies_analytic_stable_fp'] = d.index[(cc == 'fp') & ((d.n_fp_analytic < 1) | (d.n_fp_stable < 1))].tolist()
    v['C5_no_analytic_fp_implies_no_ic_fp'] = d.index[(d.n_fp_analytic == 0) & d[ic_cols].eq('fp').any(axis=1)].tolist()
    v['C6_nofp_flag_consistent'] = d.index[(d.nofp_explained_by_dc_below_lambar.astype(bool) != ((d.n_fp_analytic == 0) & (d.dc_n_fp >= 1) & (d.dc_fp_min < LB)))].tolist()
    v['C7_multi_iff_n_distinct_ge2'] = d.index[((cc == 'multi') != (d.n_distinct_classes >= 2)) | ((cc != 'multi') & (d.n_distinct_classes > 1))].tolist()
    v['C8_cycle_period_within_2_64'] = d.index[iscyc & ((d.period_max < 2) | (d.period_max > 64)).values].tolist()
    v['C9_diverged_absent_lambda_in_unit_interval'] = d.index[cc == 'diverged'].tolist()
    v['C10_fp_rows_branch_consistent(root_on_its_branch)'] = [i for i, r in d[cc == 'fp'].iterrows()
                                                           if not all((x >= LB) if b == 'supp' else (x < LB) for x, b in zip([float(t) for t in str(r.fp_values).split(';')], str(r.fp_branch).split(';')))]
    v['C11_jump_active_implies_J_gt_0'] = d.index[(d.jump_active_any_ic == 1) & (d.J <= 0)].tolist()
    # L 与线性化：fp 行 L 应接近 log|F'(λ*)|。容差放宽到 1.0：|F'|≈0 的超稳定根处 L 是沿尚未收敛轨道的 500 步平均，数值上脆弱（见 lyap_vs_linearization 统计），只用于抓粗篡改
    bad = []
    tab = logFp_table(d)
    for i, r in d[cc == 'fp'].iterrows():
        if i not in tab: bad.append(i); continue   # fp 行无解析稳定根记录 → 不可能满足 L=log|F'|
        if L_dev(r, tab[i]) > L_tol: bad.append(i)
    v['C12_fp_rows_L_equals_log_abs_Fp_at_stable_root(tol=%g)' % L_tol] = bad
    v['C13_reiteration_with_current_script_reproduces_per_ic_class'] = reiterate_rows(d, reiterate)
    return v

base_viol = consistency(df)
out_cons = {'baseline_violations': {k: dict(n=len(v), idx=v[:20]) for k, v in base_viol.items()}}

# 变异：植入错分类（在副本上），每条必须被 ≥1 个检查抓到
muts = {}
# M-a: 无不动点行被错标为 fp（且把 IC 列也改为 fp，伪装成"收敛"）
d = df.copy(); i = int(df.index[nofp][0]); d.loc[i, 'class_agg'] = 'fp'; d.loc[i, ic_cols] = 'fp'; d.loc[i, 'period_min'] = 1; d.loc[i, 'period_max'] = 1; d.loc[i, 'n_distinct_classes'] = 1
r = consistency(d); caught = [k for k, v in r.items() if i in v]; muts['Ma_nofp_row_mislabelled_fp'] = dict(idx=i, caught_by=caught, ok=len(caught) > 0)
# M-b: fp 行被错标为 cycle2（只改 class_agg，不改 IC 列）
d = df.copy(); i = int(df.index[df.cc == 'fp'][100]); d.loc[i, 'class_agg'] = 'cycle2'
r = consistency(d); caught = [k for k, v in r.items() if i in v]; muts['Mb_fp_row_mislabelled_cycle2_agg_only'] = dict(idx=i, caught_by=caught, ok=len(caught) > 0)
# M-c: fp 行被整体错标为 cycle2（class_agg + IC 列 + period + L 全改）→ CSV 内部一致性抓不到（稳定 fp 与稳定周期轨可共存，7 行真实数据即如此），须 C13 重跑迭代对账
d = df.copy(); d.loc[i, 'class_agg'] = 'cycle2'; d.loc[i, ic_cols] = 'cycle2'; d.loc[i, 'period_min'] = 2; d.loc[i, 'period_max'] = 2; d.loc[i, 'L_min'] = -0.5; d.loc[i, 'L_max'] = -0.5
r = consistency(d); caught_csv_only = [k for k, v in r.items() if i in v]
r = consistency(d, reiterate=[i]); caught = [k for k, v in r.items() if i in v]; muts['Mc_fp_row_fully_mislabelled_cycle2'] = dict(idx=i, caught_by_csv_internal_checks=caught_csv_only, caught_with_reiteration=caught, ok=len(caught) > 0)
# M-d: 篡改 fp 行 L（与 log|F'| 不符）
d = df.copy(); d.loc[i, 'L_min'] = d.loc[i, 'L_min'] - 2.0
r = consistency(d); caught = [k for k, v in r.items() if i in v]; muts['Md_fp_row_L_tampered'] = dict(idx=i, caught_by=caught, ok=len(caught) > 0)
# M-e: 把 nofp 行的 dc 根改成 ≥λ̄（破坏 dc<λ̄ 解释）
d = df.copy(); j = int(df.index[nofp][0]); d.loc[j, 'dc_fp_min'] = 0.2
r = consistency(d); caught = [k for k, v in r.items() if j in v]; muts['Me_nofp_row_dc_root_moved_above_lambar'] = dict(idx=j, caught_by=caught, ok=len(caught) > 0)
# M-f: 把 multi 行标成单一 cycle2（抹掉初值依赖）
d = df.copy(); k = int(df.index[df.cc == 'multi'][0]); d.loc[k, 'class_agg'] = 'cycle2'
r = consistency(d); caught = [kk for kk, v in r.items() if k in v]; muts['Mf_multi_row_mislabelled_single_cycle2'] = dict(idx=k, caught_by=caught, ok=len(caught) > 0)
out_cons['mutations'] = muts
out_cons['ALL_MUTATIONS_CAUGHT'] = all(m['ok'] for m in muts.values())
out_cons['BASELINE_CLEAN'] = all(len(v) == 0 for v in base_viol.values())

# 原脚本自检 M1–M8（原运行在 selftest 前被中断，此处补跑；代价极小）
ts = time.time(); st = S.selftest(); out_cons['script_selftest'] = st; out_cons['script_selftest_time_s'] = round(time.time() - ts, 2)

# ---------- 8. 复算对账：当前 script.py 重跑分层抽样 60 行，逐 IC 类别与 CSV 比对 ----------
rng = np.random.default_rng(S.SEED)
strata = {'fp': 12, 'cycle2': 10, 'cycle3': 6, 'cycle4': 8, 'cycle': 8, 'multi': 10, 'unsettled': 6}
sel = []
for k, n in strata.items():
    idx = df.index[df.cc == k].to_numpy()
    sel += list(rng.choice(idx, size=min(n, len(idx)), replace=False))
sel += out['high_period_not_in_diag']['idx'] + out['lyap_summary']['idx_L_max_gt_0']
sel = sorted(set(int(x) for x in sel))
sub = df.loc[sel]
prm = {k: sub[k].to_numpy() for k in ('beta', 'alpha', 'rho', 'J', 'lam_bar')}
prm['lam_bar'] = prm['lam_bar'].astype(float)
tail, L, cross = S.iterate(ICS, prm); cls, per, Lya = S.classify_grid(tail, L, cross)
mism = []; dL_all = []
for a, i in enumerate(sel):
    got = [str(x) for x in cls[a]]; exp = [str(x) for x in df.loc[i, ic_cols].tolist()]
    dL = float(max(0.0, (df.loc[i, 'L_min'] - Lya[a]).max(), (Lya[a] - df.loc[i, 'L_max']).max()))   # 每 IC 的 L 应落在 [L_min, L_max] 内
    if got != exp or S.agg_class(got) != df.loc[i, 'class_agg'] or int(per[a].max()) != int(df.loc[i, 'period_max']) or dL > 1e-3:
        mism.append(dict(idx=int(i), got=got, expected=exp, period_got=int(per[a].max()), abs_dL=dL))
dL_all.append(dL)
out['spotcheck'] = dict(n_rows=len(sel), mismatches=mism, ok=len(mism) == 0, max_abs_dL=float(max(dL_all)), median_abs_dL=float(np.median(dL_all)),
                         note='类别/周期/聚合类逐 IC 对账；L 列容差 1e-3（CSV 的 L 与当前 script.py 重算值存在 ~1e-5 漂移，见 C12 统计）', time_s=round(time.time() - t0, 2))

# ---------- 9. 补核：高周期(≥38) 4 组合 + L_max>0 组合，T=2×10^4，p_max=1024 ----------
sup_idx = sorted(set(out['high_period_not_in_diag']['idx'] + out['lyap_summary']['idx_L_max_gt_0']))
sub = df.loc[sup_idx]; prm = {k: sub[k].to_numpy().astype(float) for k in ('beta', 'alpha', 'rho', 'J', 'lam_bar')}
lam = np.broadcast_to(ICS, (len(sup_idx), N_IC)).copy(); acc = np.zeros_like(lam); tb = []; TD, TDL = 20000, 2000
for t in range(TD):
    lam, Fp, _ = S.F_map(lam, prm['beta'][:, None], prm['alpha'][:, None], prm['rho'][:, None], prm['J'][:, None], prm['lam_bar'][:, None], want_der=True)
    if t >= TD - TDL: acc += np.log(np.maximum(np.abs(Fp), S.LOG_EPS))
    if t >= TD - 2048: tb.append(lam.copy())
tb = np.array(tb); Ld = acc / TDL
rows = []
for a, i in enumerate(sup_idx):
    for j in range(N_IC):
        p = S.detect_period(tb[:, a, j], p_max=1024)
        c = 'fp' if p == 1 else (f'cycle{p}' if p >= 2 else ('chaos' if Ld[a, j] > S.LYAP_CHAOS else 'unsettled'))
        rows.append(dict(grid_index=int(i), ic_index=j, beta=float(sub.loc[i, 'beta']), alpha=float(sub.loc[i, 'alpha']), rho=float(sub.loc[i, 'rho']), J=float(sub.loc[i, 'J']),
                         class_T1000=str(df.loc[i, f'class_ic{j}']), period_T1000=int(df.loc[i, f'period_max']), class_T20000=c, period=p,
                         L_T20000=round(float(Ld[a, j]), 6), lam_min_tail=round(float(tb[:, a, j].min()), 6), lam_max_tail=round(float(tb[:, a, j].max()), 6),
                         jump_active_T20000=bool((tb[:, a, j] >= LB).any() and (tb[:, a, j] < LB).any())))
sup = pd.DataFrame(rows); sup.to_csv(os.path.join(A, 'supplement_long_run.csv'), index=False)
out['supplement_long_run'] = dict(n_combos=len(sup_idx), rows=len(sup), per_combo={int(i): dict(cc_T1000=str(df.loc[i, 'cc']), p_T1000=int(df.loc[i, 'period_max']),
                                                                                                   classes_T20000=sorted(set(sup.loc[sup.grid_index == i, 'class_T20000'])),
                                                                                                   L_max_T20000=float(sup.loc[sup.grid_index == i, 'L_T20000'].max()),
                                                                                                   jump_T20000=bool(sup.loc[sup.grid_index == i, 'jump_active_T20000'].any())) for i in sup_idx})

# ---------- 落盘 ----------
out['script_sha256'] = hashlib.sha256(open(os.path.join(A, 'script.py'), 'rb').read()).hexdigest()
out['analyze_time_s'] = round(time.time() - t0, 2)
with open(os.path.join(A, 'summary.json'), 'w', encoding='utf-8') as f: json.dump(out, f, ensure_ascii=False, indent=1, default=str)
with open(os.path.join(A, 'consistency_and_mutation.json'), 'w', encoding='utf-8') as f: json.dump(out_cons, f, ensure_ascii=False, indent=1, default=str)
print(json.dumps({k: out[k] for k in ('class_dist', 'jump_active', 'period_range_T1000', 'analytic_fp', 'iteration_vs_analytic', 'two_stable_fp_branch_layout', 'lyap_vs_linearization_at_fp', 'lyap_summary', 'position_premise', 'nofp_mechanism', 'baseline_J0', 'spotcheck', 'supplement_long_run', 'analyze_time_s')}, ensure_ascii=False, indent=1, default=str))
print('CONSISTENCY', json.dumps(out_cons, ensure_ascii=False, indent=1, default=str))
print('DIAG', json.dumps(out['diagnosis_long_run'], ensure_ascii=False, indent=1, default=str))
print('J cycle frac', out['J0_vs_Jpos']['cycle_frac_by_J'])
print('cyc3/4 jump', out['jump_active']['cycle_high_period_jump'])
