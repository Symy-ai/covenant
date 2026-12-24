#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-3 治理—学习联合闭环数值动力学（X03）
=====================================================
实验假设（非论文既定）—— 耦合更新规则
  状态 λ_t ∈ [0,1]（偏离率）。
  (1) 审计者 IC 跳变【论文条件 2，卷四 §8 定理 1】：q_J(λ) = q_J^e  若 λ ≥ λ̄，否则 q_J^l。
      λ̄ = c_J / [(q_J^e − q_J^l)(w_J + π_r F_rep)]；本实验令 w_J+π_rF_rep = 1，
      跳变幅度 J := q_J^e − q_J^l 为扫描参数，c_J := λ̄·J（即 λ̄ 为直接参数）。
  (2) 运营方 FOC【论文条件 3，k=2】：q_O*(λ) = clip(1 − C/λ, 0, 1)，
      C = b_O / [2 (L_D−C_O)(1−q_J)^2]；条件 3 比较静态中的审计再分配 α 以加性进入
      q_O = clip(q_O* + α, 0, 1)（"剩余行动检出率从 q 升至 q+α"）。
  (3) 有效窗口检出 p(λ) = 1 − [(1−q_O)(1−q_J)]^2【定理 1 条件 4 口径】。
  (4) 学习/训练更新【实验假设，非论文既定】：
          λ_{t+1} = [λ_t + r_b (λ_U − λ_t)] · exp(−θ · p(λ_t) · S),   S = P + ρ R,
      其中 λ_U = Λ0 (1 − β)（合规成本 β 直接压低未训练基线偏离率），
      r_b = 回潮率（无训练信号时向 λ_U 漂移），θ = 训练压制强度。
      论文只给出单调方向与位型（压制分支在对角线下方、回潮分支在上方），
      以上函数形式是本实验的选择，论文未给定。
分类：迭代 T=1000 步，解析导数算 Lyapunov 指数 L = mean log|F'|（后 500 步），
      末 128 步检测周期 p ≤ 64；不动点另由分支内解析求根（二分）独立给出存在性与线性化稳定性。
"""
import json, time, hashlib, sys, os, csv
import numpy as np

SEED = 20261221
OUT = os.path.dirname(os.path.abspath(__file__))

# ---------- 固定形状常数（实验假设） ----------
K       = 2.0     # 检出窗口期数
QJE     = 0.5     # 审计者努力检出 q_J^e
B_O     = 0.1     # 运营方审计成本 b_O
LDC     = 1.0     # L_D − C_O
P_PEN   = 0.3     # 惩罚 P
R_RENT  = 1.0     # 撤销租金 R
THETA   = 1.5     # 训练压制强度 θ
RB      = 0.6     # 回潮率 r_b
LAMBDA0 = 0.9     # 未训练基线 Λ0（β=0 时 λ_U=0.9，对应论文回潮分支常数 0.9）
W_AUD   = 1.0     # w_J + π_r F_rep

# ---------- 数值常数 ----------
T_TOTAL, T_LYAP, P_MAX, TOL_P, LYAP_CHAOS = 1000, 500, 64, 1e-9, 0.01
TAIL = 128
ICS = np.array([0.02, 0.10, 0.139, 0.141, 0.30, 0.60, 0.99])
ICS_PHASE = np.array([0.02, 0.10, 0.30, 0.60, 0.99])

LOG_EPS = 1e-300


def F_map(lam, beta, alpha, rho, J, lam_bar, want_der=False, force_effort=None):
    """复合映射 λ_{t+1}=F(λ_t)。所有参数可广播到 lam 的形状。"""
    lam = np.asarray(lam, dtype=float)
    beta = np.asarray(beta, float); alpha = np.asarray(alpha, float)
    rho = np.asarray(rho, float); J = np.asarray(J, float); lam_bar = np.asarray(lam_bar, float)
    shape = np.broadcast_shapes(lam.shape, beta.shape, alpha.shape, rho.shape, J.shape, lam_bar.shape)
    b = lambda x: np.broadcast_to(x, shape)
    lam, beta, alpha, rho, J, lam_bar = [b(x) for x in (lam, beta, alpha, rho, J, lam_bar)]
    qJl = QJE - J
    effort = (lam >= lam_bar) if force_effort is None else np.broadcast_to(force_effort, shape)
    qJ = np.where(effort, QJE, qJl)
    C = B_O / (K * LDC * (1.0 - qJ) ** K)
    interior = lam > C
    with np.errstate(divide='ignore', invalid='ignore'):
        qO_star = np.where(interior, 1.0 - C / lam, 0.0)
        dqO_star = np.where(interior, C / lam ** 2, 0.0)
    raw = qO_star + alpha
    qO = np.clip(raw, 0.0, 1.0)
    dqO = np.where((raw > 0.0) & (raw < 1.0), dqO_star, 0.0)
    p = 1.0 - ((1.0 - qO) * (1.0 - qJ)) ** K
    dp = K * (1.0 - qO) ** (K - 1.0) * (1.0 - qJ) ** K * dqO
    S = P_PEN + rho * R_RENT
    lam_U = LAMBDA0 * (1.0 - beta)
    pre = lam + RB * (lam_U - lam)
    e = np.exp(-THETA * p * S)
    lam_new = pre * e
    if want_der:
        Fp = e * ((1.0 - RB) - THETA * S * dp * pre)
        return lam_new, Fp, effort
    return lam_new, effort


def lam_bar_of(J, lam_bar):
    """c_J = λ̄·J·W ⇒ λ̄ = c_J/(J·W)；J=0 时两分支 q_J 相同，λ̄ 不起作用。"""
    return lam_bar


# ---------- 轨道分类器（与模型无关，供变异自证复用） ----------
def detect_period(tail, p_max=P_MAX, tol=TOL_P):
    """tail: (T, ...) 末段轨道；返回最小周期 p（无则 0）。"""
    n = tail.shape[0]
    for p in range(1, p_max + 1):
        d = np.abs(tail[p:] - tail[:-p]).max(axis=0)
        if np.all(d < tol):
            return p
    return 0


def classify_series(traj, logder, p_max=P_MAX, tol=TOL_P, lyap_chaos=LYAP_CHAOS):
    """单条轨道 → (class, period, L)。traj: (T,) ；logder: (T_LYAP,)。"""
    if not np.all(np.isfinite(traj)) or traj.min() < -1e-12 or traj.max() > 1 + 1e-12:
        return 'diverged', 0, float('nan')
    L = float(np.mean(logder))
    p = detect_period(traj[-TAIL:], p_max, tol)
    if p == 1:
        return 'fp', 1, L
    if p >= 2:
        return f'cycle{p}', p, L
    if L > lyap_chaos:
        return 'chaos', 0, L
    return 'unsettled', 0, L


def iterate(lam0, prm, T=T_TOTAL, t_lyap=T_LYAP):
    """向量化迭代。lam0: (n_ic,) 或 (n_grid, n_ic)；prm: 各参数 (n_grid,) 或标量。
    返回 traj_tail (TAIL, n_grid, n_ic), L (n_grid, n_ic), jump_frac (n_grid,n_ic), cross (n_grid,n_ic)"""
    lam0 = np.asarray(lam0, float)
    beta, alpha, rho, J, lb = [np.atleast_1d(np.asarray(prm[k], float)) for k in ('beta', 'alpha', 'rho', 'J', 'lam_bar')]
    n_grid = max(beta.size, alpha.size, rho.size, J.size, lb.size)
    for k in ('beta', 'alpha', 'rho', 'J', 'lam_bar'):
        assert np.asarray(prm[k]).size in (1, n_grid)
    lam = np.broadcast_to(lam0, (n_grid, lam0.shape[-1])).copy()
    accum = np.zeros_like(lam)
    tail = np.zeros((TAIL,) + lam.shape)
    cross = np.zeros(lam.shape, dtype=bool)   # 轨道是否曾跨越 λ̄（后 100 步）
    eff_prev = None
    for t in range(T):
        lam, Fp, effort = F_map(lam, beta[:, None], alpha[:, None], rho[:, None], J[:, None], lb[:, None], want_der=True)
        if t >= T - t_lyap:
            accum += np.log(np.maximum(np.abs(Fp), LOG_EPS))
        if t >= T - TAIL:
            tail[t - (T - TAIL)] = lam
        if t >= T - 100:
            if eff_prev is not None:
                cross |= effort != eff_prev
            eff_prev = effort
    L = accum / t_lyap
    return tail, L, cross


def classify_grid(tail, L, cross):
    n_grid, n_ic = tail.shape[1], tail.shape[2]
    cls = np.empty((n_grid, n_ic), dtype=object)
    per = np.zeros((n_grid, n_ic), int)
    Lya = np.zeros((n_grid, n_ic))
    for i in range(n_grid):
        for j in range(n_ic):
            # logder 由 tail 无法复原，传入的 L 为均值；classify_series 需要 logder 序列，这里直接用均值分类
            traj = tail[:, i, j]
            if not np.all(np.isfinite(traj)) or traj.min() < -1e-12 or traj.max() > 1 + 1e-12:
                cls[i, j], per[i, j], Lya[i, j] = 'diverged', 0, np.nan
                continue
            p = detect_period(traj)
            l = float(L[i, j])
            if p == 1:   c = 'fp'
            elif p >= 2: c = f'cycle{p}'
            elif l > LYAP_CHAOS: c = 'chaos'
            else: c = 'unsettled'
            cls[i, j], per[i, j], Lya[i, j] = c, p, l
    return cls, per, Lya


def agg_class(cls_row):
    s = sorted(set(cls_row))
    return s[0] if len(s) == 1 else 'multi:' + '+'.join(s)


# ---------- 解析不动点搜索（分支内二分，向量化） ----------
def _chunked(fn, prm, chunk=1500, **kw):
    """内存纪律：按参数组合分块调用 fn（fixed_points / monotonic_flag / double_channel_fp），拼接结果。"""
    n = np.asarray(prm['beta']).size
    outs = []
    for s in range(0, n, chunk):
        sub = {k: np.asarray(v)[s:s + chunk] for k, v in prm.items()}
        outs.append(fn(sub, **kw))
    if outs and isinstance(outs[0], list):
        return [x for o in outs for x in o]
    if outs and isinstance(outs[0], tuple):
        return tuple(np.concatenate([o[i] for o in outs]) for i in range(len(outs[0])))
    return np.concatenate(outs)


def fixed_points(prm, n=2001, bisect_iter=60):
    """对每组参数，在回潮分支 [0,λ̄) 与压制分支 [λ̄,1] 上求 g(λ)=F(λ)−λ 的符号变号根。
    返回 list of dict（每组参数一个）。"""
    beta, alpha, rho, J, lb = [np.atleast_1d(np.asarray(prm[k], float)) for k in ('beta', 'alpha', 'rho', 'J', 'lam_bar')]
    n_grid = beta.size
    gidx = np.arange(n_grid)[:, None]
    out = []
    roots_all, stable_all, branch_all, combo_all = [], [], [], []
    pos_supp = np.ones(n_grid, bool); pos_reb = np.ones(n_grid, bool)
    for br in ('supp', 'reb'):
        eff = br == 'supp'
        lo = lb if eff else np.zeros(n_grid)
        hi = np.ones(n_grid) if eff else lb
        s = np.linspace(0, 1, n)[None, :]
        lam = lo[:, None] + (hi - lo)[:, None] * s          # (n_grid, n)
        lam = np.clip(lam, 0.0, 1.0)
        Fl, _ = F_map(lam, beta[:, None], alpha[:, None], rho[:, None], J[:, None], lb[:, None], force_effort=eff)
        g = Fl - lam
        # 位型检验
        if eff: pos_supp &= np.all(g[:, 1:-1] <= 1e-12, axis=1)   # 压制分支 F<λ（端点除外）
        else:   pos_reb &= np.all(g[:, 1:-1] >= -1e-12, axis=1)
        sg = np.sign(g)
        sc = (sg[:, :-1] * sg[:, 1:] < 0) & (g[:, :-1] != 0)
        # 也捕捉网格点上恰为零的
        zero = (g == 0)
        gi, li = np.nonzero(sc)
        a = lam[gi, li]; b_ = lam[gi, li + 1]; ga = g[gi, li]
        for _ in range(bisect_iter):
            m = 0.5 * (a + b_)
            Fm, _ = F_map(m, beta[gi], alpha[gi], rho[gi], J[gi], lb[gi], force_effort=eff)
            gm = Fm - m
            left = (np.sign(gm) == np.sign(ga))
            a = np.where(left, m, a); b_ = np.where(left, b_, m); ga = np.where(left, gm, ga)
        r = 0.5 * (a + b_)
        _, Fp, _ = F_map(r, beta[gi], alpha[gi], rho[gi], J[gi], lb[gi], want_der=True, force_effort=eff)
        roots_all.append(r); stable_all.append(np.abs(Fp) < 1); branch_all.append(np.full(r.size, br)); combo_all.append(gi)
        if zero.any():
            zi, zj = np.nonzero(zero)
            roots_all.append(lam[zi, zj]); stable_all.append(np.zeros(zi.size, bool)); branch_all.append(np.full(zi.size, br + '_grid')); combo_all.append(zi)
    roots = np.concatenate(roots_all) if roots_all else np.zeros(0)
    stable = np.concatenate(stable_all) if stable_all else np.zeros(0, bool)
    brs = np.concatenate(branch_all) if branch_all else np.zeros(0, object)
    combo = np.concatenate(combo_all) if combo_all else np.zeros(0, int)
    order = np.argsort(combo, kind='stable')
    roots, stable, brs, combo = roots[order], stable[order], brs[order], combo[order]
    bounds = np.searchsorted(combo, np.arange(n_grid + 1))
    for i in range(n_grid):
        a, b = bounds[i], bounds[i + 1]
        out.append(dict(n_fp=int(b - a), fps=[float(x) for x in roots[a:b]], stable=[bool(x) for x in stable[a:b]],
                        branch=[str(x) for x in brs[a:b]],
                        pos_supp_ok=bool(pos_supp[i]), pos_reb_ok=bool(pos_reb[i])))
    return out


def monotonic_flag(prm, n=2001):
    """F' 在 (0,1) 上符号：返回 'decreasing' / 'increasing' / 'nonmono'（每组参数）。"""
    beta, alpha, rho, J, lb = [np.atleast_1d(np.asarray(prm[k], float)) for k in ('beta', 'alpha', 'rho', 'J', 'lam_bar')]
    lam = np.linspace(1e-6, 1 - 1e-9, n)[None, :] * np.ones((beta.size, 1))
    _, Fp, _ = F_map(lam, beta[:, None], alpha[:, None], rho[:, None], J[:, None], lb[:, None], want_der=True)
    neg = np.all(Fp < 0, axis=1); pos = np.all(Fp > 0, axis=1)
    return np.where(neg, 'decreasing', np.where(pos, 'increasing', 'nonmono'))


def double_channel_fp(prm, n=2001, bisect_iter=60):
    """双通道版（审计努力外生维持 = 强制 effort，全域 [0,1] 连续）的不动点 λ_s*。
    返回 (n_fp, 最小根, 根是否稳定)。用于检验「全回路不动点消失 ⇔ λ_s* 跌破 λ̄ 且回潮分支无根」。"""
    beta, alpha, rho, J, lb = [np.atleast_1d(np.asarray(prm[k], float)) for k in ('beta', 'alpha', 'rho', 'J', 'lam_bar')]
    n_grid = beta.size
    lam = (np.arange(n) + 0.5) / n
    lam = lam[None, :] * np.ones((n_grid, 1))
    Fl, _ = F_map(lam, beta[:, None], alpha[:, None], rho[:, None], J[:, None], lb[:, None], force_effort=True)
    g = Fl - lam
    sg = np.sign(g)
    sc = sg[:, :-1] * sg[:, 1:] < 0
    gi, li = np.nonzero(sc)
    a = lam[gi, li]; b_ = lam[gi, li + 1]; ga = g[gi, li]
    for _ in range(bisect_iter):
        m = 0.5 * (a + b_)
        Fm, _ = F_map(m, beta[gi], alpha[gi], rho[gi], J[gi], lb[gi], force_effort=True)
        gm = Fm - m
        left = np.sign(gm) == np.sign(ga)
        a = np.where(left, m, a); b_ = np.where(left, b_, m); ga = np.where(left, gm, ga)
    r = 0.5 * (a + b_)
    _, Fp, _ = F_map(r, beta[gi], alpha[gi], rho[gi], J[gi], lb[gi], want_der=True, force_effort=True)
    n_fp = np.bincount(gi, minlength=n_grid)
    rmin = np.full(n_grid, np.nan); stab = np.zeros(n_grid, bool); any_stab = np.zeros(n_grid, bool)
    for k in range(r.size):
        i = gi[k]
        if np.isnan(rmin[i]) or r[k] < rmin[i]: rmin[i] = r[k]; stab[i] = abs(Fp[k]) < 1
        any_stab[i] |= abs(Fp[k]) < 1
    return n_fp, rmin, stab, any_stab


# ---------- SVG 相图 ----------
def phase_svg(path, xs, ys, cls_codes, code_color, code_label, xlabel, ylabel, title, sub):
    n_x, n_y = len(xs), len(ys)
    cell = 4; ml, mr, mt, mb = 90, 20, 50, 60
    W, H = ml + n_x * cell + mr, mt + n_y * cell + mb
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="12">',
             f'<rect width="{W}" height="{H}" fill="white"/>',
             f'<text x="{ml}" y="20" font-size="14" font-weight="bold">{title}</text>',
             f'<text x="{ml}" y="38" font-size="11" fill="#444">{sub}</text>']
    # 背景网格（无数据=浅灰）
    parts.append(f'<rect x="{ml}" y="{mt}" width="{n_x*cell}" height="{n_y*cell}" fill="#eee"/>')
    # 按颜色分组输出 rect，减小体积
    by_color = {}
    for iy in range(n_y):
        for ix in range(n_x):
            c = cls_codes[iy, ix]
            by_color.setdefault(c, []).append((ix, iy))
    for code, cells in by_color.items():
        col = code_color.get(code, '#000')
        rects = ''.join(f'<rect x="{ml+ix*cell}" y="{mt+(n_y-1-iy)*cell}" width="{cell}" height="{cell}"/>' for ix, iy in cells)
        parts.append(f'<g fill="{col}">{rects}</g>')
    # 坐标轴
    parts.append(f'<rect x="{ml}" y="{mt}" width="{n_x*cell}" height="{n_y*cell}" fill="none" stroke="black"/>')
    for frac in (0, 0.25, 0.5, 0.75, 1.0):
        xv = xs[0] + frac * (xs[-1] - xs[0]); yv = ys[0] + frac * (ys[-1] - ys[0])
        xp = ml + frac * n_x * cell; yp = mt + (1 - frac) * n_y * cell
        parts.append(f'<line x1="{xp:.1f}" y1="{mt+n_y*cell}" x2="{xp:.1f}" y2="{mt+n_y*cell+4}" stroke="black"/>')
        parts.append(f'<text x="{xp:.1f}" y="{mt+n_y*cell+18}" text-anchor="middle">{xv:.3g}</text>')
        parts.append(f'<line x1="{ml-4}" y1="{yp:.1f}" x2="{ml}" y2="{yp:.1f}" stroke="black"/>')
        parts.append(f'<text x="{ml-6}" y="{yp+4:.1f}" text-anchor="end">{yv:.3g}</text>')
    parts.append(f'<text x="{ml+n_x*cell/2}" y="{H-8}" text-anchor="middle">{xlabel}</text>')
    parts.append(f'<text x="14" y="{mt+n_y*cell/2}" text-anchor="middle" transform="rotate(-90 14 {mt+n_y*cell/2})">{ylabel}</text>')
    # 图例
    lx = ml + n_x * cell + 10
    for k, (code, lab) in enumerate(code_label.items()):
        parts.append(f'<rect x="{lx}" y="{mt+k*18}" width="10" height="10" fill="{code_color[code]}"/>')
        parts.append(f'<text x="{lx+14}" y="{mt+k*18+10}" font-size="10">{lab}</text>')
    parts.append('</svg>')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(parts))


CODE_COLOR = {'fp': '#1f77b4', 'cycle': '#d62728', 'cycle2': '#ff7f0e', 'cycle3': '#9467bd', 'cycle4': '#8c564b',
              'chaos': '#000000', 'unsettled': '#999999', 'multi': '#2ca02c', 'diverged': '#e377c2'}


def collapse_class(c):
    """cycleN → 'cycleN'（N≤4）否则 'cycle'；multi:* 若含 cycle → 'multi'。"""
    if c.startswith('multi:'): return 'multi'
    if c.startswith('cycle'):
        n = c[5:]
        return c if n in ('2', '3', '4') else 'cycle'
    return c


# ---------- 变异自证 ----------
def selftest():
    res = {}
    # M1 论文显式反例映射：λ̄=0.14，压制 0.5λ，回潮 0.9 → 应判 cycle4、L<0
    lam = 0.99; tr = []
    for t in range(T_TOTAL):
        tr.append(lam); lam = 0.5 * lam if lam >= 0.14 else 0.9
    tr = np.array(tr)
    logder = np.where(tr[T_TOTAL - T_LYAP:] >= 0.14, np.log(0.5), np.log(1e-300))  # 回潮分支常值映射导数 0
    c, p, L = classify_series(tr, logder)
    res['M1_paper_counterexample_is_cycle4'] = dict(got=[c, p], ok=(c == 'cycle4' and sorted(set(np.round(tr[-4:], 10))) == sorted([0.9, 0.45, 0.225, 0.1125])))
    # M2 常值映射 → fp
    tr = np.full(T_TOTAL, 0.3); c, p, L = classify_series(tr, np.full(T_LYAP, -50.0))
    res['M2_constant_map_is_fp'] = dict(got=[c, p], ok=(c == 'fp'))
    # M3 逻辑斯蒂 r=3.5 → cycle4；r=3.9 → chaos (L>0)
    for r, exp in ((3.5, 'cycle4'), (3.9, 'chaos')):
        x = 0.2; tr = []; ld = []
        for t in range(T_TOTAL):
            tr.append(x); d = r * (1 - 2 * x); x = r * x * (1 - x)
            if t >= T_TOTAL - T_LYAP: ld.append(np.log(abs(d)))
        c, p, L = classify_series(np.array(tr), np.array(ld))
        res[f'M3_logistic_{r}'] = dict(got=[c, p, round(L, 4)], ok=(c == exp))
    # M4 解析不动点：论文反例结构 → 0 个不动点；回潮分支改为 0.1 → 1 个（λ*=0.1）
    #    注意：须在分支内数符号变号；跨 λ̄ 跳变处的变号不是根（这正是 R8T1.jump_map_no_fp 的机理）
    def paper_fp(Fs, Fr, lb=0.14, branchwise=True):
        xs = (np.arange(200000) + 0.5) / 200000   # 偏移网格，避免格点恰在根上使 sign=0
        gs = Fs(xs[xs >= lb]) - xs[xs >= lb]; gr = Fr(xs[xs < lb]) - xs[xs < lb]
        if branchwise:
            return int(np.sum(np.sign(gr[1:]) * np.sign(gr[:-1]) < 0) + np.sum(np.sign(gs[1:]) * np.sign(gs[:-1]) < 0))
        g = np.where(xs >= lb, Fs(xs) - xs, Fr(xs) - xs); sg = np.sign(g)
        return int(np.sum(sg[1:] * sg[:-1] < 0))
    n_a = paper_fp(lambda x: 0.5 * x, lambda x: 0.9 * np.ones_like(x))
    res['M4a_paper_map_no_fixed_point'] = dict(got=n_a, naive_sign_change_count=paper_fp(lambda x: 0.5 * x, lambda x: 0.9 * np.ones_like(x), branchwise=False), ok=(n_a == 0))
    res['M4b_paper_map_with_low_rebound_has_fp'] = dict(got=paper_fp(lambda x: 0.5 * x, lambda x: 0.1 * np.ones_like(x)), ok=(paper_fp(lambda x: 0.5 * x, lambda x: 0.1 * np.ones_like(x)) == 1))
    # M5 跳变幅度 J→0 时解析求根与迭代分类一致：有稳定不动点 ⇒ 迭代到 fp
    prm = dict(beta=np.array([0.2, 0.6, 0.85]), alpha=np.array([0.0, 0.2, 0.4]), rho=np.array([0.2, 0.5, 0.9]),
               J=np.zeros(3), lam_bar=np.full(3, 0.14))
    tail, L, cross = iterate(ICS, prm); cls, per, Lya = classify_grid(tail, L, cross)
    fps = fixed_points(prm)
    agree = all((agg_class(cls[i]) == 'fp') == (any(f['stable']) and f['n_fp'] >= 1) for i, f in enumerate(fps))
    no_cross = not cross.any()
    res['M5_J0_iter_matches_analytic_fp'] = dict(iter=[agg_class(cls[i]) for i in range(3)], analytic=[(f['n_fp'], f['stable']) for f in fps], no_branch_crossing=bool(no_cross), ok=bool(agree and no_cross))
    # M6 审计者方向翻转（λ<λ̄ 才努力）→ 结果必须改变（管线对 IC 方向敏感）
    prm = dict(beta=np.array([0.2]), alpha=np.array([0.1]), rho=np.array([0.5]), J=np.array([0.3]), lam_bar=np.array([0.14]))
    tail_a, L_a, _ = iterate(ICS, prm); cls_a, _, _ = classify_grid(tail_a, L_a, None)
    lam = np.broadcast_to(ICS, (1, ICS.size)).copy(); flip = []
    for t in range(T_TOTAL):
        lam2, Fp, _ = F_map(lam, 0.2, 0.1, 0.5, 0.3, 0.14, want_der=True, force_effort=lam < 0.14); lam = lam2
    tail_b = np.repeat(lam[None, :], TAIL, axis=0)
    # 需完整轨道分类：重跑并保存末段
    lam = np.broadcast_to(ICS, (1, ICS.size)).copy(); acc = np.zeros_like(lam); tb = np.zeros((TAIL, 1, ICS.size))
    for t in range(T_TOTAL):
        lam, Fp, _ = F_map(lam, 0.2, 0.1, 0.5, 0.3, 0.14, want_der=True, force_effort=lam < 0.14)
        if t >= T_TOTAL - T_LYAP: acc += np.log(np.maximum(np.abs(Fp), LOG_EPS))
        if t >= T_TOTAL - TAIL: tb[t - (T_TOTAL - TAIL)] = lam
    cls_b, _, _ = classify_grid(tb, acc / T_LYAP, None)
    res['M6_flipped_auditor_direction_changes_result'] = dict(normal=agg_class(cls_a[0]), flipped=agg_class(cls_b[0]), ok=(agg_class(cls_a[0]) != agg_class(cls_b[0]) or np.abs(tail_a[-1, 0] - tb[-1, 0]).max() > 1e-6))
    # M7 确定性/顺序无关：子集乱序重跑结果一致
    prm = dict(beta=np.full(4, 0.3), alpha=np.array([0.05, 0.15, 0.25, 0.35]), rho=np.full(4, 0.5), J=np.full(4, 0.3), lam_bar=np.full(4, 0.14))
    tail1, L1, _ = iterate(ICS, prm); c1, _, _ = classify_grid(tail1, L1, None)
    perm = [3, 1, 0, 2]
    prm2 = {k: v[perm] for k, v in prm.items()}
    tail2, L2, _ = iterate(ICS, prm2); c2, _, _ = classify_grid(tail2, L2, None)
    inv = np.argsort(perm)
    res['M7_permutation_invariance'] = dict(ok=bool(np.array_equal(c1, c2[inv])))
    # M8 Lyapunov 符号与线性化一致性：对迭代收敛到 fp 的样本，|L| 应等于 log|F'(λ*)|
    prm = dict(beta=np.array([0.3]), alpha=np.array([0.1]), rho=np.array([0.5]), J=np.array([0.0]), lam_bar=np.array([0.14]))
    tail, L, _ = iterate(ICS, prm); cls, _, Lya = classify_grid(tail, L, None)
    lamstar = tail[-1, 0, 0]
    _, Fp, _ = F_map(lamstar, 0.3, 0.1, 0.5, 0.0, 0.14, want_der=True)
    res['M8_lyapunov_equals_linearization_at_fp'] = dict(L=float(Lya[0, 0]), log_abs_Fp=float(np.log(abs(Fp))), ok=bool(abs(Lya[0, 0] - np.log(abs(Fp))) < 1e-6))
    res['ALL_OK'] = all(bool(v['ok']) for k, v in res.items() if k != 'ALL_OK')
    for k in res:
        if isinstance(res[k], dict) and 'ok' in res[k]:
            res[k]['ok'] = bool(res[k]['ok'])
    return res


# ---------- 主流程 ----------
def main():
    t_start = time.time()
    rng = np.random.default_rng(SEED)  # 仅用于随机参数子集抽样；动力学本身无噪声
    log = {}

    # ===== 1. 主网格 (β, α, ρ, J) 10×10×10×10 = 10^4，λ̄ = 0.14（论文数值例） =====
    beta_g = np.linspace(0.0, 0.9, 10); alpha_g = np.linspace(0.0, 0.5, 10)
    rho_g = np.linspace(0.0, 1.0, 10); J_g = np.linspace(0.0, 0.5, 10)
    LAM_BAR_MAIN = 0.14
    B, A, Rho, Jj = np.meshgrid(beta_g, alpha_g, rho_g, J_g, indexing='ij')
    prm = dict(beta=B.ravel(), alpha=A.ravel(), rho=Rho.ravel(), J=Jj.ravel(), lam_bar=np.full(B.size, LAM_BAR_MAIN))
    t0 = time.time()
    tail, L, cross = iterate(ICS, prm)
    cls, per, Lya = classify_grid(tail, L, cross)
    t_iter = time.time() - t0
    t0 = time.time()
    fps = _chunked(fixed_points, prm)
    mono = _chunked(monotonic_flag, prm)
    dc_n, dc_root, dc_stab, dc_any_stab = _chunked(double_channel_fp, prm)
    t_fp = time.time() - t0
    jump_active = cross.any(axis=1)
    nofp_mask = np.array([f['n_fp'] == 0 for f in fps])
    # 「不动点消失」机理检验：双通道不动点 λ_s* 跌破 λ̄ 且回潮分支无根
    nofp_explained = nofp_mask & (dc_n >= 1) & (dc_root < LAM_BAR_MAIN)
    nofp_with_dc_root_above = nofp_mask & (dc_n >= 1) & (dc_root >= LAM_BAR_MAIN)
    nofp_without_dc_root = nofp_mask & (dc_n == 0)
    # 落盘
    with open(os.path.join(OUT, 'attractor_map.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['beta', 'alpha', 'rho', 'J', 'lam_U', 'lam_bar', 'class_agg', 'n_distinct_classes', 'period_min', 'period_max',
                    'L_min', 'L_max', 'jump_active_any_ic', 'n_fp_analytic', 'n_fp_stable', 'fp_values', 'fp_stable', 'fp_branch',
                    'dc_n_fp', 'dc_fp_min', 'dc_fp_stable', 'nofp_explained_by_dc_below_lambar',
                    'pos_supp_ok', 'pos_reb_ok', 'F_monotone'] + [f'class_ic{j}' for j in range(ICS.size)])
        for i in range(B.size):
            w.writerow([f'{prm["beta"][i]:.4f}', f'{prm["alpha"][i]:.4f}', f'{prm["rho"][i]:.4f}', f'{prm["J"][i]:.4f}',
                        f'{LAMBDA0*(1-prm["beta"][i]):.4f}', LAM_BAR_MAIN, agg_class(cls[i]), len(set(cls[i])),
                        int(per[i].min()), int(per[i].max()), f'{np.nanmin(Lya[i]):.6f}', f'{np.nanmax(Lya[i]):.6f}',
                        int(jump_active[i]), fps[i]['n_fp'], int(sum(fps[i]['stable'])),
                        ';'.join(f'{x:.6f}' for x in fps[i]['fps']), ';'.join(str(int(x)) for x in fps[i]['stable']),
                        ';'.join(fps[i]['branch']), int(dc_n[i]), f'{dc_root[i]:.6f}', int(dc_stab[i]), int(nofp_explained[i]),
                        int(fps[i]['pos_supp_ok']), int(fps[i]['pos_reb_ok']), mono[i]]
                       + list(cls[i]))
    # 汇总
    cc = np.array([collapse_class(agg_class(c)) for c in cls])
    dist = {k: int(np.sum(cc == k)) for k in sorted(set(cc))}
    dist_j0 = {k: int(np.sum(cc[prm['J'] == 0] == k)) for k in sorted(set(cc[prm['J'] == 0]))}
    dist_jpos = {k: int(np.sum(cc[prm['J'] > 0] == k)) for k in sorted(set(cc[prm['J'] > 0]))}
    periods = sorted(set(int(x) for i in range(per.shape[0]) for x in per[i] if x >= 2))
    n_fp_exists = sum(1 for f in fps if f['n_fp'] >= 1)
    n_fp_stable = sum(1 for f in fps if any(f['stable']))
    n_multi_fp = sum(1 for f in fps if f['n_fp'] >= 2)
    nofp_but_iter_fp = sum(1 for i in range(B.size) if fps[i]['n_fp'] == 0 and agg_class(cls[i]) == 'fp')
    fp_stable_but_not_iter = sum(1 for i in range(B.size) if any(fps[i]['stable']) and 'fp' not in set(cls[i]))
    pos_ok_both = sum(1 for f in fps if f['pos_supp_ok'] and f['pos_reb_ok'])
    # 无不动点区 → 吸引子类型分布
    nofp_idx = [i for i in range(B.size) if fps[i]['n_fp'] == 0]
    dist_nofp = {k: int(np.sum(np.array([collapse_class(agg_class(cls[i])) for i in nofp_idx]) == k)) for k in sorted(set(collapse_class(agg_class(cls[i])) for i in nofp_idx))} if nofp_idx else {}
    # 周期轨统计：按 J 分层
    by_J = {}
    for jv in J_g:
        m = prm['J'] == jv
        sub = np.array([collapse_class(agg_class(c)) for c in cls[m]])
        by_J[f'{jv:.3f}'] = {k: int(np.sum(sub == k)) for k in sorted(set(sub))}
    by_beta = {}
    for bv in beta_g:
        m = prm['beta'] == bv
        sub = np.array([collapse_class(agg_class(c)) for c in cls[m]])
        by_beta[f'{bv:.3f}'] = {k: int(np.sum(sub == k)) for k in sorted(set(sub))}
    log['main_grid'] = dict(n=B.size, ics=list(ICS), lam_bar=LAM_BAR_MAIN, t_iter_s=t_iter, t_fp_s=t_fp,
                            class_dist=dist, class_dist_J0=dist_j0, class_dist_Jpos=dist_jpos,
                            periods_observed=periods, n_fp_exists=n_fp_exists, n_fp_stable=n_fp_stable, n_fp_ge2=n_multi_fp,
                            nofp_but_iter_fp=nofp_but_iter_fp, fp_stable_but_not_iterated=fp_stable_but_not_iter,
                            pos_premise_both_ok=pos_ok_both, pos_supp_fail=int(sum(1 for f in fps if not f['pos_supp_ok'])),
                            pos_reb_fail=int(sum(1 for f in fps if not f['pos_reb_ok'])),
                            monotone_dist={k: int(np.sum(mono == k)) for k in sorted(set(mono))},
                            nofp_attractor_dist=dist_nofp, by_J=by_J, by_beta=by_beta,
                            unsettled=int(np.sum(cc == 'unsettled')), chaos=int(np.sum(cc == 'chaos')),
                            nofp_explained_by_dc_root_below_lambar=int(nofp_explained.sum()),
                            nofp_with_dc_root_above_lambar=int(nofp_with_dc_root_above.sum()),
                            nofp_without_dc_root=int(nofp_without_dc_root.sum()),
                            nofp_but_dc_root_above=int(np.sum(nofp_mask & (dc_n >= 1) & (dc_root >= LAM_BAR_MAIN))),
                            fp_exists_but_dc_root_below_lambar=int(np.sum(~nofp_mask & (dc_n >= 1) & (dc_root < LAM_BAR_MAIN))),
                            dc_n_fp_hist={str(k): int(np.sum(dc_n == k)) for k in sorted(set(dc_n))},
                            dc_stable=int(dc_any_stab.sum()))
    print('main grid done', time.time() - t_start, 's'); print(json.dumps({k: v for k, v in log['main_grid'].items() if k not in ('by_J', 'by_beta')}, ensure_ascii=False))

    # ===== 1b. 诊断：未定型/多吸引子/稳定不动点未被迭代到达 的组合 → 延长至 2×10^4 步，周期检测上限 1024 =====
    diag_idx = [i for i in range(B.size) if any(c == 'unsettled' for c in cls[i]) or agg_class(cls[i]).startswith('multi')
                or (any(fps[i]['stable']) and 'fp' not in set(cls[i]))]
    diag_rows = []
    if diag_idx:
        prmd = {k: prm[k][diag_idx] for k in prm}
        lam = np.broadcast_to(ICS, (len(diag_idx), ICS.size)).copy()
        acc = np.zeros_like(lam); tb = []; Ld = np.zeros_like(lam)
        TD, TD_L = 20000, 2000
        for t in range(TD):
            lam, Fp, _ = F_map(lam, prmd['beta'][:, None], prmd['alpha'][:, None], prmd['rho'][:, None], prmd['J'][:, None], prmd['lam_bar'][:, None], want_der=True)
            if t >= TD - TD_L: Ld += np.log(np.maximum(np.abs(Fp), LOG_EPS))
            if t >= TD - 2048: tb.append(lam.copy())
        tb = np.array(tb); Ld /= TD_L
        for ii, i in enumerate(diag_idx):
            for j in range(ICS.size):
                p = detect_period(tb[:, ii, j], p_max=1024)
                c = 'fp' if p == 1 else (f'cycle{p}' if p >= 2 else ('chaos' if Ld[ii, j] > LYAP_CHAOS else 'unsettled'))
                diag_rows.append([i, j, cls[i, j], c, p, f'{Ld[ii, j]:.6f}', f'{tb[-1, ii, j]:.6f}', f'{tb[:, ii, j].min():.6f}', f'{tb[:, ii, j].max():.6f}', int(fps[i]['n_fp']), ';'.join(f'{x:.6f}' for x in fps[i]['fps'])])
        with open(os.path.join(OUT, 'diagnosis_long_run.csv'), 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f); w.writerow(['grid_index', 'ic_index', 'class_T1000', 'class_T20000', 'period', 'L', 'lam_final', 'lam_min_tail', 'lam_max_tail', 'n_fp_analytic', 'fp_values'])
            w.writerows(diag_rows)
        from collections import Counter
        log['diagnosis_long_run'] = dict(n_combos=len(diag_idx), n_rows=len(diag_rows), class_T20000=dict(Counter(r[3] for r in diag_rows)),
                                         periods=sorted(set(r[4] for r in diag_rows)), L_pos=int(sum(1 for r in diag_rows if float(r[5]) > 0)),
                                         unsettled_remaining=int(sum(1 for r in diag_rows if r[3] == 'unsettled')))
    else:
        log['diagnosis_long_run'] = dict(n_combos=0)
    print('diag done', time.time() - t_start, 's', log['diagnosis_long_run'])

    # ===== 2. 无跳变基线（J=0）× 随机 2000 组 (β,α,ρ)，验证「连续复合映射不动点至多一个」在单调前提下成立 =====
    rb_ = rng.uniform(0, 0.9, 2000); ra_ = rng.uniform(0, 0.5, 2000); rr_ = rng.uniform(0, 1, 2000)
    prm0 = dict(beta=rb_, alpha=ra_, rho=rr_, J=np.zeros(2000), lam_bar=np.full(2000, LAM_BAR_MAIN))
    fps0 = _chunked(fixed_points, prm0); mono0 = _chunked(monotonic_flag, prm0)
    tail0, L0, cross0 = iterate(ICS, prm0); cls0, per0, Lya0 = classify_grid(tail0, L0, cross0)
    n0 = np.array([f['n_fp'] for f in fps0]); st0 = np.array([any(f['stable']) for f in fps0])
    mono_dec = mono0 == 'decreasing'
    it_fp = np.array([agg_class(c) == 'fp' for c in cls0])
    log['baseline_J0_random'] = dict(n=2000, n_fp_hist={str(k): int(np.sum(n0 == k)) for k in sorted(set(n0))},
                                     decreasing=int(mono_dec.sum()), increasing=int(np.sum(mono0 == 'increasing')), nonmono=int(np.sum(mono0 == 'nonmono')),
                                     dec_with_le1_fp=int(np.sum((n0 <= 1)[mono_dec])), dec_total=int(mono_dec.sum()),
                                     dec_2fp=int(np.sum((n0 >= 2) & mono_dec)), nondec_2fp=int(np.sum((n0 >= 2) & ~mono_dec)),
                                     iter_fp_and_analytic_stable_fp_agree=int(np.sum(it_fp == st0)), cross_any=bool(cross0.any()))
    # 存在性检验：递减连续映射 F(0)>0 且 F(1)<1 ⇒ 存在
    F0, _ = F_map(np.zeros(2000), rb_, ra_, rr_, np.zeros(2000), np.full(2000, LAM_BAR_MAIN)); F1, _ = F_map(np.ones(2000), rb_, ra_, rr_, np.zeros(2000), np.full(2000, LAM_BAR_MAIN))
    exists_pred = (F0 > 0) & (F1 < 1)
    log['baseline_J0_random']['dec_exists_pred_match'] = int(np.sum((n0 >= 1) == exists_pred[mono_dec])) if mono_dec.sum() else 0
    with open(os.path.join(OUT, 'baseline_J0_random.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(['beta', 'alpha', 'rho', 'lam_bar', 'F_monotone', 'n_fp', 'fps', 'stable', 'class_agg', 'L_min', 'L_max'])
        for i in range(2000):
            w.writerow([f'{rb_[i]:.5f}', f'{ra_[i]:.5f}', f'{rr_[i]:.5f}', LAM_BAR_MAIN, mono0[i], n0[i], ';'.join(f'{x:.6f}' for x in fps0[i]['fps']), ';'.join(str(int(x)) for x in fps0[i]['stable']), agg_class(cls0[i]), f'{np.nanmin(Lya0[i]):.6f}', f'{np.nanmax(Lya0[i]):.6f}'])
    print('baseline done', time.time() - t_start, 's')

    # ===== 3. 相图切片（λ̄ × J），参考 (β,α,ρ) = (0.3, 0.1, 0.5) =====
    n1 = 160
    lb_ax = np.linspace(0.02, 0.60, n1); J_ax = np.linspace(0.0, 0.5, n1)
    LB, JJ = np.meshgrid(lb_ax, J_ax, indexing='ij')
    prmp = dict(beta=np.full(LB.size, 0.3), alpha=np.full(LB.size, 0.1), rho=np.full(LB.size, 0.5), J=JJ.ravel(), lam_bar=LB.ravel())
    tailp, Lp, crossp = iterate(ICS_PHASE, prmp); clsp, perp, Lyap = classify_grid(tailp, Lp, crossp)
    fpsp = _chunked(fixed_points, prmp)
    aggp = np.array([agg_class(c) for c in clsp]); ccp = np.array([collapse_class(c) for c in aggp])
    with open(os.path.join(OUT, 'phase_slice_lambar_J.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(['lam_bar', 'J', 'class_agg', 'collapsed', 'L_min', 'L_max', 'n_fp_analytic', 'n_fp_stable', 'fp_values', 'pos_supp_ok', 'pos_reb_ok'])
        for i in range(LB.size):
            w.writerow([f'{LB.ravel()[i]:.4f}', f'{JJ.ravel()[i]:.4f}', aggp[i], ccp[i], f'{np.nanmin(Lyap[i]):.6f}', f'{np.nanmax(Lyap[i]):.6f}', fpsp[i]['n_fp'], int(sum(fpsp[i]['stable'])), ';'.join(f'{x:.6f}' for x in fpsp[i]['fps']), int(fpsp[i]['pos_supp_ok']), int(fpsp[i]['pos_reb_ok'])])
    # 存在性/稳定性区图：code ∈ {none, stable, unstable, mixed}
    ex = np.array(['none' if f['n_fp'] == 0 else ('stable' if all(f['stable']) else ('unstable' if not any(f['stable']) else 'mixed')) for f in fpsp])
    with open(os.path.join(OUT, 'phase_slice_lambar_J_fp_region.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(['lam_bar', 'J', 'fp_region'])
        for i in range(LB.size): w.writerow([f'{LB.ravel()[i]:.4f}', f'{JJ.ravel()[i]:.4f}', ex[i]])
    print('phase slice done', time.time() - t_start, 's')

    # ===== 4. 相图切片（β × λ̄），J = 0.3 =====
    beta_ax = np.linspace(0.0, 0.9, n1)
    Bb, LBb = np.meshgrid(beta_ax, lb_ax, indexing='ij')
    prmq = dict(beta=Bb.ravel(), alpha=np.full(Bb.size, 0.1), rho=np.full(Bb.size, 0.5), J=np.full(Bb.size, 0.3), lam_bar=LBb.ravel())
    tailq, Lq, crossq = iterate(ICS_PHASE, prmq); clsq, perq, Lyq = classify_grid(tailq, Lq, crossq)
    fpsq = _chunked(fixed_points, prmq)
    aggq = np.array([agg_class(c) for c in clsq]); ccq = np.array([collapse_class(c) for c in aggq])
    with open(os.path.join(OUT, 'phase_slice_beta_lambar.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(['beta', 'lam_U', 'lam_bar', 'class_agg', 'collapsed', 'L_min', 'L_max', 'n_fp_analytic', 'n_fp_stable', 'fp_values', 'pos_supp_ok', 'pos_reb_ok'])
        for i in range(Bb.size):
            w.writerow([f'{Bb.ravel()[i]:.4f}', f'{LAMBDA0*(1-Bb.ravel()[i]):.4f}', f'{LBb.ravel()[i]:.4f}', aggq[i], ccq[i], f'{np.nanmin(Lyq[i]):.6f}', f'{np.nanmax(Lyq[i]):.6f}', fpsq[i]['n_fp'], int(sum(fpsq[i]['stable'])), ';'.join(f'{x:.6f}' for x in fpsq[i]['fps']), int(fpsq[i]['pos_supp_ok']), int(fpsq[i]['pos_reb_ok'])])
    exq = np.array(['none' if f['n_fp'] == 0 else ('stable' if all(f['stable']) else ('unstable' if not any(f['stable']) else 'mixed')) for f in fpsq])
    with open(os.path.join(OUT, 'phase_slice_beta_lambar_fp_region.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f); w.writerow(['beta', 'lam_bar', 'fp_region'])
        for i in range(Bb.size): w.writerow([f'{Bb.ravel()[i]:.4f}', f'{LBb.ravel()[i]:.4f}', exq[i]])
    print('phase slice 2 done', time.time() - t_start, 's')

    # ===== 5. SVG =====
    codes = ['fp', 'cycle2', 'cycle3', 'cycle4', 'cycle', 'chaos', 'multi', 'unsettled', 'diverged']
    labels = {'fp': '不动点 (|F\'|<1 收敛)', 'cycle2': '周期 2', 'cycle3': '周期 3', 'cycle4': '周期 4', 'cycle': '周期 5–64', 'chaos': '混沌 (L>0)', 'multi': '多吸引子(初值依赖)', 'unsettled': '未定型', 'diverged': '发散'}
    shp = (n1, n1)
    phase_svg(os.path.join(OUT, 'phase_lambar_J.svg'), lb_ax, J_ax, ccp.reshape(shp).T[::-1], CODE_COLOR, labels,
              'λ̄ (审计可持续性阈值)', 'J = q_J^e − q_J^l (审计者 IC 跳变幅度)',
              'A-3 全回路吸引子相图（迭代+Lyapunov）', f'固定 β=0.3, α=0.1, ρ=0.5；形状 θ={THETA}, r_b={RB}, k={K:g}, q_J^e={QJE}, b_O={B_O}, L_D−C_O={LDC:g}, P={P_PEN}, R={R_RENT}；实验假设更新规则，非论文既定')
    fp_col = {'none': '#eeeeee', 'stable': '#1f77b4', 'unstable': '#ff7f0e', 'mixed': '#2ca02c'}
    fp_lab = {'none': '无不动点', 'stable': '存在且稳定', 'unstable': '存在但不稳定', 'mixed': '≥2 个，稳定性混合'}
    phase_svg(os.path.join(OUT, 'phase_lambar_J_fp_region.svg'), lb_ax, J_ax, ex.reshape(shp).T[::-1], fp_col, fp_lab,
              'λ̄', 'J', 'A-3 不动点存在性/线性化稳定性区（解析求根）', f'固定 β=0.3, α=0.1, ρ=0.5；c_J=λ̄·J·W')
    phase_svg(os.path.join(OUT, 'phase_beta_lambar.svg'), beta_ax, lb_ax, ccq.reshape(shp).T[::-1], CODE_COLOR, labels,
              'β (合规成本；λ_U=0.9(1−β))', 'λ̄', 'A-3 全回路吸引子相图（β × λ̄）', f'固定 α=0.1, ρ=0.5, J=0.3；形状常数同上；实验假设更新规则，非论文既定')
    phase_svg(os.path.join(OUT, 'phase_beta_lambar_fp_region.svg'), beta_ax, lb_ax, exq.reshape(shp).T[::-1], fp_col, fp_lab,
              'β', 'λ̄', 'A-3 不动点存在性/线性化稳定性区（β × λ̄）', '固定 α=0.1, ρ=0.5, J=0.3')
    log['phase_lambar_J'] = dict(n=n1 * n1, dist={k: int(np.sum(ccp == k)) for k in sorted(set(ccp))}, fp_region={k: int(np.sum(ex == k)) for k in sorted(set(ex))},
                                 periods=sorted(set(int(x) for i in range(perp.shape[0]) for x in perp[i] if x >= 2)))
    log['phase_beta_lambar'] = dict(n=n1 * n1, dist={k: int(np.sum(ccq == k)) for k in sorted(set(ccq))}, fp_region={k: int(np.sum(exq == k)) for k in sorted(set(exq))},
                                    periods=sorted(set(int(x) for i in range(perq.shape[0]) for x in perq[i] if x >= 2)))

    # ===== 6. 变异自证 =====
    st = selftest()
    log['selftest'] = st
    print('selftest', json.dumps(st, ensure_ascii=False))

    log['seed'] = SEED; log['runtime_s'] = time.time() - t_start
    log['constants'] = dict(K=K, QJE=QJE, B_O=B_O, LDC=LDC, P=P_PEN, R=R_RENT, THETA=THETA, RB=RB, LAMBDA0=LAMBDA0, W=W_AUD,
                            T=T_TOTAL, T_LYAP=T_LYAP, P_MAX=P_MAX, TOL_P=TOL_P, LYAP_CHAOS=LYAP_CHAOS)
    with open(os.path.join(OUT, 'run_log.json'), 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=1, default=str)
    with open(os.path.join(OUT, 'seed.json'), 'w') as f:
        json.dump(dict(seed=SEED, rng_use='baseline_J0_random 参数子集 (β,α,ρ) 各 2000 点；动力学无噪声'), f)
    print('TOTAL', log['runtime_s'], 's')


if __name__ == '__main__':
    main()
