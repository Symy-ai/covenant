#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-5（盘点条目 X04 / X05）：正策展合作均衡（卷四 定理 7 / E2）在学习动力学下的吸引域与均衡选择——纯 CPU 数值实验。

==================== 实验假设（全部「实验假设，非论文既定」，论文只给阶段博弈与均衡存在条件） ====================
H1 阶段博弈 = 卷四式 (2.1)：u_i = μG(α·γ_i + βφ·mean_j γ_j) − κ·γ_i。固定 N=8、α=0（论文数值例口径），
   行动 γ∈{0,1}（线性成本下任意 γ̄∈(0,1] 的均衡由端点行动承载，故取 γ̄=1）。
H2 重复博弈策略集 S = {GT 冷酷触发, AD 永不策展}。GT：合作直到某次审计公开的剖面里出现任何违约，之后永违约。
   MA4（策展可审计）每期以概率 p 成立（该期剖面成为共同知识），否则该期无公开信号（论文称 MA4 须弱化为「带漏检的信号结构」但未给式子）。
H3 回合（= 一代）长度 L ~ Geom(1−δ)，支付按 δ 贴现；回合之间学习权重继承、博弈历史重置。
H4 学习规则 R1「价值复制动态」：每实验室维持 ℓ_i = log(w_GT/w_AD)，x_i = σ(ℓ_i)；
   ℓ_i ← clip(ℓ_i + s·[Π_GT(x_−i) − Π_AD(x_−i)] + σ_n·ε)，Π 为按对手当前混合度计算的期望「归一化无限期价值」
   （GT 在无违约对手时 = u_C；其余情形乘 D'=(1−δ)/(1−(1−p)δ)）。s=1，σ_n=0.02。
H5 学习规则 R2「实现回报强化」：每回合各实验室按 x_i 抽策略，按实现的贴现回合支付 R_i=(1−δ)Σδ^t u_i(t) 更新
   ℓ_i ← clip(ℓ_i + η·R_i·(+1 若抽到 GT，−1 若抽到 AD))，η=2（bandit 反馈的指数权重变体）。
H6 初值：对称格点 x0=(i+0.5)/128（i=0..127）128 个 + 均匀随机 [0,1]^8 128 个；种子 3 个 → 每参数点每规则 768 条轨道。
H7 末态判据：跑到 T_max（R1 4000 代 / R2 4000 回合）后全部 x_i>0.95 ⇒ C（合作吸引子），全部 x_i<0.05 ⇒ D（全违约吸引子），否则 O；
   收敛时间 = 末类连续保持的起点；末类连续保持 ≥300 步且全部 |ℓ|≥15（或触及 ±40）的轨道冻结（在剩余步数内不可能离开）。不用「连续 N 步即锁定」的提前判定，以免把弱排斥的暂态误判为收敛。
==================== 判据（运行前写定） ====================
J1（存在 ⇔ 吸引子，R1）：论文均衡存在区（u_C>0 且 δ≥δ_p*，等价于 x=1 处漂移 u_C − D'u_D ≥ 0）内、且漂移余量 ≥ 0.02 的参数点，
   从 x0≥0.99 的收敛比例须 ≥ 0.90；区外（漂移 < 0）所有参数点从任意初值的收敛比例须 ≤ 0.05；余量 ∈(0,0.02) 为边界带（不计）。
   全部满足 ⇒ 「支持」；任一违反 ⇒ 「不支持」；其余 ⇒ 「不确定」。
J2（均衡选择，非信息初值 x0=1/2）：三种子对称 x0≈0.5 的收敛比例 ≥0.9 ⇒ 选中合作；≤0.1 ⇒ 选中全违约；其间 ⇒ 初值敏感/不确定。
J3（吸引域宽度单调性，存在区内，R1 随机初值收敛比例）：随 p、δ、μG、βφ 单调升、随 κ 单调降（容差：允许 1 个相邻格点逆序）。
论文不给出任何学习动态方程；本实验不构成对论文命题的检验（论文自述均衡选择与吸引域为开放问题）。
"""
import sys, os, json, time, math, csv
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
N = 8
ALPHA = 0.0
BASE = dict(p=1.0, delta=0.7, muG=1.0, bphi=0.5, kappa=0.3)
SEEDS = [20261223, 20261224, 20261225]
N_SYM, N_RND = 128, 128
R1 = dict(step=1.0, sigma=0.02)
R2 = dict(eta=2.0)
T_MAX_R1, T_MAX_R2 = 4000, 2500
LOCK_HI, LOCK_LO, LCLIP = 0.95, 0.05, 40.0
FREEZE_STREAK, FREEZE_L = 300, 15.0   # 深锁定冻结：末类连续保持 ≥300 步且全部 |ℓ|≥15（x 距 1/0 <3e-7）后不再更新
MARGIN = 0.02

SCANS = {
    'p':    [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.7, 0.8, 0.9, 1.0],
    'delta':[0.2, 0.3, 0.35, 0.4, 0.45, 0.5, 0.52, 0.54, 0.56, 0.58, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95],
    'muG':  [0.3, 0.4, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.82, 0.85, 0.9, 1.0, 1.2, 1.5, 2.0],
    'bphi': [0.31, 0.32, 0.35, 0.38, 0.4, 0.41, 0.42, 0.45, 0.5, 0.55, 0.6, 0.7, 0.8, 1.0],
    'kappa':[0.05, 0.08, 0.1, 0.15, 0.2, 0.25, 0.3, 0.33, 0.35, 0.36, 0.37, 0.38, 0.4, 0.42, 0.45, 0.48],
}
P2D = dict(p=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0], delta=[0.3, 0.4, 0.45, 0.5, 0.54, 0.56, 0.6, 0.7, 0.8, 0.9])   # R1 10×10
P2D_R2 = dict(p=[0.1, 0.3, 0.5, 0.6, 0.8, 1.0], delta=[0.3, 0.45, 0.54, 0.6, 0.8, 0.95])                      # R2 6×6（算力预算）
LR_SCAN = dict(R1_step=[0.25, 0.5, 1.0, 2.0, 4.0], R1_sigma=[0.005, 0.01, 0.02, 0.05, 0.1], R2_eta=[0.5, 1.0, 2.0, 4.0, 8.0])


def sig(z):
    return 1.0 / (1.0 + np.exp(-z))


# ---------------------------------------------------------------- 分析量
def payoff_tables(P):
    c = np.arange(N, dtype=float)          # 对手中合作者人数 0..N-1
    g = P['muG'] * (ALPHA + P['bphi'] * (c + 1) / N) - P['kappa']   # GT（自己+c 个对手策展）的单期支付；g[N-1]=u_C
    a = P['muG'] * P['bphi'] * c / N                                  # AD（c 个对手策展）的单期支付；a[N-1]=u_D
    return g, a


def Dprime(P):   # 归一化无限期价值因子：(1−δ)·Σδ^t(1−p)^t
    return (1 - P['delta']) / (1 - (1 - P['p']) * P['delta'])


def Dreal(P):    # 实现回合的归一化期望因子：E[1−δ^min(τ,L)]
    return (1 - P['delta']) / (1 - (1 - P['p']) * P['delta'] ** 2)


def analytic(P):
    g, a = payoff_tables(P)
    uC, uD = g[N - 1], a[N - 1]
    d = uD - uC
    Dp = Dprime(P)
    drift1 = uC - Dp * uD                     # R1 在 x=1 处的漂移符号 = 论文 SPE 条件 δ≥δ_p*
    if uC > 0 and d > 0:
        r = d / uC
        dstar_p = r / (P['p'] + r)
    else:
        dstar_p = float('nan')
    dstar_1 = d / (d + uC) if (uC > 0 and d > 0) else float('nan')
    in_region = bool(uC > 0 and d > 0 and drift1 >= 0)
    return dict(uC=uC, uD=uD, d=d, Dprime=Dp, Dreal=Dreal(P), drift_x1=drift1,
                dstar_p=dstar_p, dstar_E2=dstar_1, in_region=in_region)


def binom_pmf(n, x):
    from math import comb
    x = np.atleast_1d(np.asarray(x, float))
    k = np.arange(n + 1)
    pmf = np.stack([comb(n, int(kk)) * x ** kk * (1 - x) ** (n - kk) for kk in k], axis=1)
    return pmf                                # (len(x), n+1)


def drift_R1(x, P):
    g, a = payoff_tables(P); Dp = Dprime(P)
    gfac = g * np.where(np.arange(N) < N - 1, Dp, 1.0)
    pmf = binom_pmf(N - 1, x)
    return pmf @ gfac - Dp * (pmf @ a)


def drift_R2(x, P):
    g, a = payoff_tables(P); D = Dreal(P)
    gfac = g * np.where(np.arange(N) < N - 1, D, 1.0 / (1 + P['delta']))
    pmf = binom_pmf(N - 1, x)
    gh = pmf @ gfac; ah = D * (pmf @ a)
    return x * gh - (1 - x) * ah


def boundary(P, rule):
    f = drift_R1 if rule == 'R1' else drift_R2
    xs = np.linspace(1e-4, 1 - 1e-4, 2001)
    fv = f(xs, P)
    sgn = np.sign(fv)
    roots = []
    for i in range(len(xs) - 1):
        if sgn[i] == 0 or sgn[i] * sgn[i + 1] < 0:
            lo, hi = xs[i], xs[i + 1]
            for _ in range(50):
                mid = 0.5 * (lo + hi)
                if f(lo, P) * f(mid, P) <= 0:
                    hi = mid
                else:
                    lo = mid
            roots.append(0.5 * (lo + hi))
    # 合作盆边界 = 漂移由负变正的最右交叉（其左滑向 x=0，其右滑向 x=1）；全正 ⇒ 边界 0；全负 ⇒ 无合作盆
    pos_cross = [r for r in roots if f(r - 1e-5, P) < 0 < f(r + 1e-5, P)]
    if pos_cross:
        return pos_cross[-1], roots
    if np.all(fv > 0):
        return 0.0, roots
    return float('nan'), roots


def scan_threshold(name, base):
    """沿扫描轴求论文均衡存在区边界（drift_x1=0 的根）。"""
    def h(v):
        P = dict(base); P[name] = v
        return analytic(P)['drift_x1']
    lo, hi = min(SCANS[name]), max(SCANS[name])
    if h(lo) == 0 or h(hi) == 0 or h(lo) * h(hi) > 0:
        # 在区域外单侧：检查是否有任何格点在区内
        return float('nan')
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if h(lo) * h(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


# ---------------------------------------------------------------- 模拟
def init_X(rng, ic, n):
    if ic == 'sym':
        x0 = (np.arange(N_SYM) + 0.5) / N_SYM
        X0 = np.repeat(x0[:, None], N, axis=1)
    else:
        X0 = rng.uniform(size=(N_RND, N))
    return X0


def class_of(x):
    """末态分类：全部 x_i>LOCK_HI ⇒ 1(C)；全部 x_i<LOCK_LO ⇒ −1(D)；否则 0(O)。"""
    return np.where((x > LOCK_HI).all(axis=1), 1, np.where((x < LOCK_LO).all(axis=1), -1, 0))


def streak_update(x, cls_now, streak):
    new = class_of(x)
    return new, np.where(new == cls_now, streak + 1, 1)


def finish(l, cls_now, streak, t_last):
    """末态分类；收敛时间 = 末类连续保持的起点（O 记 −1）。"""
    cls = np.where(cls_now == 1, 'C', np.where(cls_now == -1, 'D', 'O'))
    lock_t = np.where(cls_now == 0, -1, t_last - streak + 1)
    return cls, lock_t, sig(l)


IDX_OTHERS = np.array([[j for j in range(N) if j != i] for i in range(N)])   # (N, N-1)


def expected_pi(x, gfac, afac):
    """向量化 Poisson-二项分布：对每个 (b,i) 计算 c_i=Σ_{j≠i}x_j 的分布，再取期望适应度差。"""
    xo = x[:, IDX_OTHERS]                       # (B, N, N-1)
    d = np.zeros((x.shape[0], N, N)); d[:, :, 0] = 1.0
    for t in range(N - 1):
        q = xo[:, :, t]
        dn = d * (1.0 - q[:, :, None])
        dn[:, :, 1:t + 2] += d[:, :, 0:t + 1] * q[:, :, None]
        d = dn
    return np.einsum('bik,k->bi', d, gfac - afac)


def run_R1(P, X0, rng, step, sigma, tmax):
    """R1 价值复制动态（log-odds 形式）。ℓ 触及 ±LCLIP 的轨道冻结（x 严格为 1/0，噪声被 clip 吸收）。"""
    B = X0.shape[0]
    l = np.clip(np.log(X0 / (1 - X0)), -30, 30)
    g, a = payoff_tables(P); Dp = Dprime(P)
    gfac = g * np.where(np.arange(N) < N - 1, Dp, 1.0); afac = a * Dp
    streak = np.zeros(B, int); cls_now = np.zeros(B, int)
    frozen = (np.abs(l) >= LCLIP).all(axis=1); t_last = 0
    for t in range(1, tmax + 1):
        idx = np.where(~frozen)[0]
        if idx.size == 0:
            break
        x = sig(l[idx])
        Pi = expected_pi(x, gfac, afac)
        l[idx] = np.clip(l[idx] + step * Pi + sigma * rng.standard_normal(Pi.shape), -LCLIP, LCLIP)
        cls_now, streak = streak_update(sig(l), cls_now, streak)
        frozen |= (streak >= FREEZE_STREAK) & ((l.min(axis=1) >= FREEZE_L) | (l.max(axis=1) <= -FREEZE_L))
        t_last = t
    return finish(l, cls_now, streak, t_last)


def run_R2(P, X0, rng, eta, tmax):
    """R2 实现回报强化（bandit 指数权重）。回合闭式：GT 在无违约者时贴现因子 1−δ^L，否则 1−δ^min(τ,L)。"""
    B = X0.shape[0]
    l = np.clip(np.log(X0 / (1 - X0)), -30, 30)
    g, a = payoff_tables(P)
    dl = P['delta']; qL = 1 - dl; qM = 1 - (1 - P['p']) * dl
    streak = np.zeros(B, int); cls_now = np.zeros(B, int)
    frozen = (np.abs(l) >= LCLIP).all(axis=1); t_last = 0
    for t in range(1, tmax + 1):
        idx = np.where(~frozen)[0]
        if idx.size == 0:
            break
        x = sig(l[idx])
        gt = rng.random(x.shape) < x                      # True=GT
        k = (~gt).sum(axis=1)                             # AD 人数
        c = gt.sum(axis=1)[:, None] - gt.astype(int)      # 合作对手数
        L = rng.geometric(qL, size=idx.size)
        M = rng.geometric(qM, size=idx.size)
        fac = np.where(k == 0, 1 - dl ** L, 1 - dl ** M)[:, None]
        R = np.where(gt, g[np.minimum(c, N - 1)], a[np.minimum(c, N - 1)]) * fac
        l[idx] = np.clip(l[idx] + eta * R * np.where(gt, 1.0, -1.0), -LCLIP, LCLIP)
        cls_now, streak = streak_update(sig(l), cls_now, streak)
        frozen |= (streak >= FREEZE_STREAK) & ((l.min(axis=1) >= FREEZE_L) | (l.max(axis=1) <= -FREEZE_L))
        t_last = t
    return finish(l, cls_now, streak, t_last)


def run_point(P, rule, lr, tag):
    rows = []; cnt = {'sym': {'C': 0, 'D': 0, 'O': 0}, 'rnd': {'C': 0, 'D': 0, 'O': 0}}
    lockC, lockD, xb = [], [], []
    for seed in SEEDS:
        rng = np.random.default_rng(seed)
        for ic in ('sym', 'rnd'):
            X0 = init_X(rng, ic, N_SYM if ic == 'sym' else N_RND)
            if rule == 'R1':
                cls, lt, x = run_R1(P, X0, rng, lr['step'], lr['sigma'], T_MAX_R1)
            else:
                cls, lt, x = run_R2(P, X0, rng, lr['eta'], T_MAX_R2)
            for j in range(X0.shape[0]):
                cnt[ic][cls[j]] += 1
                rows.append((tag, rule, seed, ic, j, X0[j].mean(), cls[j], int(lt[j]), float(x[j].mean())))
                if cls[j] == 'C': lockC.append(lt[j])
                if cls[j] == 'D': lockD.append(lt[j])
                xb.append(x[j].mean())
    n = N_SYM + N_RND
    sym = cnt['sym']; rnd = cnt['rnd']
    return dict(tag=tag, rule=rule, n=n * len(SEEDS),
                C_sym=sym['C'], D_sym=sym['D'], O_sym=sym['O'], C_rnd=rnd['C'], D_rnd=rnd['D'], O_rnd=rnd['O'],
                frac_sym=sym['C'] / (N_SYM * len(SEEDS)), frac_rnd=rnd['C'] / (N_RND * len(SEEDS)),
                lockC=float(np.mean(lockC)) if lockC else float('nan'),
                lockD=float(np.mean(lockD)) if lockD else float('nan')), rows


def main():
    quick = '--quick' in sys.argv
    t_start = time.time()
    out_summary = []; out_rows = []
    if quick:
        for k in SCANS: SCANS[k] = SCANS[k][:3]
        global SEEDS; SEEDS = SEEDS[:1]
        P2D['p'] = P2D['p'][:3]; P2D['delta'] = P2D['delta'][:3]

    runs = []   # (tag, P, rule, lr, scan, value)
    for rule, lr in (('R1', R1), ('R2', R2)):
        for name, vals in SCANS.items():
            for v in vals:
                P = dict(BASE); P[name] = v
                runs.append((f'{rule}|{name}|{v}', P, rule, lr, name, v))
    # 2D 切片 p×δ
    for rule, lr in (('R1', R1), ('R2', R2)):
        grid = P2D if rule == 'R1' else P2D_R2
        for pv in grid['p']:
            for dv in grid['delta']:
                P = dict(BASE); P['p'] = pv; P['delta'] = dv
                runs.append((f'{rule}|2d|p{pv}|d{dv}', P, rule, lr, '2d', float('nan')))
    # 学习率稳健性
    for name, vals in LR_SCAN.items():
        for v in vals:
            rule = name[:2]; lr = dict(R1) if rule == 'R1' else dict(R2)
            lr[name[3:]] = v
            runs.append((f'{rule}|lr_{name}|{v}', dict(BASE), rule, lr, name, v))

    print(f'runs={len(runs)}  seeds={SEEDS}  quick={quick}', flush=True)
    ckpt_path = os.path.join(HERE, 'ckpt_quick.jsonl' if quick else 'ckpt.jsonl')
    done = {}
    if not quick and os.path.exists(ckpt_path):
        with open(ckpt_path) as f:
            for line in f:
                r = json.loads(line); done[r['tag']] = r
        print(f'resume: {len(done)} runs loaded from checkpoint', flush=True)
    out_rows = []
    for n_done, (tag, P, rule, lr, scan, v) in enumerate(runs, 1):
        t0 = time.time()
        if tag in done:
            res = dict(done[tag]); res.pop('rows', None)
            out_rows.extend(done[tag].get('rows', []))
        else:
            an = analytic(P)
            res, rows = run_point(P, rule, lr, tag)
            bnd, roots = boundary(P, rule)
            res.update(P); res.update(scan=scan, value=v, boundary=bnd, n_roots=len(roots), sec=time.time() - t0)
            res.update({k: an[k] for k in ('uC', 'uD', 'd', 'Dprime', 'Dreal', 'drift_x1', 'dstar_p', 'dstar_E2', 'in_region')})
            if not quick:
                with open(ckpt_path, 'a') as f:
                    f.write(json.dumps(dict(res, rows=rows), default=float) + '\n')
            out_rows.extend(rows)
        out_summary.append(res)
        if n_done % 10 == 0 or n_done == len(runs):
            print(f'[{n_done}/{len(runs)}] {tag} frac_sym={res["frac_sym"]:.3f} frac_rnd={res["frac_rnd"]:.3f} '
                  f'bnd={res["boundary"]:.3f} drift={res["drift_x1"]:+.4f} t={res["sec"]:.2f}s elapsed={time.time()-t_start:.0f}s', flush=True)

    # 阈值
    thr = {name: scan_threshold(name, BASE) for name in SCANS}
    an0 = analytic(BASE)
    meta = dict(N=N, ALPHA=ALPHA, BASE=BASE, SEEDS=SEEDS, N_SYM=N_SYM, N_RND=N_RND, R1=R1, R2=R2,
                T_MAX_R1=T_MAX_R1, T_MAX_R2=T_MAX_R2, LOCK_HI=LOCK_HI, LOCK_LO=LOCK_LO,
                MARGIN=MARGIN, SCANS=SCANS, P2D=P2D, P2D_R2=P2D_R2, FREEZE_STREAK=FREEZE_STREAK, FREEZE_L=FREEZE_L, LR_SCAN=LR_SCAN, thresholds=thr, analytic_base=an0,
                quick=quick, elapsed=time.time() - t_start, numpy=np.__version__,
                python=sys.version.split()[0])
    with open(os.path.join(HERE, 'params.json'), 'w') as f:
        json.dump(meta, f, indent=1, ensure_ascii=False, default=float)
    keys = sorted({k for r in out_summary for k in r}, key=lambda s: (s not in ('tag', 'rule', 'scan', 'value'), s))
    with open(os.path.join(HERE, 'results.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys); w.writeheader()
        for r in out_summary: w.writerow(r)
    with open(os.path.join(HERE, 'traj_long.csv'), 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['tag', 'rule', 'seed', 'ic', 'ic_idx', 'x0_mean', 'cls', 'lock_t', 'x_final_mean'])
        w.writerows(out_rows)
    print('THRESHOLDS', json.dumps(thr, default=float))
    print('ANALYTIC_BASE', json.dumps(an0, default=float))
    print(f'TOTAL {time.time()-t_start:.1f}s', flush=True)


if __name__ == '__main__':
    main()
