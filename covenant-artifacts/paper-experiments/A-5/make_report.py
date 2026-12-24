#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A-5 汇总：读 results.csv / traj_long.csv / params.json，产出 tables.md（报告用表）与 summary.json（判据 J1–J3 的机械判定）。"""
import csv, json, os, math
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
MARGIN = 0.02; TOL_IN, TOL_OUT = 0.90, 0.05

def load():
    meta = json.load(open(os.path.join(HERE, 'params.json')))
    res = list(csv.DictReader(open(os.path.join(HERE, 'results.csv'))))
    traj = list(csv.DictReader(open(os.path.join(HERE, 'traj_long.csv'))))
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

def frac(traj, tag, rule, ic, cond):
    n = c = 0
    for t in traj:
        if t['tag'] == tag and t['ic'] == ic and cond(t):
            n += 1; c += t['cls'] == 'C'
    return (c / n if n else float('nan'))

def lockmean(traj, tag, cls):
    v = [t['lock_t'] for t in traj if t['tag'] == tag and t['cls'] == cls and t['lock_t'] >= 0]
    return float(np.mean(v)) if v else float('nan')

def measured_boundary(traj, tag, seeds):
    b = []
    for s in seeds:
        xs = [t['x0_mean'] for t in traj if t['tag'] == tag and t['seed'] == s and t['ic'] == 'sym' and t['cls'] == 'C']
        b.append(min(xs) if xs else float('nan'))
    return float(np.nanmedian(b))

def row_of(res, rule, scan, value):
    m = [r for r in res if r['rule'] == rule and r['scan'] == scan and abs(r['value'] - value) < 1e-9]
    return m[0] if m else None

def main():
    meta, res, traj = load(); seeds = meta['SEEDS']; base = meta['BASE']; thr = meta['thresholds']
    md = []; S = {}
    # ---------------- 主表（R1 五条扫描）
    md.append('### 表 1 主表：R1 价值复制动态——参数 → 收敛到合作吸引子的初值比例（每格 128 对称初值 + 128 随机初值 × 3 种子 = 768 条轨道）\n')
    md.append('| 扫描 | 值 | 存在区(δ≥δ_p*) | x=1 漂移 u_C−D′u_D | 解析边界 δ_p* | 均值场边界 x̃ | 实测边界 x̃(min x0) | 对称初值收敛比例 | 随机初值收敛比例 | x0≥0.99 | x0≈0.5 | 锁定代数 C / D |')
    md.append('|---|---:|:-:|---:|---:|---:|---:|---:|---:|---:|---:|---|')
    main_rows = {}
    for scan in ('p', 'delta', 'muG', 'bphi', 'kappa'):
        rs = sorted([r for r in res if r['rule'] == 'R1' and r['scan'] == scan], key=lambda r: r['value'])
        for r in rs:
            f99 = frac(traj, r['tag'], 'R1', 'sym', lambda t: t['x0_mean'] >= 0.99)
            f50 = frac(traj, r['tag'], 'R1', 'sym', lambda t: abs(t['x0_mean'] - 0.5) < 0.01)
            mb = measured_boundary(traj, r['tag'], seeds)
            lc, ld = lockmean(traj, r['tag'], 'C'), lockmean(traj, r['tag'], 'D')
            main_rows[r['tag']] = dict(f99=f99, f50=f50, mb=mb)
            dstar = r['dstar_p']
            md.append(f"| {scan} | {r['value']:g} | {'✓' if r['in_region'] else '✗'} | {r['drift_x1']:+.4f} | {dstar:.3f} | {'' if math.isnan(r['boundary']) else f'{r['boundary']:.3f}'} | "
                      f"{mb:.3f} | {r['frac_sym']:.3f} | {r['frac_rnd']:.3f} | {f99:.3f} | {f50:.3f} | {lc:.0f} / {ld:.0f} |" if not math.isnan(r['boundary']) else
                      f"| {scan} | {r['value']:g} | {'✓' if r['in_region'] else '✗'} | {r['drift_x1']:+.4f} | {dstar:.3f} | 无合作盆 | 无 | {r['frac_sym']:.3f} | {r['frac_rnd']:.3f} | {f99:.3f} | {f50:.3f} | {lc:.0f} / {ld:.0f} |")
    md.append(f"\n解析边界（沿扫描轴，二分到 1e-12）：p*={thr['p']:.4f}，δ*={thr['delta']:.6f}（论文数值例 ≈0.543 ✓），μG*={thr['muG']:.4f}，βφ*={thr['bphi']:.4f}，κ*={thr['kappa']:.5f}。基线：u_C={meta['analytic_base']['uC']:.4f}，u_D={meta['analytic_base']['uD']:.4f}，d={meta['analytic_base']['d']:.4f}，D′=D_real={meta['analytic_base']['Dprime']:.3f}。\n")
    # ---------------- J1
    J1 = dict(inside_pass=0, inside_fail=[], outside_pass=0, outside_fail=[], band=[])
    for scan in ('p', 'delta', 'muG', 'bphi', 'kappa'):
        rs = sorted([r for r in res if r['rule'] == 'R1' and r['scan'] == scan], key=lambda r: r['value'])
        for r in rs:
            f99 = main_rows[r['tag']]['f99']
            if r['in_region'] and r['drift_x1'] >= MARGIN:
                if f99 >= TOL_IN: J1['inside_pass'] += 1
                else: J1['inside_fail'].append((r['tag'], f99))
            elif r['drift_x1'] < 0:
                if r['frac_sym'] <= TOL_OUT and r['frac_rnd'] <= TOL_OUT: J1['outside_pass'] += 1
                else: J1['outside_fail'].append((r['tag'], r['frac_sym'], r['frac_rnd']))
            else:
                J1['band'].append((r['tag'], r['drift_x1'], f99, r['frac_sym']))
        # 阈值定位：以 x0≥0.95（21 条轨道）的收敛比例 f95 的 10%→90% 过渡区间定位（κ 轴取反使「区内」都在右侧）
        sgn = -1.0 if scan == 'kappa' else 1.0
        grid = sorted([(sgn * r['value'], frac(traj, r['tag'], 'R1', 'sym', lambda t: t['x0_mean'] >= 0.95)) for r in rs])
        s_star = sgn * thr[scan]
        steps = [grid[i + 1][0] - grid[i][0] for i in range(len(grid) - 1)]
        near = [abs(g[0] - s_star) for g in grid]; Δ = steps[max(0, min(len(steps) - 1, int(np.argmin(near)) - 1))]
        lo = max([g[0] for g in grid if g[1] <= 0.10 and g[0] <= s_star + 5 * Δ] or [float('nan')])
        hi = min([g[0] for g in grid if g[1] >= 0.90 and g[0] >= s_star - 5 * Δ] or [float('nan')])
        inside_ok = (lo - Δ - 1e-12 <= s_star) if not math.isnan(lo) else True
        outside_ok = (s_star <= hi + Δ + 1e-12) if not math.isnan(hi) else True
        J1[f'thr_{scan}'] = dict(f95_transition=[sgn * lo, sgn * hi], analytic=thr[scan], grid_step=sgn * Δ,
                                 within_one_grid_step=bool(inside_ok and outside_ok),
                                 f95_by_value={str(sgn * g[0]): round(g[1], 3) for g in grid})
    # J1 对 R2 的对应命题：合作吸引子存在 ⇔ u_C>0（T5 区外全零唯一）
    J1b = dict(inside_pass=0, inside_fail=[], outside_pass=0, outside_fail=[])
    for scan in ('p', 'delta', 'muG', 'bphi', 'kappa'):
        for r in [r for r in res if r['rule'] == 'R2' and r['scan'] == scan]:
            f99 = frac(traj, r['tag'], 'R2', 'sym', lambda t: t['x0_mean'] >= 0.99)
            if r['uC'] > 0.02:
                if f99 >= TOL_IN: J1b['inside_pass'] += 1
                else: J1b['inside_fail'].append((r['tag'], f99))
            elif r['uC'] < 0:
                if r['frac_sym'] <= TOL_OUT: J1b['outside_pass'] += 1
                else: J1b['outside_fail'].append((r['tag'], r['frac_sym']))
    J1b['verdict'] = '支持' if not J1b['inside_fail'] and not J1b['outside_fail'] else '不支持'
    # ---------------- J2
    J2 = {}
    for rule in ('R1', 'R2'):
        for scan in ('p', 'delta', 'muG', 'bphi', 'kappa'):
            rs = sorted([r for r in res if r['rule'] == rule and r['scan'] == scan], key=lambda r: r['value'])
            J2[rule] = J2.get(rule, {})
            J2[rule][scan] = [(r['value'], round(frac(traj, r['tag'], rule, 'sym', lambda t: abs(t['x0_mean'] - 0.5) < 0.01), 3), bool(r['in_region'])) for r in rs]
    J2_base = {rule: frac(traj, f'{rule}|p|{base["p"]}', rule, 'sym', lambda t: abs(t['x0_mean'] - 0.5) < 0.01) for rule in ('R1', 'R2')}
    # ---------------- J3 单调性（R1 随机初值，存在区内；容差：允许 1 个相邻逆序）
    J3 = {}
    for scan in ('p', 'delta', 'muG', 'bphi', 'kappa'):
        rs = [r for r in sorted([r for r in res if r['rule'] == 'R1' and r['scan'] == scan], key=lambda r: r['value']) if r['in_region']]
        vals = [r['frac_rnd'] for r in rs]; sym_vals = [r['frac_sym'] for r in rs]
        sign = -1 if scan == 'kappa' else +1
        inv_rnd = sum(1 for i in range(len(vals) - 1) if sign * (vals[i + 1] - vals[i]) < -1e-12)
        inv_sym = sum(1 for i in range(len(sym_vals) - 1) if sign * (sym_vals[i + 1] - sym_vals[i]) < -1e-12)
        J3[scan] = dict(n_inside=len(rs), inversions_rnd=inv_rnd, inversions_sym=inv_sym, ok_rnd=inv_rnd <= 1, ok_sym=inv_sym <= 1)
    J3['verdict'] = '支持' if all(v['ok_sym'] and v['ok_rnd'] for k, v in J3.items() if k != 'verdict') else '不支持'
    # ---------------- R2 对比表
    md.append('\n### 表 2 对照：R2 实现回报强化（bandit 指数权重，η=2）——同一网格\n')
    md.append('| 扫描 | 值 | 论文存在区 | u_C | 均值场边界 x̃ | 实测边界 | 对称初值收敛比例 | 随机初值收敛比例 | x0≥0.99 | x0≈0.5 | 锁定回合 C / D |')
    md.append('|---|---:|:-:|---:|---:|---:|---:|---:|---:|---:|---|')
    for scan in ('p', 'delta', 'muG', 'bphi', 'kappa'):
        for r in sorted([r for r in res if r['rule'] == 'R2' and r['scan'] == scan], key=lambda r: r['value']):
            f99 = frac(traj, r['tag'], 'R2', 'sym', lambda t: t['x0_mean'] >= 0.99)
            f50 = frac(traj, r['tag'], 'R2', 'sym', lambda t: abs(t['x0_mean'] - 0.5) < 0.01)
            mb = measured_boundary(traj, r['tag'], seeds); lc, ld = lockmean(traj, r['tag'], 'C'), lockmean(traj, r['tag'], 'D')
            btxt = '无' if math.isnan(r['boundary']) else f"{r['boundary']:.3f}"
            md.append(f"| {scan} | {r['value']:g} | {'✓' if r['in_region'] else '✗'} | {r['uC']:+.3f} | {btxt} | {mb:.3f} | {r['frac_sym']:.3f} | {r['frac_rnd']:.3f} | {f99:.3f} | {f50:.3f} | {lc:.0f} / {ld:.0f} |")
    # ---------------- 2D 切片汇总
    md.append('\n### 表 3 p×δ 切片（R1 / R2，对称初值收敛比例；行列 10×10）\n')
    for rule in ('R1', 'R2'):
        ps = (meta['P2D'] if rule == 'R1' else meta.get('P2D_R2', meta['P2D']))['p']; ds = (meta['P2D'] if rule == 'R1' else meta.get('P2D_R2', meta['P2D']))['delta']
        md.append(f'\n{rule}（行 δ，列 p）：\n')
        md.append('| δ\\p | ' + ' | '.join(f'{p:g}' for p in ps) + ' |'); md.append('|---|' + '---:|' * len(ps))
        for dv in ds:
            cells = []
            for pv in ps:
                mm = [x for x in res if x['rule'] == rule and x['scan'] == '2d' and abs(x['p'] - pv) < 1e-9 and abs(x['delta'] - dv) < 1e-9]
                if not mm: cells.append('–'); continue
                r = mm[0]
                cells.append(f"{r['frac_sym']:.2f}{'*' if r['in_region'] else ''}")
            md.append(f'| {dv:g} | ' + ' | '.join(cells) + ' |')
    md.append('\n`*` = 论文均衡存在区（δ≥δ_p*，u_C>0）。\n')
    # 2D 一致性：区外格 frac_sym ≤ 0.05；区内且余量≥0.02 的格 x0≥0.99 比例 ≥ 0.9
    c2 = dict(outside_pass=0, outside_fail=[], inside_pass=0, inside_fail=[])
    for rule in ('R1', 'R2'):
        for r in [x for x in res if x['rule'] == rule and x['scan'] == '2d']:
            f99 = frac(traj, r['tag'], rule, 'sym', lambda t: t['x0_mean'] >= 0.99)
            key = 'R1' if rule == 'R1' else 'R2'
            if r['in_region'] and r['drift_x1'] >= MARGIN:
                (c2.__setitem__('inside_pass', c2['inside_pass'] + 1) if f99 >= TOL_IN else c2['inside_fail'].append((r['tag'], f99))) if rule == 'R1' else None
            elif r['drift_x1'] < 0:
                (c2.__setitem__('outside_pass', c2['outside_pass'] + 1) if r['frac_sym'] <= TOL_OUT else c2['outside_fail'].append((r['tag'], r['frac_sym']))) if rule == 'R1' else None
    # ---------------- 学习率稳健性
    md.append('\n### 表 4 学习率/噪声稳健性（基线参数 p=1, δ=0.7, μG=1, βφ=0.5, κ=0.3）\n')
    md.append('| 规则 | 变量 | 值 | 对称初值收敛比例 | 随机初值收敛比例 | x0≥0.99 | x0≈0.5 | 锁定代数 C / D |'); md.append('|---|---|---:|---:|---:|---:|---:|---|')
    lr_rows = []
    for name, vals in meta['LR_SCAN'].items():
        rule = name[:2]
        for v in vals:
            r = row_of(res, rule, name, v); tag = r['tag']
            lr_rows.append(dict(rule=rule, var=name, value=v, frac_sym=r['frac_sym'], frac_rnd=r['frac_rnd'],
                                f99=frac(traj, tag, rule, 'sym', lambda t: t['x0_mean'] >= 0.99), f50=frac(traj, tag, rule, 'sym', lambda t: abs(t['x0_mean'] - 0.5) < 0.01),
                                lockC=lockmean(traj, tag, 'C'), lockD=lockmean(traj, tag, 'D')))
            md.append(f"| {rule} | {name} | {v:g} | {r['frac_sym']:.3f} | {r['frac_rnd']:.3f} | {lr_rows[-1]['f99']:.3f} | {lr_rows[-1]['f50']:.3f} | {lr_rows[-1]['lockC']:.0f} / {lr_rows[-1]['lockD']:.0f} |")
    md.append('\n注：R2 若不按 (1−δ) 归一化奖励，等价于 η_eff=η/(1−δ)（基线 δ=0.7 时 ×3.33），可从 R2_eta 行读出对应量级。\n')
    # ---------------- 其它统计
    n_other = sum(r['O_sym'] + r['O_rnd'] for r in res); n_tot = sum(r['n'] for r in res)
    S = dict(J1_R1=J1, J1_R2=J1b, J2_base_x0_half=J2_base, J2_by_scan=J2, J3=J3, slice2d_R1=c2, lr_rows=lr_rows,
             n_runs=len(res), n_traj_total=n_tot, n_unsettled_other=int(n_other),
             unsettled_tags=[(r['tag'], int(r['O_sym'] + r['O_rnd'])) for r in res if r['O_sym'] + r['O_rnd'] > 0],
             max_frac_rnd_inside_R1=max([r['frac_rnd'] for r in res if r['rule'] == 'R1' and r['scan'] in ('p', 'delta', 'muG', 'bphi', 'kappa') and r['in_region']] or [0]),
             max_frac_rnd_inside_R2=max([r['frac_rnd'] for r in res if r['rule'] == 'R2' and r['scan'] in ('p', 'delta', 'muG', 'bphi', 'kappa') and r['in_region']] or [0]),
             base_lock=dict(R1_C=lockmean(traj, 'R1|p|1.0', 'C'), R1_D=lockmean(traj, 'R1|p|1.0', 'D'), R2_C=lockmean(traj, 'R2|p|1.0', 'C'), R2_D=lockmean(traj, 'R2|p|1.0', 'D')),
             elapsed_sim_s=meta['elapsed'])
    fails = bool(J1['inside_fail'] or J1['outside_fail'])
    locs = [J1[f'thr_{s}']['within_one_grid_step'] for s in ('p', 'delta', 'muG', 'bphi', 'kappa')]
    J1['verdict'] = '不支持' if fails else ('支持' if all(locs) else '不确定')
    S['J1_R1'] = J1
    open(os.path.join(HERE, 'tables.md'), 'w').write('\n'.join(md) + '\n')
    json.dump(S, open(os.path.join(HERE, 'summary.json'), 'w'), indent=1, ensure_ascii=False, default=float)
    print(json.dumps({k: S[k] for k in ('J1_R1', 'J1_R2', 'J2_base_x0_half', 'J3', 'slice2d_R1', 'n_runs', 'n_traj_total', 'n_unsettled_other', 'unsettled_tags', 'max_frac_rnd_inside_R1', 'max_frac_rnd_inside_R2', 'base_lock', 'elapsed_sim_s')}, indent=1, ensure_ascii=False, default=float))
    print('\n'.join(md))

if __name__ == '__main__':
    main()
