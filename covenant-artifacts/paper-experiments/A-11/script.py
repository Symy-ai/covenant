#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-11（盘点 X23 / FP6）：策展行为从众传递的临界质量特征——三类采纳动态下的 (ν, a) 参数相图。

D0 复制动态（论文 T7/R-7 原方程 ẋ = x(1−x)Δ(x)，Δ(x)=a+(ν+c)x，a=μGα−κ，c=μGβφ/N_labs）
D1 logit 最佳响应＋创新（连续时间 tau-leap 有限种群；选择噪声 η，种群 N）
D2 传染病式 Allee 传染（高阶接触 ν x²(1−x)；放弃率 γ=max(−a,0)；自发采纳 s=max(a,0)+s₀；tau-leap 有限种群）

单进程 numpy 向量化；固定种子；产物 CSV＋手写 SVG。只写本目录。
"""
import numpy as np, json, time, hashlib, csv, math, sys, platform
from pathlib import Path

OUT = Path(__file__).resolve().parent
T_START = time.time()
SEED = 20261223
rng = np.random.default_rng(SEED)

# ===================== 参数与容差 =====================
C = 0.0625          # c = μGβφ/N_labs，取论文数值例 N=8, μG=1, β=1, φ=0.5（H2）
EPS_INNOV = 0.01    # D1 创新率 ε（H4）
S_INNOV = 0.02      # D2 自发采纳基率 s₀（H5）
PAPER_A = -0.30     # 论文数值例 κ=0.3, μG=1, α=0 ⇒ a = −0.3
NU_D01 = np.round(np.arange(0.0, 2.0 + 1e-9, 0.1), 4)      # 21
A_GRID = np.round(np.arange(-1.0, 1.0 + 1e-9, 0.1), 4)     # 21
NU_D2 = np.round(np.arange(0.0, 4.0 + 1e-9, 0.2), 4)       # 21（D2 的 ν 为接触传染率，尺度不同于 D0/D1）
X0 = np.round(np.arange(0.02, 1.0 - 1e-9, 0.02), 4)        # 49 个初值，分辨率 0.02

XTOL_CLUSTER = 0.02   # 极限值聚类间隔
GAP_MIN = 0.10        # C1：两吸引子最小间距
BAND_MAX = 0.10       # C2：分界带最大宽度（x0 单位）
CONV_TOL = 0.05       # 「到达吸引子」容差
LOW_ZERO_TOL = 0.10   # 「滑向零」容差
P_AMB_LO, P_AMB_HI = 0.10, 0.90   # 分界带：0.10 < p_high < 0.90 记为不可分辨
SELF_HI_MIN = 0.50    # C3：自持高态 ≥ 0.5

T_DET, DT_DET = 60.0, 0.005       # 确定性骨架积分
T_STOCH, DT_STOCH = 30.0, 0.02    # 随机网格
R_GRID = 10

def sig(z): return 1.0 / (1.0 + np.exp(-z))

# ===================== 动态（向量化；nu, a 可广播） =====================
def drift_d0(x, nu, a):
    b = nu + C
    return x * (1 - x) * (a + b * x)

def p_d1(x, nu, a, eta):
    b = nu + C
    br = ((a + b * x) > 0).astype(float) if eta <= 0 else sig((a + b * x) / eta)
    return br * (1 - EPS_INNOV) + EPS_INNOV / 2

def drift_d1(x, nu, a, eta): return p_d1(x, nu, a, eta) - x

def s_of(a, s0=S_INNOV): return np.maximum(a, 0.0) + s0
def gam_of(a): return np.maximum(-a, 0.0)
def drift_d2(x, nu, a, s0=S_INNOV):
    return (1 - x) * (nu * x * x + s_of(a, s0)) - gam_of(a) * x

# ===================== 平衡点（含端点单侧吸引） =====================
def equilibria(f, n=4001):
    xs = (np.arange(n) + 0.5) / n
    fv = f(xs)
    stable, unstable = [], []
    h = 1e-7
    (stable if f(np.array([h]))[0] < 0 else unstable).append(0.0)
    (stable if f(np.array([1 - h]))[0] > 0 else unstable).append(1.0)
    for i in np.where(fv[:-1] * fv[1:] < 0)[0]:
        lo, hi, flo = xs[i], xs[i + 1], fv[i]
        for _ in range(60):
            mid = 0.5 * (lo + hi); fm = f(np.array([mid]))[0]
            if flo * fm <= 0: hi = mid
            else: lo, flo = mid, fm
        r = 0.5 * (lo + hi)
        (stable if flo > 0 else unstable).append(float(r))
    return sorted(stable), sorted(unstable)

def integrate(drift, x_init, T, dt):
    x = x_init.copy()
    for _ in range(int(round(T / dt))):
        x = np.clip(x + dt * drift(x), 0.0, 1.0)
    return x

def det_exit(drift, x_start, thr, T, dt):
    """确定性轨迹首次跌破 thr 的时间（标量循环；T 内未跌破记 inf）。"""
    x = float(x_start)
    for k in range(1, int(round(T / dt)) + 1):
        x = min(1.0, max(0.0, x + dt * float(drift(np.array([x]))[0])))
        if x < thr: return k * dt
    return float('inf')

# ===================== 分类（C1 双稳 ∧ C2 分界初值 ∧ C3 自持） =====================
def classify(fin, x0, stochastic, attractors=None, gap_min=GAP_MIN, band_max=BAND_MAX):
    """C1 双稳 ∧ C2 分界初值 ∧ C3 自持。
    fin: (n_x0, R) 终态；attractors: 可选的骨架稳定平衡点（随机运行用，避免分界带内伪聚类）；
    attractors=None 时用终态中位数聚类自行发现吸引子（确定性运行）。"""
    fin = np.asarray(fin, float)
    med = np.median(fin, axis=1)
    order = np.argsort(med); ms = med[order]
    groups = np.split(order, np.where(np.diff(ms) > XTOL_CLUSTER)[0] + 1)
    big = [g for g in groups if len(g) >= 2]
    centers = np.array([np.median(med[g]) for g in big]) if big else np.array([])
    res = dict(cls='T', n_attr=0, x_lo=np.nan, x_hi=np.nan, zero_side=0, xstar=np.nan, band=np.nan, n_amb=0, x_u=np.nan, n_clusters=len(big), conv_frac=np.nan)
    A = np.array(sorted(attractors), float) if (attractors is not None and len(attractors) >= 1) else centers
    n_attr = len(A); res['n_attr'] = n_attr
    if n_attr == 0:
        return res
    res.update(x_lo=float(A.min()), x_hi=float(A.max()), zero_side=int(A.min() <= LOW_ZERO_TOL))
    R = fin.shape[1]
    d = np.abs(fin[:, :, None] - A[None, None, :])
    idx = d.argmin(2)
    if n_attr == 1:
        c = A[0]
        res['cls'] = 'Z' if c < LOW_ZERO_TOL else ('M' if c > 1 - LOW_ZERO_TOL else 'U')
        res['conv_frac'] = float((d.min(2) <= CONV_TOL).mean())
        return res
    if (A.max() - A.min()) >= gap_min:
        hi = (idx == n_attr - 1); lo = (idx == 0); mid = (idx > 0) & (idx < n_attr - 1)
        p_hi = hi.mean(1); p_lo = lo.mean(1)
        if R == 1:
            near = d.min(2) <= CONV_TOL
            amb = (near.mean(1) < 1.0) | (mid.mean(1) > 0)
            res['conv_frac'] = float(near.mean())
        else:
            # 随机运行：按最近吸引子（盆地边界）分配；不可分辨带由 p_hi 定义
            amb = ((p_hi > P_AMB_LO) & (p_hi < P_AMB_HI)) | (mid.mean(1) > 0.2)
            res['conv_frac'] = float((d.min(2) <= CONV_TOL).mean())
        clean_lo = x0[(p_lo >= P_AMB_HI) & ~amb]; clean_hi = x0[(p_hi >= P_AMB_HI) & ~amb]
        if len(clean_lo) and len(clean_hi):
            band_lo, band_hi = float(clean_lo.max()), float(clean_hi.min())
            width = band_hi - band_lo
            i_hi = int(np.where(x0 == band_hi)[0][0])
            self_sust = (A[-1] >= SELF_HI_MIN) and (abs(float(np.median(fin[i_hi])) - A[-1]) <= 0.10)
            res.update(band=float(width), xstar=float(0.5 * (band_lo + band_hi)), n_amb=int(amb.sum()))
            res['cls'] = 'B' if (width <= band_max and self_sust) else 'T'
    return res

def interior_unstable(un):
    """骨架不稳定根中的内点（排除端点 0/1）。"""
    for u in un:
        if 1e-6 < u < 1 - 1e-6: return float(u)
    return np.nan

# ===================== tau-leap 随机模拟 =====================
def sim_tl(rates_fn, x_start, N, dt, T, snap_times=()):
    n = np.rint(np.asarray(x_start, float) * N)
    snap_set = {int(round(t / dt)): t for t in snap_times}; snaps = {}
    for k in range(1, int(round(T / dt)) + 1):
        x = n / N
        lb, ld = rates_fn(n, x)
        n = np.clip(n + rng.poisson(lb * dt) - rng.poisson(ld * dt), 0, N)
        if k in snap_set: snaps[snap_set[k]] = n / N
    return n / N, snaps

def residence(rates_fn, x_start, N, dt, T, thr):
    """首次跌出阈值 thr 的时间（在 T 内未跌出记 T，即删失）；返回 (t_exit, x_final)。"""
    n = np.rint(np.asarray(x_start, float) * N)
    t_exit = np.full(n.shape, float(T)); alive = np.ones(n.shape, bool)
    for k in range(1, int(round(T / dt)) + 1):
        x = n / N
        lb, ld = rates_fn(n, x)
        n = np.clip(n + rng.poisson(lb * dt) - rng.poisson(ld * dt), 0, N)
        newly = alive & (n / N < thr)
        t_exit[newly] = k * dt; alive &= ~newly
    return t_exit, n / N

def rates_d1(nu, a, eta):
    def f(n, x):
        p = p_d1(x, nu, a, eta)
        return (N_CUR - n) * p, n * (1 - p)
    return f
def rates_d2(nu, a):
    def f(n, x):
        return (N_CUR - n) * (nu * x * x + s_of(a)), n * gam_of(a)
    return f

# ===================== 文件工具 =====================
def write_csv(path, rows, cols):
    with open(path, 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction='ignore'); w.writeheader()
        for r in rows: w.writerow(r)
def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def r4(v): return None if (v is None or (isinstance(v, float) and math.isnan(v))) else round(float(v), 4)

# ===================== 主流程 =====================
def main():
    global N_CUR
    log = []
    def L(msg):
        log.append(f'[{time.time() - T_START:7.1f}s] {msg}')
        (OUT / 'time.log').write_text('\n'.join(log) + '\n', encoding='utf-8')
    phase_rows, limit_rows, xstar_rows, check_rows = [], [], [], []

    # ---------- D0：复制动态（确定性） ----------
    NU, AA = np.meshgrid(NU_D01, A_GRID, indexing='ij'); nu_f, a_f = NU.ravel(), AA.ravel(); Bn = len(nu_f)
    x0s = np.broadcast_to(X0[None, :], (Bn, len(X0))).astype(float)
    fin0 = integrate(lambda x: drift_d0(x, nu_f[:, None], a_f[:, None]), x0s, T_DET, DT_DET)
    d0 = {}; mism_cls = 0; max_err = 0.0
    for i in range(Bn):
        nu, a = float(nu_f[i]), float(a_f[i]); b = nu + C
        st, un = equilibria(lambda x: drift_d0(x, nu, a))
        c = classify(fin0[i][:, None], X0, stochastic=False)
        cf_B = (a < 0 < a + b); x_cf = -a / b if b > 0 else np.nan
        mism_cls += int((c['cls'] == 'B') != cf_B)
        if c['cls'] == 'B': max_err = max(max_err, abs(c['xstar'] - x_cf))
        d0[(round(nu, 4), round(a, 4))] = dict(nu=nu, a=a, **c, st=st, un=un, x_cf=x_cf)
        phase_rows.append(dict(dynamics='D0_replicator', eta='', N='', nu=r4(nu), a=r4(a), class_emp=c['cls'], class_skel0=cf_B and 'B' or ('Z' if a + b <= 0 else 'M'),
                               class_skel_eta='', n_attr=c['n_attr'], x_lo=r4(c['x_lo']), x_hi=r4(c['x_hi']), xstar_emp=r4(c['xstar']), band=r4(c['band']),
                               zero_side=c['zero_side'], xstar_skel0=r4(x_cf) if 0 < x_cf < 1 else '', x_u_skel_eta='', flags=''))
        for j, xx in enumerate(X0):
            limit_rows.append(dict(dynamics='D0_replicator', eta='', N='', nu=r4(nu), a=r4(a), x0=r4(xx), limit_median=r4(fin0[i, j]), limit_q05=r4(fin0[i, j]), limit_q95=r4(fin0[i, j]), p_high=''))
    check_rows.append(dict(check='D0 numeric class == closed form (a<0<a+ν+c)', value=mism_cls, expected=0))
    check_rows.append(dict(check='D0 max |x*_emp − (κ−μGα)/(ν+c)| over B points', value=r4(max_err), expected='≤0.02 (grid)'))
    L(f'D0 done: B points={sum(1 for v in d0.values() if v["cls"]=="B")}/{Bn}, class mismatches={mism_cls}, max x* err={max_err:.4f}')

    # ---------- D1 骨架（η→0 与有限 η） ----------
    ETA_LIST = [0.2, 0.1, 0.05, 0.025]
    d1_skel = {}
    for eta in [0.0] + ETA_LIST:
        fin = integrate(lambda x: drift_d1(x, nu_f[:, None], a_f[:, None], eta), x0s, T_DET, DT_DET)
        for i in range(Bn):
            nu, a = float(nu_f[i]), float(a_f[i])
            st, un = equilibria(lambda x: drift_d1(x, nu, a, eta))
            c = classify(fin[i][:, None], X0, stochastic=False)
            c.update(st=st, un=un); d1_skel[(eta, round(nu, 4), round(a, 4))] = c
    mism0 = sum(1 for i in range(Bn) if d1_skel[(0.0, round(float(nu_f[i]), 4), round(float(a_f[i]), 4))]['cls'] != d0[(round(float(nu_f[i]), 4), round(float(a_f[i]), 4))]['cls'])
    check_rows.append(dict(check='D1 skel0 class == D0 class (ε-shift)', value=mism0, expected='0 (ε=0.01 O(εb) 位移)'))
    for eta in ETA_LIST:
        mism = sum(1 for i in range(Bn) if d1_skel[(eta, round(float(nu_f[i]), 4), round(float(a_f[i]), 4))]['cls'] != d1_skel[(0.0, round(float(nu_f[i]), 4), round(float(a_f[i]), 4))]['cls'])
        nB = sum(1 for k, v in d1_skel.items() if k[0] == eta and v['cls'] == 'B')
        check_rows.append(dict(check=f'D1 skel eta={eta}: class != skel0 count / B count', value=f'{mism} / {nB}', expected='→0 / →D0 B count as eta→0'))
        L(f'D1 skel eta={eta}: mismatches vs skel0={mism}, B={nB}')
    nB0 = sum(1 for k, v in d1_skel.items() if k[0] == 0.0 and v['cls'] == 'B')
    L(f'D1 skel0: B={nB0}')

    # ---------- D2 骨架 ----------
    NU2, AA2 = np.meshgrid(NU_D2, A_GRID, indexing='ij'); nu2, a2 = NU2.ravel(), AA2.ravel(); B2 = len(nu2)
    x0s2 = np.broadcast_to(X0[None, :], (B2, len(X0))).astype(float)
    fin2 = integrate(lambda x: drift_d2(x, nu2[:, None], a2[:, None]), x0s2, T_DET, DT_DET)
    d2 = {}; max_u_err = 0.0; max_u_err_bigA = 0.0
    for i in range(B2):
        nu, a = float(nu2[i]), float(a2[i])
        st, un = equilibria(lambda x: drift_d2(x, nu, a))
        c = classify(fin2[i][:, None], X0, stochastic=False)
        x_u_cf = (1 - math.sqrt(1 - 4 * gam_of(a) / nu)) / 2 if (nu > 4 * gam_of(a) and a < 0) else np.nan
        if c['cls'] == 'B' and not math.isnan(interior_unstable(un)) and not math.isnan(x_u_cf):
            max_u_err = max(max_u_err, abs(interior_unstable(un) - x_u_cf))
            if a <= -0.4: max_u_err_bigA = max(max_u_err_bigA, abs(interior_unstable(un) - x_u_cf))
        d2[(round(nu, 4), round(a, 4))] = dict(nu=nu, a=a, **c, st=st, un=un, x_u_cf=x_u_cf)
    check_rows.append(dict(check='D2 max |x_u(skeleton, s0=0.02) − x_u closed form (s=0)| over B points', value=r4(max_u_err), expected='O(s0/γ)'))
    check_rows.append(dict(check='D2 same, restricted to a≤−0.4 (s0/γ≤0.05)', value=r4(max_u_err_bigA), expected='small'))
    s0_rows = []
    for s0 in (0.002, 0.005, 0.01, 0.02, 0.05):
        nus = np.round(np.arange(0.0, 8.0 + 1e-9, 0.01), 4); win = []
        for v in nus:
            st_v, un_v = equilibria(lambda x: drift_d2(x, float(v), PAPER_A, s0), n=2001)
            if len(st_v) >= 2: win.append(float(v))
        s0_rows.append(dict(s0=s0, a=PAPER_A, nu_lo=min(win) if win else '', nu_hi=max(win) if win else '', width=(round(max(win) - min(win), 4) if win else '')))
    write_csv(OUT / 'd2_s0_sensitivity.csv', s0_rows, ['s0', 'a', 'nu_lo', 'nu_hi', 'width'])
    L('D2 s0 sensitivity: ' + json.dumps(s0_rows))
    L(f'D2 skeleton: B points={sum(1 for v in d2.values() if v["cls"]=="B")}/{B2}')

    # ---------- D2 折点曲线 ν_c(a)（skeleton 最小双稳 ν） ----------
    def fold_nu(f_of_nu, lo, hi, n_scan=400):
        grid = np.linspace(lo, hi, n_scan)
        for v in grid:
            st, un = equilibria(f_of_nu(v))
            if len(st) >= 2 and st[0] < 0.5: return float(v)
        return float('nan')
    def fold_refine(f_of_nu, lo, hi, iters=40):
        """在 [lo,hi]（lo 单稳、hi 双稳）上二分求折点 ν_c；返回 (ν_c, 合并点 x_fold)。"""
        for _ in range(iters):
            mid = 0.5 * (lo + hi); st, un = equilibria(f_of_nu(mid))
            if len(st) >= 2: hi = mid
            else: lo = mid
        nu_c = hi; st, un = equilibria(f_of_nu(nu_c * (1 + 1e-4) if nu_c > 0 else nu_c + 1e-6))
        return nu_c, (interior_unstable(un) if not math.isnan(interior_unstable(un)) else (st[-2] if len(st) >= 2 else 0.5))
    fold_d2 = {}
    for a in A_GRID:
        if a >= 0: fold_d2[round(a, 4)] = np.nan; continue
        fold_d2[round(a, 4)] = fold_nu(lambda v: (lambda x: drift_d2(x, v, a)), 0.0, 4.0)
    L('D2 fold curve done')

    # ---------- 随机网格 ----------
    stoch_specs = [('D1_logit', 0.05, 200, NU_D01), ('D1_logit', 0.1, 200, NU_D01), ('D1_logit', 0.05, 2000, NU_D01),
                   ('D2_allee', '', 200, NU_D2), ('D2_allee', '', 2000, NU_D2)]
    stoch_results = {}
    for dyn, eta, N, nug in stoch_specs:
        N_CUR = N
        NUm, AAm = np.meshgrid(nug, A_GRID, indexing='ij'); nuf, af = NUm.ravel(), AAm.ravel(); Bm = len(nuf)
        xs = np.broadcast_to(X0[None, :, None], (Bm, len(X0), R_GRID)).astype(float)
        nu_b, a_b = nuf[:, None, None], af[:, None, None]
        rf = rates_d1(nu_b, a_b, eta) if dyn == 'D1_logit' else rates_d2(nu_b, a_b)
        t1 = time.time()
        fin, _ = sim_tl(rf, xs, N, DT_STOCH, T_STOCH)
        L(f'{dyn} eta={eta} N={N}: sim {time.time() - t1:.1f}s')
        key = (dyn, str(eta), N); stoch_results[key] = {}
        nB = 0
        for i in range(Bm):
            nu, a = float(nuf[i]), float(af[i])
            if dyn == 'D1_logit':
                s0 = d1_skel[(0.0, round(nu, 4), round(a, 4))]; se = d1_skel[(eta, round(nu, 4), round(a, 4))]
            else:
                s0 = se = d2[(round(nu, 4), round(a, 4))]
            x_u = interior_unstable(se['un'])
            # 骨架双稳点用骨架吸引子分配；骨架单稳点退回聚类发现（以检出噪声诱导双稳）
            c = classify(fin[i], X0, stochastic=True, attractors=(se['st'] if len(se['st']) >= 2 else None))
            flags = []
            if c['cls'] == 'B' and se['cls'] != 'B': flags.append('noise_induced_bistable_at_T(emp B, skel_eta not B)')
            if se['cls'] == 'B' and s0['cls'] != 'B': flags.append('NIB(skel_eta B, skel0 not B)')
            if s0['cls'] == 'B' and se['cls'] != 'B': flags.append('eta_destroyed(skel0 B, skel_eta not B)')
            if se['cls'] == 'B' and c['cls'] != 'B': flags.append('N_unresolved(skel_eta B, emp not B)')
            nB += int(c['cls'] == 'B')
            stoch_results[key][(round(nu, 4), round(a, 4))] = dict(c, skel0=s0['cls'], skel_eta=se['cls'], x_u=x_u)
            phase_rows.append(dict(dynamics=f'{dyn}_stoch', eta=eta, N=N, nu=r4(nu), a=r4(a), class_emp=c['cls'], class_skel0=s0['cls'], class_skel_eta=se['cls'],
                                   n_attr=c['n_attr'], x_lo=r4(c['x_lo']), x_hi=r4(c['x_hi']), xstar_emp=r4(c['xstar']), band=r4(c['band']), zero_side=c['zero_side'],
                                   xstar_skel0=r4(-a / (nu + C)) if (dyn == 'D1_logit' and 0 < -a / (nu + C) < 1) else (r4(s0.get('x_u_cf')) if dyn == 'D2_allee' else ''),
                                   x_u_skel_eta=r4(x_u), flags=';'.join(flags)))
            if (dyn, str(eta), N) in (('D1_logit', '0.05', 200), ('D2_allee', '', 200)):
                thr = 0.5 * (c['x_lo'] + c['x_hi']) if c['n_attr'] >= 2 else 0.5
                p_hi = (fin[i] > thr).mean(axis=1)
                for j, xx in enumerate(X0):
                    limit_rows.append(dict(dynamics=f'{dyn}_stoch', eta=eta, N=N, nu=r4(nu), a=r4(a), x0=r4(xx), limit_median=r4(np.median(fin[i, j])),
                                           limit_q05=r4(np.quantile(fin[i, j], 0.05)), limit_q95=r4(np.quantile(fin[i, j], 0.95)), p_high=r4(p_hi[j])))
        L(f'{dyn} eta={eta} N={N}: B={nB}/{Bm}')


    # ---------- 准双稳审计：对「骨架单稳但随机实测呈阶梯双态」的点做时域扩展（T=30→60→120） ----------
    quasi_rows = []
    for key, res in stoch_results.items():
        dyn, eta, N = key; eta_f = float(eta) if eta else None
        nug = NU_D01 if dyn == 'D1_logit' else NU_D2
        for (nu, a), c in res.items():
            if not (c['cls'] == 'B' and c['skel_eta'] != 'B'): continue
            N_CUR = N
            xs = np.broadcast_to(X0[None, :, None], (1, len(X0), 20)).astype(float)
            rf = rates_d1(nu, a, eta_f) if dyn == 'D1_logit' else rates_d2(nu, a)
            row = dict(dynamics=dyn, eta=eta, N=N, nu=r4(nu), a=r4(a), cls_T30=c['cls'], x_lo_T30=r4(c['x_lo']), x_hi_T30=r4(c['x_hi']), skel_cls=c['skel_eta'], skel_x=r4(stoch_results[key][(nu, a)]['x_u']) if False else '')
            for T in (60.0, 120.0):
                fin_q, _ = sim_tl(rf, xs, N, DT_STOCH, T)
                cq = classify(fin_q[0], X0, stochastic=True)
                row[f'cls_T{int(T)}'] = cq['cls']; row[f'x_lo_T{int(T)}'] = r4(cq['x_lo']); row[f'x_hi_T{int(T)}'] = r4(cq['x_hi'])
            se = d1_skel[(eta_f, nu, a)] if dyn == 'D1_logit' else d2[(nu, a)]
            row['skel_x'] = r4(se['st'][0]) if se['st'] else ''
            quasi_rows.append(row)
    write_csv(OUT / 'quasi_audit.csv', quasi_rows, ['dynamics', 'eta', 'N', 'nu', 'a', 'skel_cls', 'skel_x', 'cls_T30', 'x_lo_T30', 'x_hi_T30', 'cls_T60', 'x_lo_T60', 'x_hi_T60', 'cls_T120', 'x_lo_T120', 'x_hi_T120'])
    L(f'quasi audit: {len(quasi_rows)} points')
    # 骨架行写入 phase_rows
    for eta in [0.0] + ETA_LIST:
        for i in range(Bn):
            nu, a = float(nu_f[i]), float(a_f[i]); c = d1_skel[(eta, round(nu, 4), round(a, 4))]
            x_u = interior_unstable(c['un'])
            phase_rows.append(dict(dynamics='D1_skel0' if eta == 0 else 'D1_skel_eta', eta=eta, N='', nu=r4(nu), a=r4(a), class_emp=c['cls'], class_skel0=d1_skel[(0.0, round(nu, 4), round(a, 4))]['cls'],
                                   class_skel_eta=c['cls'], n_attr=c['n_attr'], x_lo=r4(c['x_lo']), x_hi=r4(c['x_hi']), xstar_emp=r4(c['xstar']), band=r4(c['band']), zero_side=c['zero_side'],
                                   xstar_skel0=r4(-a / (nu + C)) if 0 < -a / (nu + C) < 1 else '', x_u_skel_eta=r4(x_u), flags=''))
    for i in range(B2):
        nu, a = float(nu2[i]), float(a2[i]); c = d2[(round(nu, 4), round(a, 4))]
        phase_rows.append(dict(dynamics='D2_skel', eta='', N='', nu=r4(nu), a=r4(a), class_emp=c['cls'], class_skel0=c['cls'], class_skel_eta='', n_attr=c['n_attr'],
                               x_lo=r4(c['x_lo']), x_hi=r4(c['x_hi']), xstar_emp=r4(c['xstar']), band=r4(c['band']), zero_side=c['zero_side'],
                               xstar_skel0=r4(c['x_u_cf']) if not math.isnan(c['x_u_cf']) else '', x_u_skel_eta=r4(interior_unstable(c['un'])), flags=''))
    cols = ['dynamics', 'eta', 'N', 'nu', 'a', 'class_emp', 'class_skel0', 'class_skel_eta', 'n_attr', 'x_lo', 'x_hi', 'xstar_emp', 'band', 'zero_side', 'xstar_skel0', 'x_u_skel_eta', 'flags']
    write_csv(OUT / 'phase_diagram.csv', phase_rows, cols)
    write_csv(OUT / 'limit_map.csv', limit_rows, ['dynamics', 'eta', 'N', 'nu', 'a', 'x0', 'limit_median', 'limit_q05', 'limit_q95', 'p_high'])

    # ---------- x* 随参数变化表 ----------
    for a_sel in [-0.9, -0.7, -0.5, -0.3, -0.1]:
        for nu in NU_D01:
            k = (round(float(nu), 4), a_sel)
            cf = -a_sel / (nu + C) if 0 < -a_sel / (nu + C) < 1 else np.nan
            row = dict(a=a_sel, dynamics='D0', nu=r4(nu), xstar_closed_form=r4(cf), xstar_measured=r4(d0[k]['xstar']) if d0[k]['cls'] == 'B' else '', cls=d0[k]['cls'], eta='', N='')
            xstar_rows.append(row)
            for eta in ETA_LIST:
                c = d1_skel[(eta, k[0], k[1])]; xu = interior_unstable(c['un'])
                xstar_rows.append(dict(a=a_sel, dynamics='D1_skel_eta', nu=r4(nu), xstar_closed_form=r4(cf), xstar_measured=r4(c['xstar']) if c['cls'] == 'B' else '', x_u=r4(xu), cls=c['cls'], eta=eta, N=''))
            for eta, N in [(0.05, 200), (0.1, 200), (0.05, 2000)]:
                c = stoch_results[('D1_logit', str(eta), N)][k]
                xstar_rows.append(dict(a=a_sel, dynamics='D1_stoch', nu=r4(nu), xstar_closed_form=r4(cf), xstar_measured=r4(c['xstar']) if c['cls'] == 'B' else '', x_u=r4(c['x_u']), cls=c['cls'], eta=eta, N=N))
        for nu in NU_D2:
            k = (round(nu, 4), a_sel); c = d2[k]
            xstar_rows.append(dict(a=a_sel, dynamics='D2_skel', nu=r4(nu), xstar_closed_form=r4(c['x_u_cf']) if not math.isnan(c['x_u_cf']) else '', xstar_measured=r4(c['xstar']) if c['cls'] == 'B' else '',
                                   x_u=r4(interior_unstable(c['un'])), cls=c['cls'], eta='', N=''))
            for N in [200, 2000]:
                cc = stoch_results[('D2_allee', '', N)][k]
                xstar_rows.append(dict(a=a_sel, dynamics='D2_stoch', nu=r4(nu), xstar_closed_form=r4(c['x_u_cf']) if not math.isnan(c['x_u_cf']) else '', xstar_measured=r4(cc['xstar']) if cc['cls'] == 'B' else '',
                                       x_u=r4(cc['x_u']), cls=cc['cls'], eta='', N=N))
    write_csv(OUT / 'xstar_vs_nu.csv', xstar_rows, ['a', 'dynamics', 'nu', 'eta', 'N', 'cls', 'xstar_closed_form', 'xstar_measured', 'x_u'])

    # ---------- 噪声检验：真双稳 vs 准双稳（ghost） ----------
    noise_rows = []
    N_LIST = [100, 400, 1600, 6400]; T_LIST = [10, 20, 40, 80, 160]
    # D2
    a_Q = -0.4
    nu_c2_scan = fold_nu(lambda v: (lambda x: drift_d2(x, v, a_Q)), 0.0, 4.0, n_scan=2000)
    nu_c2, x_fold2 = fold_refine(lambda v: (lambda x: drift_d2(x, v, a_Q)), max(0.0, nu_c2_scan - 0.01), nu_c2_scan + 0.01)
    st_c, un_c = equilibria(lambda x: drift_d2(x, nu_c2 + 0.01, a_Q)); x_low_c = st_c[0] if st_c else 0.0
    def nu_for_residence(drift_of_nu, nu_c, x_start, thr, target=30.0):
        lo, hi = 0.8 * nu_c, nu_c - 1e-5
        def g(v):
            t = det_exit(drift_of_nu(v), x_start, thr, 2000.0, 0.01)
            return t if math.isfinite(t) else 1e9
        if g(lo) > target: return lo
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            if g(mid) < target: lo = mid
            else: hi = mid
        return hi
    thr_q2 = x_fold2 - 0.10
    pts_d2 = {'TRUE': (2.0, None), 'QUASI': (nu_for_residence(lambda v: (lambda x: drift_d2(x, v, a_Q)), nu_c2, x_fold2, thr_q2), x_fold2)}
    for lab, (nu_p, xg) in pts_d2.items():
        N_CUR = 1; st, un = equilibria(lambda x: drift_d2(x, nu_p, a_Q))
        if lab == 'TRUE': x_u, x_s, x_start, thr = interior_unstable(un), st[-1], st[-1], interior_unstable(un) - 0.05
        else: x_u, x_s, x_start, thr = float('nan'), float('nan'), x_fold2, x_fold2 - 0.10
        # 确定性驻留时间
        t_det = det_exit(lambda x: drift_d2(x, nu_p, a_Q), x_start, thr, 400.0, 0.01) if lab == 'QUASI' else float('inf')
        for N in N_LIST:
            N_CUR = N; rf = rates_d2(nu_p, a_Q)
            t_ex, xf = residence(rf, np.full(400, x_start), N, 0.02, 40.0, thr)
            noise_rows.append(dict(dynamics='D2_allee', point=lab, nu=r4(nu_p), a=a_Q, x_start=r4(x_start), thr=r4(thr), N=N, eta='', T=40, R=400,
                                   resident_frac=r4((t_ex >= 40).mean()), mean_residence=r4(t_ex.mean()), frac_xT_below_low_plus_0p05=r4((xf < x_low_c + 0.05).mean()), det_residence_time=('inf' if math.isinf(t_det) else r4(t_det)), skel_attractors=len(st)))
        for T in T_LIST:
            N_CUR = 400; rf = rates_d2(nu_p, a_Q)
            t_ex, xf = residence(rf, np.full(400, x_start), 400, 0.02, T, thr)
            noise_rows.append(dict(dynamics='D2_allee', point=lab, nu=r4(nu_p), a=a_Q, x_start=r4(x_start), thr=r4(thr), N=400, eta='', T=T, R=400,
                                   resident_frac=r4((t_ex >= T).mean()), mean_residence=r4(t_ex.mean()), frac_xT_below_low_plus_0p05=r4((xf < x_low_c + 0.05).mean()), det_residence_time=('inf' if math.isinf(t_det) else r4(t_det)), skel_attractors=len(st)))
    L(f'D2 noise tests done: nu_c={nu_c2:.4f}, x_fold={x_fold2:.4f}, det ghost residence={t_det}')
    # D1（η=0.1）
    eta_Q = 0.1; a_Q1 = -0.3
    def n_stable_d1(nu): st, un = equilibria(lambda x: drift_d1(x, nu, a_Q1, eta_Q)); return len(st), st, un
    nu_c1_scan = next(float(v) for v in np.arange(0.0, 2.0, 0.002) if n_stable_d1(v)[0] >= 2 and n_stable_d1(v)[1][0] < 0.5)
    nu_c1, x_fold1 = fold_refine(lambda v: (lambda x: drift_d1(x, v, a_Q1, eta_Q)), nu_c1_scan - 0.002, nu_c1_scan + 0.002)
    _, st_c, un_c = n_stable_d1(nu_c1 + 0.01); x_low_c1 = st_c[0]
    thr_q1 = x_fold1 - 0.10
    nu_true1 = None
    for dv in (0.3, 0.2, 0.15, 0.1, 0.08, 0.06, 0.04, 0.02):
        st_t, un_t = equilibria(lambda x: drift_d1(x, nu_c1 + dv, a_Q1, eta_Q))
        if len(st_t) >= 2 and st_t[-1] - st_t[0] >= 0.3: nu_true1 = nu_c1 + dv; break
    pts_d1 = {'TRUE': (nu_true1, None), 'QUASI': (nu_for_residence(lambda v: (lambda x: drift_d1(x, v, a_Q1, eta_Q)), nu_c1, x_fold1, thr_q1), x_fold1)}
    for lab, (nu_p, xg) in pts_d1.items():
        st, un = equilibria(lambda x: drift_d1(x, nu_p, a_Q1, eta_Q))
        if lab == 'TRUE': x_u, x_s, x_start, thr = interior_unstable(un), st[-1], st[-1], interior_unstable(un) - 0.05
        else: x_u, x_s, x_start, thr = float('nan'), float('nan'), x_fold1, x_fold1 - 0.10
        t_det = det_exit(lambda x: drift_d1(x, nu_p, a_Q1, eta_Q), x_start, thr, 400.0, 0.01) if lab == 'QUASI' else float('inf')
        for N in N_LIST:
            N_CUR = N; rf = rates_d1(nu_p, a_Q1, eta_Q)
            t_ex, xf = residence(rf, np.full(400, x_start), N, 0.02, 40.0, thr)
            noise_rows.append(dict(dynamics='D1_logit', point=lab, nu=r4(nu_p), a=a_Q1, x_start=r4(x_start), thr=r4(thr), N=N, eta=eta_Q, T=40, R=400,
                                   resident_frac=r4((t_ex >= 40).mean()), mean_residence=r4(t_ex.mean()), frac_xT_below_low_plus_0p05=r4((xf < x_low_c1 + 0.05).mean()), det_residence_time=('inf' if math.isinf(t_det) else r4(t_det)), skel_attractors=len(st)))
        for T in T_LIST:
            N_CUR = 400; rf = rates_d1(nu_p, a_Q1, eta_Q)
            t_ex, xf = residence(rf, np.full(400, x_start), 400, 0.02, T, thr)
            noise_rows.append(dict(dynamics='D1_logit', point=lab, nu=r4(nu_p), a=a_Q1, x_start=r4(x_start), thr=r4(thr), N=400, eta=eta_Q, T=T, R=400,
                                   resident_frac=r4((t_ex >= T).mean()), mean_residence=r4(t_ex.mean()), frac_xT_below_low_plus_0p05=r4((xf < x_low_c1 + 0.05).mean()), det_residence_time=('inf' if math.isinf(t_det) else r4(t_det)), skel_attractors=len(st)))
    L(f'D1 noise tests done: nu_c={nu_c1:.4f}, x_fold={x_fold1:.4f}, det ghost residence={t_det}')
    write_csv(OUT / 'noise_tests.csv', noise_rows, ['dynamics', 'point', 'nu', 'a', 'eta', 'x_start', 'thr', 'N', 'T', 'R', 'resident_frac', 'mean_residence', 'frac_xT_below_low_plus_0p05', 'det_residence_time', 'skel_attractors'])

    # ---------- 汇总统计 ----------
    summ = dict(seed=SEED, n_grid_points=Bn, C=C, eps_innov=EPS_INNOV, s_innov=S_INNOV, tolerances=dict(xtol_cluster=XTOL_CLUSTER, gap_min=GAP_MIN, band_max=BAND_MAX, conv_tol=CONV_TOL, p_amb=[P_AMB_LO, P_AMB_HI]),
                fold_d2_nu_c={str(k): (None if math.isnan(v) else round(v, 4)) for k, v in fold_d2.items()}, d2_fold_at_a_minus_0p4=round(nu_c2, 4), d1_fold_nu_c_eta0p1_a_minus0p3=round(nu_c1, 4))
    class_counts = {}
    for r in phase_rows:
        k = f"{r['dynamics']}|eta={r['eta']}|N={r['N']}"
        class_counts.setdefault(k, {}).setdefault(r['class_emp'], 0); class_counts[k][r['class_emp']] += 1
    summ['class_counts'] = class_counts
    flag_counts = {}
    for r in phase_rows:
        for f in r['flags'].split(';'):
            if f: flag_counts.setdefault(f"{r['dynamics']}|eta={r['eta']}|N={r['N']}", {}).setdefault(f, 0); flag_counts[f"{r['dynamics']}|eta={r['eta']}|N={r['N']}"][f] += 1
    summ['flag_counts'] = flag_counts
    # 论文点 a=-0.3
    pp = {}
    for nu in [0.1, 0.2, 0.3, 0.5, 0.6, 0.8, 1.0, 1.5, 2.0]:
        k = (round(nu, 4), -0.3); row = dict(x_cf=r4(-(-0.3) / (nu + C)) if nu + C > 0 else None, D0=d0[k]['cls'], D0_x=r4(d0[k]['xstar']) if d0[k]['cls'] == 'B' else None)
        for eta in ETA_LIST:
            c = d1_skel[(eta, k[0], k[1])]; row[f'D1skel_eta{eta}'] = c['cls']; row[f'D1skel_eta{eta}_x'] = r4(c['xstar']) if c['cls'] == 'B' else None
        for eta, N in [(0.05, 200), (0.1, 200), (0.05, 2000)]:
            c = stoch_results[('D1_logit', str(eta), N)][k]; row[f'D1_eta{eta}_N{N}'] = c['cls']; row[f'D1_eta{eta}_N{N}_x'] = r4(c['xstar']) if c['cls'] == 'B' else None; row[f'D1_eta{eta}_N{N}_band'] = r4(c['band']) if c['cls'] in ('B', 'T') else None
        pp[str(nu)] = row
    pp2 = {}
    for nu in [0.8, 1.2, 1.6, 2.0, 2.4, 3.0, 4.0]:
        k = (round(nu, 4), -0.3); c = d2[k]; row = dict(D2skel=c['cls'], D2skel_x=r4(c['xstar']) if c['cls'] == 'B' else None, x_u=r4(interior_unstable(c['un'])), x_lo=r4(c['x_lo']), x_hi=r4(c['x_hi']))
        for N in [200, 2000]:
            cc = stoch_results[('D2_allee', '', N)][k]; row[f'D2_N{N}'] = cc['cls']; row[f'D2_N{N}_x'] = r4(cc['xstar']) if cc['cls'] in ('B', 'T') else None; row[f'D2_N{N}_band'] = r4(cc['band'])
        pp2[str(nu)] = row
    summ['paper_point_a_minus_0p3'] = dict(D0_D1=pp, D2=pp2)
    # x* 在 η 下的位移（D1 skel，B 点）
    shifts = []
    for (eta, nu, a), c in d1_skel.items():
        if eta > 0 and c['cls'] == 'B' and d0[(nu, a)]['cls'] == 'B' and not math.isnan(interior_unstable(c['un'])):
            shifts.append((eta, d0[(nu, a)]['xstar'], interior_unstable(c['un']), c['xstar']))
    for eta in ETA_LIST:
        s = [x for x in shifts if x[0] == eta]
        if s:
            arr = np.array([(x[1], x[2], x[3]) for x in s])
            summ[f'D1_skel_eta{eta}_xstar_shift_vs_D0'] = {'n': len(s), 'mean_dx_u': r4((arr[:, 1] - arr[:, 0]).mean()), 'mean_dx_emp': r4((arr[:, 2] - arr[:, 0]).mean()),
                                                           'corr_dx_with_xcf_minus_0p5': r4(np.corrcoef(arr[:, 1] - arr[:, 0], arr[:, 0] - 0.5)[0, 1])}
    L('summary staged')

    # ---------- 变异自证（仅确定性骨架管线；不触碰主产物） ----------
    h_before = sha256_file(OUT / 'phase_diagram.csv')
    ip = int(np.where((np.abs(nu_f - 0.6) < 1e-9) & (np.abs(a_f - PAPER_A) < 1e-9))[0][0])
    def run_d0(nu_arr, a_arr, **kw):
        fin = integrate(lambda x: drift_d0(x, nu_arr[:, None], a_arr[:, None]), x0s, T_DET, DT_DET)
        cls = [classify(fin[i][:, None], X0, stochastic=False, **kw) for i in range(len(nu_arr))]
        nB = sum(1 for c in cls if c['cls'] == 'B')
        xp = cls[ip]
        return dict(B_count=nB, paper_point_cls=xp['cls'], paper_point_xstar=r4(xp['xstar']))
    base = run_d0(nu_f, a_f)
    m1 = run_d0(nu_f, a_f, gap_min=0.02, band_max=0.04)
    m2 = run_d0(-nu_f, a_f)
    m3 = run_d0(nu_f, -a_f)
    def detected(m): return (m['B_count'] != base['B_count']) or (m['paper_point_cls'] != base['paper_point_cls']) or (m['paper_point_xstar'] != base['paper_point_xstar'])
    def verdict_changed(m): return (m['B_count'] == 0) or (m['paper_point_cls'] != 'B') or (abs(m['B_count'] - base['B_count']) > 0.1 * base['B_count'])
    mut = {'baseline': base, 'M1_tol_gap0.02_band0.04': dict(**m1, detected=detected(m1), verdict_changed=verdict_changed(m1), expected_detected='any change (tolerance-sensitive near fold); verdict unchanged'),
           'M2_nu_to_minus_nu': dict(**m2, detected=detected(m2), verdict_changed=verdict_changed(m2), expected_detected=True), 'M3_a_to_minus_a': dict(**m3, detected=detected(m3), verdict_changed=verdict_changed(m3), expected_detected=True),
           'phase_diagram_sha256_before': h_before, 'phase_diagram_sha256_after': sha256_file(OUT / 'phase_diagram.csv')}
    mut['main_products_unchanged'] = (mut['phase_diagram_sha256_before'] == mut['phase_diagram_sha256_after'])
    json.dump(mut, open(OUT / 'mutations.json', 'w'), ensure_ascii=False, indent=1)
    json.dump(dict(seed=SEED, generator='numpy.random.default_rng (PCG64)', python=sys.version.split()[0], numpy=np.__version__, platform=platform.platform()), open(OUT / 'seed.json', 'w'), indent=1)
    write_csv(OUT / 'checks.csv', check_rows, ['check', 'value', 'expected'])

    # ---------- SVG ----------
    COLORS = {'B': '#1f77b4', 'Z': '#d9d9d9', 'M': '#ff7f0e', 'U': '#98df8a', 'T': '#9467bd'}
    def esc(s): return s.replace('&', '&amp;').replace('<', '&lt;')
    def panel_heat(svg, ox, oy, size, nug, get_cls, title, extra_curves=()):
        nx, ny = len(nug), len(A_GRID); cw, ch = size / nx, size / ny
        def px(nu): return ox + (nu - nug[0]) / (nug[-1] - nug[0]) * size
        def py(a): return oy + size - (a - A_GRID[0]) / (A_GRID[-1] - A_GRID[0]) * size
        svg.append(f'<text x="{ox}" y="{oy - 28}" font-size="14" font-weight="bold">{esc(title)}</text>')
        for i, nu in enumerate(nug):
            for j, a in enumerate(A_GRID):
                cls = get_cls(float(nu), float(a))
                svg.append(f'<rect x="{ox + i * cw:.2f}" y="{oy + size - (j + 1) * ch:.2f}" width="{cw + 0.3:.2f}" height="{ch + 0.3:.2f}" fill="{COLORS.get(cls, "#000000")}"><title>ν={nu:.2f} a={a:.2f} class={cls}</title></rect>')
        svg.append(f'<rect x="{ox}" y="{oy}" width="{size}" height="{size}" fill="none" stroke="#333" stroke-width="1"/>')
        for a in A_GRID[::2]:
            svg.append(f'<line x1="{ox - 4}" y1="{py(a):.1f}" x2="{ox}" y2="{py(a):.1f}" stroke="#333"/><text x="{ox - 6}" y="{py(a) + 4:.1f}" font-size="11" text-anchor="end">{a:.1f}</text>')
        for nu in nug[::2]:
            svg.append(f'<line x1="{px(nu):.1f}" y1="{oy + size}" x2="{px(nu):.1f}" y2="{oy + size + 4}" stroke="#333"/><text x="{px(nu):.1f}" y="{oy + size + 16}" font-size="11" text-anchor="middle">{nu:.1f}</text>')
        svg.append(f'<text x="{ox + size / 2}" y="{oy + size + 34}" font-size="12" text-anchor="middle">ν（从众强度{"，接触传染率" if nug is NU_D2 else ""}）</text>')
        svg.append(f'<text transform="translate({ox - 44},{oy + size / 2}) rotate(-90)" font-size="12" text-anchor="middle">a = μGα − κ（策展净外部回报）</text>')
        for pts, color, dash, label in extra_curves:
            d = ' '.join(('M' if k == 0 else 'L') + f'{px(x):.1f},{py(y):.1f}' for k, (x, y) in enumerate(pts))
            svg.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2" stroke-dasharray="{dash}"><title>{esc(label)}</title></path>')
        return px, py
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1560" height="560" viewBox="0 0 1560 560" font-family="Noto Sans CJK SC, PingFang SC, Microsoft YaHei, sans-serif">',
           '<rect width="1560" height="560" fill="white"/>',
           '<text x="20" y="24" font-size="16" font-weight="bold">图 A-11-1　FP6 临界质量特征参数相图（有：B＝双稳＋分界初值＋自持；无：Z＝全滑向低态／M＝单调采纳／U＝唯一中间态／T＝多态但分界带过宽或非阶梯）</text>']
    # D0 边界：a=0 与 a=−ν−c（仅画在相图范围内的部分）
    b1 = [(v, 0.0) for v in np.linspace(0, 2, 21)]
    b2 = [(v, -v - C) for v in np.linspace(0, 2, 21) if -1 <= -v - C <= 1]
    curves01 = [(b1, '#000', '6,4', 'D0 闭式边界 a=0'), (b2, '#000', '6,4', 'D0 闭式边界 a=−ν−c')]
    panel_heat(svg, 70, 70, 400, NU_D01, lambda nu, a: d0[(round(nu, 4), round(a, 4))]['cls'], 'D0 复制动态（论文 T7/R-7 原方程，确定性）', curves01)
    panel_heat(svg, 580, 70, 400, NU_D01, lambda nu, a: stoch_results[('D1_logit', '0.05', 200)][(round(nu, 4), round(a, 4))]['cls'], 'D1 logit 最佳响应＋噪声（η=0.05，N=200，R=10）', curves01)
    fold_pts = [(v, a) for a, v in sorted(fold_d2.items(), key=lambda kv: kv[0]) if not math.isnan(v) and v <= 4.0]
    panel_heat(svg, 1090, 70, 400, NU_D2, lambda nu, a: stoch_results[('D2_allee', '', 200)][(round(nu, 4), round(a, 4))]['cls'], 'D2 传染病式 Allee 传染（N=200，R=10）',
               [(fold_pts, '#000', '2,3', 'D2 骨架折点 ν_c(a)')])
    lx = 70
    for k, v in [('B 有临界质量特征', COLORS['B']), ('Z 无：全部滑向低态', COLORS['Z']), ('M 无：单调采纳', COLORS['M']), ('U 无：唯一中间态', COLORS['U']), ('T 分界不可分辨/非阶梯', COLORS['T'])]:
        svg.append(f'<rect x="{lx}" y="515" width="14" height="14" fill="{v}" stroke="#333"/><text x="{lx + 18}" y="527" font-size="12">{k}</text>'); lx += 290
    svg.append('</svg>')
    (OUT / 'phase_diagram.svg').write_text('\n'.join(svg), encoding='utf-8')

    # ---- x* vs ν ----
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1240" height="480" viewBox="0 0 1240 480" font-family="Noto Sans CJK SC, PingFang SC, Microsoft YaHei, sans-serif">', '<rect width="1240" height="480" fill="white"/>',
           '<text x="20" y="24" font-size="16" font-weight="bold">图 A-11-2　临界质量 x* 随从众强度 ν 的变化（左：D0 闭式 vs D1 实测；右：D2 骨架不稳定根 vs 实测）</text>']
    def panel_curve(ox, oy, w, h, xmax, title, series):
        svg.append(f'<text x="{ox}" y="{oy - 10}" font-size="13" font-weight="bold">{esc(title)}</text>')
        def px(v): return ox + v / xmax * w
        def py(v): return oy + h - v * h
        for v in np.arange(0, 1.01, 0.2):
            svg.append(f'<line x1="{ox}" y1="{py(v):.1f}" x2="{ox + w}" y2="{py(v):.1f}" stroke="#ddd"/><text x="{ox - 6}" y="{py(v) + 4:.1f}" font-size="11" text-anchor="end">{v:.1f}</text>')
        for v in np.arange(0, xmax + 1e-9, xmax / 10):
            svg.append(f'<line x1="{px(v):.1f}" y1="{oy + h}" x2="{px(v):.1f}" y2="{oy + h + 4}" stroke="#333"/><text x="{px(v):.1f}" y="{oy + h + 16}" font-size="11" text-anchor="middle">{v:.1f}</text>')
        svg.append(f'<rect x="{ox}" y="{oy}" width="{w}" height="{h}" fill="none" stroke="#333"/>')
        svg.append(f'<text x="{ox + w / 2}" y="{oy + h + 36}" font-size="12" text-anchor="middle">ν（从众强度）</text>')
        svg.append(f'<text transform="translate({ox - 40},{oy + h / 2}) rotate(-90)" font-size="12" text-anchor="middle">x*（分界初值估计）</text>')
        ly = oy
        for label, pts, color, dash, marker in series:
            pts = [(x, y) for x, y in pts if y is not None and not (isinstance(y, float) and math.isnan(y)) and 0 < y < 1]
            if len(pts) > 1:
                d = ' '.join(('M' if k == 0 else 'L') + f'{px(x):.1f},{py(y):.1f}' for k, (x, y) in enumerate(pts))
                svg.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2" stroke-dasharray="{dash}"/>')
            for x, y in pts:
                if marker == 'o': svg.append(f'<circle cx="{px(x):.1f}" cy="{py(y):.1f}" r="3.5" fill="none" stroke="{color}" stroke-width="1.5"/>')
                elif marker == 's': svg.append(f'<rect x="{px(x) - 3:.1f}" y="{py(y) - 3:.1f}" width="6" height="6" fill="none" stroke="{color}" stroke-width="1.5"/>')
            svg.append(f'<line x1="{ox + w + 10}" y1="{ly}" x2="{ox + w + 40}" y2="{ly}" stroke="{color}" stroke-width="2" stroke-dasharray="{dash}"/><text x="{ox + w + 44}" y="{ly + 4}" font-size="10">{esc(label)}</text>'); ly += 16
    pal = ['#1f77b4', '#d62728', '#2ca02c', '#9467bd', '#ff7f0e', '#8c564b']
    seriesL = []
    for k, a_sel in enumerate([-0.8, -0.6, -0.4, -0.2]):
        cf = [(float(nu), (-a_sel / (nu + C)) if 0 < -a_sel / (nu + C) < 1 else None) for nu in NU_D01]
        me = [(float(nu), d1_skel[(0.05, round(float(nu), 4), a_sel)]['xstar'] if d1_skel[(0.05, round(float(nu), 4), a_sel)]['cls'] == 'B' else None) for nu in NU_D01]
        st = [(float(nu), stoch_results[('D1_logit', '0.05', 200)][(round(float(nu), 4), a_sel)]['xstar'] if stoch_results[('D1_logit', '0.05', 200)][(round(float(nu), 4), a_sel)]['cls'] == 'B' else None) for nu in NU_D01]
        seriesL += [(f'D0 闭式 a={a_sel}', cf, pal[k], '', None), (f'D1 骨架 η=0.05 a={a_sel}', me, pal[k], '4,3', None), (f'D1 实测 η=0.05 N=200 a={a_sel}', st, pal[k], '', 'o')]
    panel_curve(70, 60, 420, 360, 2.0, 'D0/D1：x*(ν)（实线＝D0 闭式 |κ−μGα|/(ν+c)；虚线＝D1 有限 η 骨架；圆圈＝D1 随机实测）', seriesL)
    seriesR = []
    for k, a_sel in enumerate([-0.8, -0.6, -0.4, -0.2]):
        xu = [(float(nu), interior_unstable(d2[(round(float(nu), 4), a_sel)]['un'])) for nu in NU_D2]
        st = [(float(nu), stoch_results[('D2_allee', '', 200)][(round(float(nu), 4), a_sel)]['xstar'] if stoch_results[('D2_allee', '', 200)][(round(float(nu), 4), a_sel)]['cls'] == 'B' else None) for nu in NU_D2]
        seriesR += [(f'D2 骨架不稳定根 a={a_sel}', xu, pal[k], '', None), (f'D2 实测 N=200 a={a_sel}', st, pal[k], '', 's')]
    panel_curve(690, 60, 420, 360, 4.0, 'D2：x*(ν)（实线＝骨架不稳定根 ν x(1−x)=γ+s(1−x)/x；方块＝随机实测）', seriesR)
    svg.append('</svg>')
    (OUT / 'xstar_vs_nu.svg').write_text('\n'.join(svg), encoding='utf-8')

    # ---- 噪声检验图 ----
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1240" height="520" viewBox="0 0 1240 520" font-family="Noto Sans CJK SC, PingFang SC, Microsoft YaHei, sans-serif">', '<rect width="1240" height="520" fill="white"/>',
           '<text x="20" y="24" font-size="16" font-weight="bold">图 A-11-3　真双稳 vs 准双稳（ghost）：驻留分数 随 种群 N（T=40）与 时域 T（N=400）的变化</text>']
    def get(dyn, lab, N=None, T=None):
        for r in noise_rows:
            if r['dynamics'] == dyn and r['point'] == lab and r['resident_frac'] is not None and ((N is not None and r['N'] == N) or (T is not None and r['T'] == T and r['N'] == 400)):
                return r['resident_frac']
    def panel_noise(ox, oy, w, h, title, xs, xlabel, logx, getter):
        svg.append(f'<text x="{ox}" y="{oy - 10}" font-size="13" font-weight="bold">{esc(title)}</text>')
        def px(v): return ox + (math.log2(v) - math.log2(xs[0])) / (math.log2(xs[-1]) - math.log2(xs[0])) * w if logx else ox + (v - xs[0]) / (xs[-1] - xs[0]) * w
        def py(v): return oy + h - v * h
        for v in np.arange(0, 1.01, 0.2):
            svg.append(f'<line x1="{ox}" y1="{py(v):.1f}" x2="{ox + w}" y2="{py(v):.1f}" stroke="#ddd"/><text x="{ox - 6}" y="{py(v) + 4:.1f}" font-size="11" text-anchor="end">{v:.1f}</text>')
        for v in xs:
            svg.append(f'<line x1="{px(v):.1f}" y1="{oy + h}" x2="{px(v):.1f}" y2="{oy + h + 4}" stroke="#333"/><text x="{px(v):.1f}" y="{oy + h + 16}" font-size="11" text-anchor="middle">{v}</text>')
        svg.append(f'<rect x="{ox}" y="{oy}" width="{w}" height="{h}" fill="none" stroke="#333"/>')
        svg.append(f'<text x="{ox + w / 2}" y="{oy + h + 36}" font-size="12" text-anchor="middle">{xlabel}</text>')
        for lab, color, dash in [('TRUE', '#1f77b4', ''), ('QUASI', '#d62728', '5,3')]:
            pts = [(x, getter(lab, x)) for x in xs]; pts = [(x, y) for x, y in pts if y is not None]
            if len(pts) > 1:
                d = ' '.join(('M' if k == 0 else 'L') + f'{px(x):.1f},{py(y):.1f}' for k, (x, y) in enumerate(pts))
                svg.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2" stroke-dasharray="{dash}"/>')
            for x, y in pts:
                svg.append(f'<circle cx="{px(x):.1f}" cy="{py(y):.1f}" r="3.5" fill="{color}"/>')
        svg.append(f'<text x="{ox + w - 10}" y="{oy + 16}" font-size="11" text-anchor="end">● TRUE（骨架 2 吸引子）　◌ 虚线 QUASI（骨架 1 吸引子，ghost）</text>')
    for col, dyn in enumerate(['D2_allee', 'D1_logit']):
        ox = 70 + col * 590
        panel_noise(ox, 60, 500, 170, f'{dyn}：驻留分数 vs N（T=40，R=400）', N_LIST, 'N（种群）', True, lambda lab, N, dyn=dyn: get(dyn, lab, N=N))
        panel_noise(ox, 290, 500, 170, f'{dyn}：驻留分数 vs T（N=400，R=400）', T_LIST, 'T（时域）', True, lambda lab, T, dyn=dyn: get(dyn, lab, T=T))
    svg.append('</svg>')
    (OUT / 'noise_tests.svg').write_text('\n'.join(svg), encoding='utf-8')

    # ---------- 表格片段 ----------
    def grid_table(dyn_key, nug, getter):
        lines = ['| a \\ ν | ' + ' | '.join(f'{v:.1f}' for v in nug[::2]) + ' |', '|---|' + '---|' * len(nug[::2])]
        for a in A_GRID[::-2]:
            lines.append(f'| {a:.1f} | ' + ' | '.join(getter(float(v), float(a)) for v in nug[::2]) + ' |')
        return '\n'.join(lines)
    T = ['## 表 A：相图主表（每格为分类字母；行 a=μGα−κ，列 ν；完整 21×21 见 phase_diagram.csv）\n']
    T.append('### D0 复制动态（论文原方程，确定性）\n'); T.append(grid_table('D0', NU_D01, lambda nu, a: d0[(round(nu, 4), round(a, 4))]['cls'])); T.append('')
    T.append('### D1 logit 最佳响应＋噪声 η=0.05，N=200（随机实测；括号内为该点分界带宽度）\n')
    T.append(grid_table('D1', NU_D01, lambda nu, a: stoch_results[('D1_logit', '0.05', 200)][(round(nu, 4), round(a, 4))]['cls'] + (f"({stoch_results[('D1_logit', '0.05', 200)][(round(nu, 4), round(a, 4))]['band']:.2f})" if stoch_results[('D1_logit', '0.05', 200)][(round(nu, 4), round(a, 4))]['cls'] in ('B', 'T') and stoch_results[('D1_logit', '0.05', 200)][(round(nu, 4), round(a, 4))]['band'] == stoch_results[('D1_logit', '0.05', 200)][(round(nu, 4), round(a, 4))]['band'] else ''))); T.append('')
    T.append('### D2 传染病式 Allee 传染 N=200（随机实测；括号内为分界带宽度）\n')
    T.append(grid_table('D2', NU_D2, lambda nu, a: stoch_results[('D2_allee', '', 200)][(round(nu, 4), round(a, 4))]['cls'] + (f"({stoch_results[('D2_allee', '', 200)][(round(nu, 4), round(a, 4))]['band']:.2f})" if stoch_results[('D2_allee', '', 200)][(round(nu, 4), round(a, 4))]['cls'] in ('B', 'T') and stoch_results[('D2_allee', '', 200)][(round(nu, 4), round(a, 4))]['band'] == stoch_results[('D2_allee', '', 200)][(round(nu, 4), round(a, 4))]['band'] else ''))); T.append('')
    T.append('### D1 有限 η 骨架（确定性均值动态）随 η 的 B 区收缩（仅 B 区计数；逐格见 phase_diagram.csv dynamics=D1_skel_eta）\n')
    T.append('| η | B 点数（/441） | 与 skel0 分类不同点数 | 骨架不稳定根 x_u 相对 D0 x* 的平均位移 | 实测带中点相对 D0 的平均位移 | corr(位移, x*−0.5) |\n|---|---|---|---|---|---|')
    for eta in ETA_LIST:
        s = summ.get(f'D1_skel_eta{eta}_xstar_shift_vs_D0', {})
        T.append(f"| {eta} | {class_counts[f'D1_skel_eta|eta={eta}|N=']['B']} | {check_rows[3 + ETA_LIST.index(eta)]['value'].split(' / ')[0]} | {s.get('mean_dx_u', '')} | {s.get('mean_dx_emp', '')} | {s.get('corr_dx_with_xcf_minus_0p5', '')} |")
    T.append('\n### 各运行分类计数\n')
    T.append('| dynamics \\ class | B | Z | M | U | T |\n|---|---|---|---|---|---|')
    for k, v in class_counts.items():
        T.append(f"| {k} | {v.get('B', 0)} | {v.get('Z', 0)} | {v.get('M', 0)} | {v.get('U', 0)} | {v.get('T', 0)} |")
    T.append('\n### 标志计数（噪声诱导/噪声消灭）\n')
    for k, v in flag_counts.items(): T.append(f'- {k}: {v}')
    T.append('\n## 表 B：论文数值点 a=−0.3（κ=0.3, μG=1, α=0）处的 x*\n')
    T.append('| dynamics | ν | 分类 | x* 实测（带中点） | 带宽 | 闭式/骨架参照 |\n|---|---|---|---|---|---|')
    for nu, row in pp.items():
        cf = row['x_cf']; T.append(f"| D0 | {nu} | {row['D0']} | {row['D0_x'] if row['D0_x'] is not None else '—'} | 0 | {cf} |")
        for eta in ETA_LIST: T.append(f"| D1 骨架 η={eta} | {nu} | {row[f'D1skel_eta{eta}']} | {row[f'D1skel_eta{eta}_x'] if row[f'D1skel_eta{eta}_x'] is not None else '—'} | — | {cf} |")
        for eta, N in [(0.05, 200), (0.1, 200), (0.05, 2000)]: T.append(f"| D1 随机 η={eta} N={N} | {nu} | {row[f'D1_eta{eta}_N{N}']} | {row[f'D1_eta{eta}_N{N}_x'] if row[f'D1_eta{eta}_N{N}_x'] is not None else '—'} | {row[f'D1_eta{eta}_N{N}_band'] if row[f'D1_eta{eta}_N{N}_band'] is not None else '—'} | {cf} |")
    for nu, row in pp2.items():
        T.append(f"| D2 骨架 | {nu} | {row['D2skel']} | {row['D2skel_x'] if row['D2skel_x'] is not None else '—'} | — | x_u={row['x_u']}（x_lo={row['x_lo']}, x_hi={row['x_hi']}） |")
        for N in [200, 2000]: T.append(f"| D2 随机 N={N} | {nu} | {row[f'D2_N{N}']} | {row[f'D2_N{N}_x'] if row[f'D2_N{N}_x'] is not None else '—'} | {row[f'D2_N{N}_band']} | x_u={row['x_u']} |")
    T.append('\n## 表 C：噪声检验（TRUE vs QUASI）\n')
    T.append('| dynamics | point | ν | x_start | thr | N | T | R | 驻留分数 | 平均驻留时间 | 终态落低态比例 | 确定性驻留时间 | 骨架吸引子数 |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for r in noise_rows:
        T.append(f"| {r['dynamics']} | {r['point']} | {r['nu']} | {r['x_start']} | {r['thr']} | {r['N']} | {r['T']} | {r['R']} | {r['resident_frac']} | {r['mean_residence']} | {r['frac_xT_below_low_plus_0p05']} | {r['det_residence_time']} | {r['skel_attractors']} |")
    T.append('\n## 表 C2：准双稳审计（骨架单稳、随机实测 T=30 呈阶梯双态的点；时域扩展后应退回单态）\n')
    T.append('| dynamics | η | N | ν | a | 骨架类 | 骨架吸引子 | T=30 类 | x_lo/x_hi @30 | T=60 类 | x_lo/x_hi @60 | T=120 类 | x_lo/x_hi @120 |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for r in quasi_rows:
        T.append(f"| {r['dynamics']} | {r['eta']} | {r['N']} | {r['nu']} | {r['a']} | {r['skel_cls']} | {r['skel_x']} | {r['cls_T30']} | {r['x_lo_T30']}/{r['x_hi_T30']} | {r['cls_T60']} | {r['x_lo_T60']}/{r['x_hi_T60']} | {r['cls_T120']} | {r['x_lo_T120']}/{r['x_hi_T120']} |")
    summ['quasi_audit'] = quasi_rows; summ['d2_s0_sensitivity'] = s0_rows
    T.append('\n## 表 C3：D2 自发采纳基率 s0 敏感性（论文数值点 a=−0.3 的双稳 ν 窗口，骨架）\n')
    T.append('| s0 | a | ν_lo | ν_hi | 窗宽 |\n|---|---|---|---|---|')
    for r in s0_rows: T.append(f"| {r['s0']} | {r['a']} | {r['nu_lo']} | {r['nu_hi']} | {r['width']} |")
    T.append('\n## 表 D：内部核对\n')
    T.append('| check | value | expected |\n|---|---|---|')
    for r in check_rows: T.append(f"| {r['check']} | {r['value']} | {r['expected']} |")
    (OUT / 'tables.md').write_text('\n'.join(T) + '\n', encoding='utf-8')

    json.dump(summ, open(OUT / 'summary.json', 'w'), ensure_ascii=False, indent=1, default=str)
    elapsed = time.time() - T_START
    (OUT / 'time.log').write_text('\n'.join(log) + f'\n[{elapsed:7.1f}s] TOTAL\n', encoding='utf-8')
    print('\n'.join(log)); print(json.dumps(summ['class_counts'], indent=0)); print(json.dumps(summ['flag_counts'], indent=0))

if __name__ == '__main__':
    main()
