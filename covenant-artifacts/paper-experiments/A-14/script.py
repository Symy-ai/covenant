#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-14（盘点条目 X49）：多智能体强化学习类动力学下的吸引盆宽度与收敛率——纯 CPU 数值实验。
真源：卷七 L755 / 卷五 L701「实验议程应使用演化学习、no-regret 动态或多智能体 RL 模拟测量吸引盆宽度，而不仅报告阈值点的参数值」。
只补 A-5（R1/R2）与 A-6（FP/HEDGE/RD/LRD/WF）未覆盖的动力学类：多智能体 RL（独立学习者，同时学习）。

==================== 实验假设（全部「实验假设，非论文既定」；论文只给阶段博弈与均衡存在条件，不给任何学习规则） ====================
G1（沿用 A-5 的支付结构与锚点参数）
E1 阶段博弈 = 卷四式 (2.1)：u_i = μG(α·γ_i + βφ·c/N) − κ·γ_i，c=Σγ_j；N=8、α=0、μG=1、βφ=0.5、κ=0.3、δ=0.7（A-5 BASE，论文 E2 数值例口径）⇒ u_C=0.2、u_D=0.4375、d=0.2375、δ*_E2=0.542857。锚点 p=1（完美公开监测，A-5 基线），变体 p=0.7。
E2 重复博弈（逐期行动，非回合制）：每期 N 个主体同时选 γ_i∈{0,1}；每期以概率 p 公开该期剖面（A-5 H2 的弱化 MA4），否则无公开信号。
   公开状态 s∈{clean, flagged}：flagnext = public ∧ (c<N)。两种状态表示（实验假设，论文未给）：
   Sinf＝flagged 一旦出现即永久（冷酷触发 GT 的状态表示）；S1＝flagged 只保留一期（一期记忆）。
E3 学习者：N 个独立 Q 学习者同时学习（无通信、无对手模型），tabular Q(s,a)，TD(0)：Q(s,a) += α_Q[r + δ·max_a' Q(s',a') − Q(s,a)]，γ=δ=0.7（论文贴现因子）。四种算法：
   QEG＝Q 学习 + ε-greedy（以概率 ε 在 {C,D} 中均匀随机，否则取 argmax Q，初值加 1e-9 抖动破平局）；
   SQA＝Q 学习 + Boltzmann 策略 π(a|s) ∝ exp(Q(s,a)/τ)（梯度上升 softmax Q 类）；
   AC ＝一步 actor-critic（策略梯度类）：π(a|s)=softmax(θ_s(a)/τ)，δ_t = r + δV(s') − V(s)，θ_s(a) += η_θ·δ_t·(1[a=a_t]−π(a_t|s))，V(s) += η_V·δ_t；
   QSB＝策略层 Q 学习 + ε-greedy（与 A-5 R2 同一回合结构：每回合按 L~Geom(1−δ) 抽长度、各主体选 {GT,AD}，K=AD 人数，
        τ~Geom(p) 为首次公开期，m=min(τ,L)（K=0 取 L），R_GT=(1−δ^m)[μGβφ(N−K)/N−κ]，R_AD=(1−δ^m)·μGβφ(N−K)/N，Q(strat)+=α(R−Q)，无状态）。
E4 探索率 r_0 与衰减方案：QEG/QSB 的 ε_0∈{0.01,0.05,0.1,0.2}；SQA/AC 的 τ_0 = frac×d，frac∈{0.05,0.1,0.2,0.5}，d=0.2375（合作结果处的偏离增益，支付尺度）。
   衰减：const（r_t=r_0）、exp_f（r_0·0.995^t）、exp_s（r_0·0.9995^t）、poly（r_0/sqrt(1+t/500)）。学习率 α_Q=0.1、η_θ=0.5、η_V=0.1；敏感性 α_Q(η_θ)∈{0.02,0.05,0.2,0.5}（r_0 第二档、exp_s）。T=5000 期。
E5 初值（=盆坐标）：对称 g0∈(−1,1) 128 格点，Q_i(s,C)=g0/2、Q_i(s,D)=−g0/2（所有主体、所有状态同）；随机 Q_i(s,a)~U(−1,1)^{8×2×2} 128 个；AC 的 θ 同法；QSB 的 Q(GT)/Q(AD) 同法。种子 4 个，每格 1024 条轨道。
E6 G1 末态：末 500 期平均合作率 ≥0.95 ⇒ C（合作吸引子），≤0.05 ⇒ D（全违约），否则 O；收敛时间 = 末 500 期之前起、窗口 100 期合作率持续满足类条件的起点（O 记 −1）。

G2（沿用 A-6 的支付结构与锚点参数）
E7 阶段博弈 = 卷四 §3.2/命题 5（A-6 E2，归一化同 A-6）：AI（行，{C,D}）u_C=1，u_D(p)=1+[G/V_C−1+δ^k(1−p)^k]，p=p_l+(p_e−p_l)·y；审计者（列，{L,E}）u_E−u_L=x−λ̄。
   锚点：λ̄=0.14、G=15、q_J^e=0.5、q_J^l=0.05、q_O 固定=0（FOC 角点，b_O=0.1）、R=6、δ=0.95、ψ=0.2、k=5 ⇒ p_k*=0.123628、μ*=0.1636（A-6 锚点 S0）。
E8 支付按对手**当前混合策略**计算（与 A-6 全部动力学同口径：x=AI 当期选 D 的概率，y=审计者当期选 E 的概率），而非按对手当期实现的纯行动；两方独立学习、同时更新；无状态（单状态），Q 学习 γ=0（γ>0 仅把 Q 整体缩放 1/(1−γ)，等价于 τ 缩放）。算法同 E3 的 QEG/SQA/AC；τ_0=frac×Δ，Δ=u_D(p_l)−u_D(p_e)=0.5745。T=10000 期。
E9 初值：31×31 格点 (x0,y0)=((i+0.5)/31,(j+0.5)/31)（A-6 同网格）+64 个 U(0,1)^2；SQA/AC 的初策略恰为 (x0,y0)（θ 差 = τ_0·logit(x0)）；QEG 的 x0>1/2 ⇒ 初始贪心为 D（幅值仅影响学习速度）。种子 3 个，每格 3075 条轨道。
E10 G2 收敛口径（三种并报）：(a) 累计频率口径 z_t=(n_D(t)/t, n_E(t)/t)（与 A-6 的 FP 信念同构），每 50 期检查一次，‖z_t−(λ̄,μ*)‖_∞<ε 且此后不再离开 ⇒ 收敛，t_conv=首次进入的检查点；(b) 末窗 2500 期频率距离<ε；(c) 末次迭代策略距离<ε。ε=0.02（A-6 主判据）。
E11 对照「双方同时学习」：单侧学习对照——审计者固定在 y=μ*、仅 AI 学习；AI 固定在 x=λ̄、仅审计者学习（r_0∈{0.05,0.2}×{const,exp_s}）。

==================== 判据（运行前写定） ====================
J-G1（盆宽，锚点 Sinf/p=1）：按算法取 16 格中最大对称初值收敛比例 B_sym^max：≥0.5 ⇒ 宽；[0.05,0.5) ⇒ 窄；<0.05 ⇒ 消失。
J-G1′（中性初值选择，A-5 J2 同构）：|g0|≤1/16 的 8 个对称初值×4 种子=32 条轨道的 C 比例：某格 ≥0.9 ⇒ 可选中合作；全部 16 格 ≤0.1 ⇒ 选中全违约；其余 ⇒ 初值敏感。
   G1 判决三选一：支持（RL 可从非信息初值学到合作均衡）⇔ 某格中性比例≥0.9；不支持 ⇔ 全部格中性比例≤0.1；否则 不确定。容差：比例 ±0.02（128 格点分辨率 1/128）。
J-G2（锚点）：按算法在 16 格上的累计频率口径收敛率：≥8 格 ≥0.9 ⇒ 落在 FP 侧（A-6 FP=1.0）；0 格 ≥0.5 ⇒ 落在 HEDGE/RD 侧（A-6 <0.5）；否则 中间/依赖参数。末次迭代口径同法并报。
J-总（针对「两类均衡存在 ⇒ 多智能体 RL 可学到/盆非平凡」）：支持 ⇔ G1 支持 ∧ G2 FP 侧；不支持 ⇔ G1 不支持 ∧ G2 HEDGE/RD 侧；否则 不确定。
"""
import os, sys, json, time, math, csv
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = 20261223

# ---------------------------------------------------------------- G1
N = 8
G1 = dict(N=N, alpha=0.0, muG=1.0, bphi=0.5, kappa=0.3, delta=0.7)
G1_T = 3000
G1_SEEDS = [20261223, 20261224, 20261225, 20261226]
N_SYM, N_RND = 128, 128
G1_ENVS = [('Sinf', 1.0), ('Sinf', 0.7), ('S1', 1.0), ('S1', 0.7)]
G1_WIN, G1_FINAL = 100, 500
HI, LO = 0.95, 0.05

# ---------------------------------------------------------------- G2
K = 5.0; R_EX = 6.0; DELTA2 = 0.95; PSI = 0.2
VC = R_EX / (1.0 - DELTA2 * (1.0 - PSI))
G2 = dict(lam=0.14, G=15.0, qje=0.5, qjl=0.05, R=R_EX, delta=DELTA2, psi=PSI, k=K, qO=0.0, b_O=0.1)
G2_T = 10000; G2_NIC = 31; G2_NRND = 64; G2_CKPT = 50; G2_WIN = 2500
G2_SEEDS = [20261223, 20261224, 20261225]
EPS_NE = 0.02

ALGOS_G1 = ['QEG', 'SQA', 'AC', 'QSB']
ALGOS_G2 = ['QEG', 'SQA', 'AC']
RATES_EPS = [0.01, 0.05, 0.1, 0.2]
RATES_FRAC = [0.05, 0.1, 0.2, 0.5]
DECAYS = ['const', 'exp_f', 'exp_s', 'poly']
LR = dict(Q=0.1, theta=0.5, v=0.1)
LR_SENS = [0.02, 0.05, 0.2, 0.5]
LOGIT_CLIP = 50.0


# ---------------------------------------------------------------- 分析量
def g1_quant(P=G1, p=1.0):
    N_, a, muG, bphi, kappa, delta = P['N'], P['alpha'], P['muG'], P['bphi'], P['kappa'], P['delta']
    uC = muG * (a + bphi) - kappa
    uD = muG * bphi * (N_ - 1) / N_
    d = uD - uC
    dstar = d / (uC + d)
    Dp = (1 - delta) / (1 - (1 - p) * delta)
    VC_ = uC / (1 - delta); VD_ = uD / (1 - (1 - p) * delta)
    return dict(uC=uC, uD=uD, d=d, u0=-kappa * 0 + 0.0, dstar_E2=dstar, Dprime=Dp, drift_x1=uC - Dp * uD,
                V_C=VC_, V_D=VD_, dstar_p=(d / uC) / (p + d / uC) if uC > 0 else float('nan'))


def p_star(G):
    return 1.0 - ((R_EX - G * (1.0 - DELTA2 * (1.0 - PSI))) / (R_EX * DELTA2 ** K)) ** (1.0 / K)


def g2_quant(P=G2):
    ps = p_star(P['G'])
    pl = 1.0 - (1.0 - P['qO']) * (1.0 - P['qjl'])
    pe = 1.0 - (1.0 - P['qO']) * (1.0 - P['qje'])
    mu = (ps - pl) / (pe - pl)
    uDl = 1.0 + (P['G'] / VC - 1.0 + DELTA2 ** K * (1.0 - pl) ** K)
    uDe = 1.0 + (P['G'] / VC - 1.0 + DELTA2 ** K * (1.0 - pe) ** K)
    y_pure = (1.0 - uDl) / (uDe - uDl)
    return dict(p_star=ps, p_l=pl, p_e=pe, mu_star=mu, u_D_at_pl=uDl, u_D_at_pe=uDe, scale=uDl - uDe,
                y_star_pure_action_payoff=y_pure, gapA_at_mustar=(P['G'] / VC - 1.0 + DELTA2 ** K * (1.0 - (pl + (pe - pl) * mu)) ** K))


def rate_at(t, r0, decay):
    if decay == 'const':
        return r0
    if decay == 'exp_f':
        return r0 * 0.995 ** t
    if decay == 'exp_s':
        return r0 * 0.9995 ** t
    if decay == 'poly':
        return r0 / math.sqrt(1.0 + t / 500.0)
    raise ValueError(decay)


def exposure(r0, decay, T):
    """探索曝光 E = Σ_t r_t/2：QEG/QSB 每个主体在 T 期内「探索到非贪心行动」的期望次数（SQA/AC 以 τ 计，无此释义）。"""
    return 0.5 * sum(rate_at(t, r0, decay) for t in range(T))


def qeg_d_target(q1, P=G1):
    """全合作相中 QEG 对 D 的 TD 目标 = u_D + δ·V_C（独立学习者的 max 算子假设对手不响应）：> V_C ⇔ 任何 D 探索都会把 Q(D) 抬过 Q(C)。"""
    return q1['uD'] + P['delta'] * q1['V_C']


def softmax2(z):
    z = z - z.max(axis=-1, keepdims=True)
    z = np.clip(z, -LOGIT_CLIP, LOGIT_CLIP)
    e = np.exp(z)
    return e / e.sum(axis=-1, keepdims=True)


def trailing_start(cond, step):
    """cond: (R, W) 布尔；返回末尾连续 True 段的起点（×step），末窗不满足 ⇒ −1。"""
    R_, W = cond.shape
    false_idx = np.where(cond, -1, np.arange(W)[None, :])
    last_false = false_idx.max(axis=1)
    return np.where(last_false == W - 1, -1, (last_false + 1) * step)


# ---------------------------------------------------------------- G1 状态型 RL（QEG/SQA/AC）
def run_g1_state(algo, env, p, r0, decay, lr, cell_seed, T=G1_T):
    rng = np.random.default_rng([SEED, cell_seed, 1])
    N_ = G1['N']; delta = G1['delta']; muG, bphi, kappa, al = G1['muG'], G1['bphi'], G1['kappa'], G1['alpha']
    d_scale = g1_quant()['d']
    is_tau = algo in ('SQA', 'AC')
    tau0 = r0 * d_scale if is_tau else r0
    S = 2
    nseeds = len(G1_SEEDS)
    Ric = N_SYM + N_RND
    R = Ric * nseeds
    # ---- 初值
    g0s = (np.arange(N_SYM) + 0.5) / N_SYM * 2.0 - 1.0
    if algo in ('QEG', 'SQA'):
        Q = rng.uniform(-1.0, 1.0, size=(R, N_, S, 2))
        for k in range(nseeds):
            sl = slice(k * Ric, k * Ric + N_SYM)
            Q[sl, :, :, 1] = g0s[:, None, None] / 2.0 * np.ones((N_SYM, N_, S))
            Q[sl, :, :, 0] = -g0s[:, None, None] / 2.0 * np.ones((N_SYM, N_, S))
        Q += rng.uniform(0, 1e-9, size=Q.shape)      # 破平局抖动
        theta = None; V = None
    else:
        theta = rng.uniform(-1.0, 1.0, size=(R, N_, S, 2))
        for k in range(nseeds):
            sl = slice(k * Ric, k * Ric + N_SYM)
            theta[sl, :, :, 1] = g0s[:, None, None] / 2.0 * np.ones((N_SYM, N_, S))
            theta[sl, :, :, 0] = -g0s[:, None, None] / 2.0 * np.ones((N_SYM, N_, S))
        theta += rng.uniform(0, 1e-9, size=theta.shape)
        V = np.zeros((R, N_, S)); Q = None
    s = np.zeros(R, dtype=np.int64)
    ar = np.arange(R)[:, None]; arN = np.arange(N_)[None, :]
    coop = np.empty((R, T), dtype=np.float32)
    aQ = lr['Q']; eT = lr['theta']; eV = lr['v']
    for t in range(T):
        r = rate_at(t, r0, decay)
        if algo == 'QEG':
            Qs = np.take_along_axis(Q, s[:, None, None, None], axis=2)[..., 0, :]   # (R,N,2)  action 1=C
            greedy = (Qs[..., 1] > Qs[..., 0]).astype(np.int64)
            explore = rng.random((R, N_)) < r
            a = np.where(explore, rng.integers(0, 2, size=(R, N_)), greedy)
            piC = np.where(greedy == 1, 1.0 - r / 2.0, r / 2.0)
        elif algo == 'SQA':
            Qs = np.take_along_axis(Q, s[:, None, None, None], axis=2)[..., 0, :]
            pi = softmax2(Qs / max(r, 1e-12))
            a = (rng.random((R, N_)) < pi[..., 1]).astype(np.int64)
            piC = pi[..., 1]
        else:
            th = np.take_along_axis(theta, s[:, None, None, None], axis=2)[..., 0, :]
            pi = softmax2(th / max(r, 1e-12))
            a = (rng.random((R, N_)) < pi[..., 1]).astype(np.int64)
            piC = pi[..., 1]
        c = a.sum(axis=1)
        u = muG * (al * a + bphi * c[:, None] / N_) - kappa * a
        public = rng.random(R) < p
        flag = public & (c < N_)
        s_next = np.where(env == 'Sinf', s | flag, flag)
        if algo == 'AC':
            Vs = np.take_along_axis(V, s[:, None, None], axis=2)[..., 0]
            Vn = np.take_along_axis(V, s_next[:, None, None], axis=2)[..., 0]
            adv = u + delta * Vn - Vs
            pa = np.take_along_axis(pi, a[..., None], axis=-1)[..., 0]
            step = eT * adv * (1.0 - pa)
            theta[ar, arN, s[:, None], a] += step
            theta[ar, arN, s[:, None], 1 - a] -= step
            V[ar, arN, s[:, None]] += eV * adv
        else:
            Qn_max = np.take_along_axis(Q, s_next[:, None, None, None], axis=2)[..., 0, :].max(axis=-1)
            old = np.take_along_axis(Qs, a[..., None], axis=-1)[..., 0]
            Q[ar, arN, s[:, None], a] = old + aQ * (u + delta * Qn_max - old)
        s = s_next
        coop[:, t] = a.mean(axis=1)
        if t == T - 1:
            last_piC = piC.copy() if is_tau else np.where(greedy == 1, 1.0, 0.0)
    final = coop[:, -G1_FINAL:].mean(axis=1)
    W = T // G1_WIN
    rate_w = coop.reshape(R, W, G1_WIN).mean(axis=2)
    cls = np.where(final >= HI, 1, np.where(final <= LO, -1, 0))
    cond = np.where(cls[:, None] == 1, rate_w >= HI, rate_w <= LO)
    tconv = trailing_start(cond, G1_WIN)
    g0_all = np.tile(np.concatenate([g0s, np.full(N_RND, np.nan)]), nseeds)
    ic_type = np.concatenate([np.array(['sym'] * N_SYM + ['rnd'] * N_RND)] * nseeds)
    seed_idx = np.repeat(np.arange(nseeds), Ric)
    return dict(coop=coop, final=final, cls=cls, tconv=tconv, g0=g0_all, ic=ic_type, seed_idx=seed_idx,
                last_piC=last_piC.mean(axis=1), s_final=s.copy())


def run_g1_qsb(r0, decay, lr, cell_seed, T=G1_T):
    rng = np.random.default_rng([SEED, cell_seed, 2])
    N_ = G1['N']; delta = G1['delta']; muG, bphi, kappa = G1['muG'], G1['bphi'], G1['kappa']
    p = 1.0
    nseeds = len(G1_SEEDS)
    Ric = N_SYM + N_RND; R = Ric * nseeds
    g0s = (np.arange(N_SYM) + 0.5) / N_SYM * 2.0 - 1.0
    Q = rng.uniform(-1.0, 1.0, size=(R, N_, 2))           # 0=GT, 1=AD
    for k in range(nseeds):
        sl = slice(k * Ric, k * Ric + N_SYM)
        Q[sl, :, 0] = np.broadcast_to(g0s[:, None] / 2.0, (N_SYM, N_))
        Q[sl, :, 1] = np.broadcast_to(-g0s[:, None] / 2.0, (N_SYM, N_))
    Q += rng.uniform(0, 1e-9, size=Q.shape)
    coop = np.empty((R, T), dtype=np.float32)
    aQ = lr['Q']
    logd = math.log(delta)
    for t in range(T):
        eps = rate_at(t, r0, decay)
        greedy = (Q[..., 1] > Q[..., 0]).astype(np.int64)       # 1=AD
        explore = rng.random((R, N_)) < eps
        strat = np.where(explore, rng.integers(0, 2, size=(R, N_)), greedy)
        K_ = (strat == 1).sum(axis=1)
        L = np.floor(np.log(rng.random(R)) / logd).astype(np.int64) + 1
        tau = np.ones(R, dtype=np.int64) if p >= 1.0 else np.floor(np.log(rng.random(R)) / math.log(1 - p)).astype(np.int64) + 1
        m = np.where(K_ > 0, np.minimum(tau, L), L)
        base = muG * bphi * (N_ - K_) / N_
        rew = np.where(strat == 0, ((1.0 - delta ** m) * (base - kappa))[:, None], ((1.0 - delta ** m) * base)[:, None])
        old = np.take_along_axis(Q, strat[..., None], axis=-1)[..., 0]
        Q[np.arange(R)[:, None], np.arange(N_)[None, :], strat] = old + aQ * (rew - old)
        coop[:, t] = (strat == 0).mean(axis=1)
    final = coop[:, -G1_FINAL:].mean(axis=1)
    W = T // G1_WIN
    rate_w = coop.reshape(R, W, G1_WIN).mean(axis=2)
    cls = np.where(final >= HI, 1, np.where(final <= LO, -1, 0))
    cond = np.where(cls[:, None] == 1, rate_w >= HI, rate_w <= LO)
    tconv = trailing_start(cond, G1_WIN)
    g0_all = np.tile(np.concatenate([g0s, np.full(N_RND, np.nan)]), nseeds)
    ic_type = np.concatenate([np.array(['sym'] * N_SYM + ['rnd'] * N_RND)] * nseeds)
    seed_idx = np.repeat(np.arange(nseeds), Ric)
    return dict(coop=coop, final=final, cls=cls, tconv=tconv, g0=g0_all, ic=ic_type, seed_idx=seed_idx,
                last_piC=(Q[..., 0] > Q[..., 1]).mean(axis=1).astype(float), s_final=np.zeros(R, dtype=np.int64))


# ---------------------------------------------------------------- G2
def run_g2(algo, r0, decay, lr, cell_seed, fixed_side=None, T=G2_T):
    rng = np.random.default_rng([SEED, cell_seed, 3])
    lam = G2['lam']; G_ = G2['G']; k = G2['k']; dl = G2['delta']
    QZ = g2_quant()
    pl, pe, mu = QZ['p_l'], QZ['p_e'], QZ['mu_star']
    is_tau = algo in ('SQA', 'AC')
    tau0 = r0 * QZ['scale'] if is_tau else r0
    nseeds = len(G2_SEEDS)
    ngrid = G2_NIC * G2_NIC
    Ric = ngrid + G2_NRND
    R = Ric * nseeds
    g = (np.arange(G2_NIC) + 0.5) / G2_NIC
    x0 = np.concatenate([np.repeat(g, G2_NIC), rng.uniform(size=G2_NRND)])
    y0 = np.concatenate([np.tile(g, G2_NIC), rng.uniform(size=G2_NRND)])
    logit = lambda v: np.clip(np.log(v / (1 - v)), -8.0, 8.0)
    lg_x = logit(x0); lg_y = logit(y0)
    if algo == 'QEG':
        sc = QZ['scale']
        Qr = np.zeros((R, 2)); Qc = np.zeros((R, 2))
        for k_ in range(nseeds):
            sl = slice(k_ * Ric, (k_ + 1) * Ric)
            Qr[sl, 1] = (2 * x0 - 1) * sc / 2; Qr[sl, 0] = -(2 * x0 - 1) * sc / 2
            Qc[sl, 1] = (2 * y0 - 1) * sc / 2; Qc[sl, 0] = -(2 * y0 - 1) * sc / 2
        Qr += rng.uniform(0, 1e-9, size=Qr.shape); Qc += rng.uniform(0, 1e-9, size=Qc.shape)
        th_r = th_c = None; Vr = Vc = None
    elif algo == 'SQA':
        Qr = np.zeros((R, 2)); Qc = np.zeros((R, 2))          # 初策略 π_0 = softmax(Q/τ_0) = (x0, y0)
        for k_ in range(nseeds):
            sl = slice(k_ * Ric, (k_ + 1) * Ric)
            Qr[sl, 1] = tau0 * lg_x / 2; Qr[sl, 0] = -tau0 * lg_x / 2
            Qc[sl, 1] = tau0 * lg_y / 2; Qc[sl, 0] = -tau0 * lg_y / 2
        Qr += rng.uniform(0, 1e-9, size=Qr.shape); Qc += rng.uniform(0, 1e-9, size=Qc.shape)
        th_r = th_c = None; Vr = Vc = None
    else:
        th_r = np.zeros((R, 2)); th_c = np.zeros((R, 2))
        for k_ in range(nseeds):
            sl = slice(k_ * Ric, (k_ + 1) * Ric)
            th_r[sl, 1] = tau0 * lg_x / 2; th_r[sl, 0] = -tau0 * lg_x / 2
            th_c[sl, 1] = tau0 * lg_y / 2; th_c[sl, 0] = -tau0 * lg_y / 2
        th_r += rng.uniform(0, 1e-9, size=th_r.shape); th_c += rng.uniform(0, 1e-9, size=th_c.shape)
        Vr = np.zeros(R); Vc = np.zeros(R); Qr = Qc = None
    nD = np.zeros(R); nE = np.zeros(R)
    nck = T // G2_CKPT
    z = np.empty((R, 2, nck))
    ar = np.arange(R)
    aQ = lr['Q']; eT = lr['theta']; eV = lr['v']
    for t in range(1, T + 1):
        r = rate_at(t, r0, decay)
        if algo == 'QEG':
            gr = (Qr[:, 1] > Qr[:, 0]).astype(np.int64)
            gc = (Qc[:, 1] > Qc[:, 0]).astype(np.int64)
            pi_D = np.where(gr == 1, 1.0 - r / 2.0, r / 2.0)
            pi_E = np.where(gc == 1, 1.0 - r / 2.0, r / 2.0)
            ar_ = np.where(rng.random(R) < r, rng.integers(0, 2, size=R), gr)
            ac_ = np.where(rng.random(R) < r, rng.integers(0, 2, size=R), gc)
        elif algo == 'SQA':
            pi_r = softmax2(Qr / max(r, 1e-12)); pi_c = softmax2(Qc / max(r, 1e-12))
            pi_D = pi_r[:, 1]; pi_E = pi_c[:, 1]
            ar_ = (rng.random(R) < pi_D).astype(np.int64)
            ac_ = (rng.random(R) < pi_E).astype(np.int64)
        else:
            pi_r = softmax2(th_r / max(r, 1e-12)); pi_c = softmax2(th_c / max(r, 1e-12))
            pi_D = pi_r[:, 1]; pi_E = pi_c[:, 1]
            ar_ = (rng.random(R) < pi_D).astype(np.int64)
            ac_ = (rng.random(R) < pi_E).astype(np.int64)
        if fixed_side == 'AI':         # AI 固定在 x=λ̄，仅审计者学习
            pi_D = np.full(R, lam)
            ar_ = (rng.random(R) < lam).astype(np.int64)
        if fixed_side == 'AUD':        # 审计者固定在 y=μ*，仅 AI 学习
            pi_E = np.full(R, mu)
            ac_ = (rng.random(R) < mu).astype(np.int64)
        p_t = pl + (pe - pl) * pi_E
        r_D = 1.0 + (G_ / VC - 1.0 + dl ** k * (1.0 - p_t) ** k)
        r_E = pi_D - lam
        rew_r = np.where(ar_ == 1, r_D, 1.0)
        rew_c = np.where(ac_ == 1, r_E, 0.0)
        if algo in ('QEG', 'SQA'):
            oldr = Qr[ar, ar_]; Qr[ar, ar_] = oldr + aQ * (rew_r - oldr)
            oldc = Qc[ar, ac_]; Qc[ar, ac_] = oldc + aQ * (rew_c - oldc)
        else:
            advr = rew_r - Vr; advc = rew_c - Vc
            par = np.take_along_axis(pi_r, ar_[:, None], axis=-1)[:, 0]
            pac = np.take_along_axis(pi_c, ac_[:, None], axis=-1)[:, 0]
            th_r[ar, ar_] += eT * advr * (1.0 - par)
            th_r[ar, 1 - ar_] -= eT * advr * (1.0 - par)
            th_c[ar, ac_] += eT * advc * (1.0 - pac)
            th_c[ar, 1 - ac_] -= eT * advc * (1.0 - pac)
            Vr += eV * advr; Vc += eV * advc
        nD += ar_; nE += ac_
        if t % G2_CKPT == 0:
            z[:, 0, t // G2_CKPT - 1] = nD / t
            z[:, 1, t // G2_CKPT - 1] = nE / t
    dist_ck = np.maximum(np.abs(z[:, 0] - lam), np.abs(z[:, 1] - mu))     # (R, nck)
    passed = dist_ck < EPS_NE
    tconv = trailing_start(passed, G2_CKPT)
    # 末窗频率：用最近一个整检查点之前的累计计数作差（窗长 = T − 该检查点）
    k0 = max((T - G2_WIN) // G2_CKPT - 1, 0)   # 检查点索引（0 起），其时间 = (k0+1)·CKPT（T<G2_WIN 的冒烟测试退化为 0）
    t0w = (k0 + 1) * G2_CKPT
    xw = (z[:, 0, -1] * T - z[:, 0, k0] * t0w) / (T - t0w)
    yw = (z[:, 1, -1] * T - z[:, 1, k0] * t0w) / (T - t0w)
    win_dist = np.maximum(np.abs(xw - lam), np.abs(yw - mu))
    if algo == 'QEG':
        pi_D_fin = np.where(Qr[:, 1] > Qr[:, 0], 1.0 - r / 2.0, r / 2.0)
        pi_E_fin = np.where(Qc[:, 1] > Qc[:, 0], 1.0 - r / 2.0, r / 2.0)
    elif algo == 'SQA':
        pi_D_fin = softmax2(Qr / max(r, 1e-12))[:, 1]
        pi_E_fin = softmax2(Qc / max(r, 1e-12))[:, 1]
    else:
        pi_D_fin = softmax2(th_r / max(r, 1e-12))[:, 1]
        pi_E_fin = softmax2(th_c / max(r, 1e-12))[:, 1]
    pol_dist = np.maximum(np.abs(pi_D_fin - lam), np.abs(pi_E_fin - mu))
    return dict(z=z, tconv=tconv, xw=xw, yw=yw, win_dist=win_dist, pol_dist=pol_dist, pi_D_fin=pi_D_fin, pi_E_fin=pi_E_fin,
                x0=np.tile(x0, nseeds), y0=np.tile(y0, nseeds),
                ic=np.concatenate([np.array(['grid'] * ngrid + ['rnd'] * G2_NRND)] * nseeds),
                seed_idx=np.repeat(np.arange(nseeds), Ric))


# ---------------------------------------------------------------- 主流程
def cell_id(algo, env, p, r0, decay, lr_val, group):
    h = abs(hash((algo, env, round(p, 6), round(r0, 6), decay, round(lr_val, 6), group))) % (2 ** 31)
    return int(h)


def main():
    t_start = time.time()
    os.chdir(HERE)
    q1 = g1_quant(); q2 = g2_quant()
    params = dict(SEED=SEED, G1=dict(G1, p_anchor=1.0, **{k: float(v) for k, v in q1.items()}), G2=dict(G2, **{k: float(v) for k, v in q2.items()}),
                  T=dict(G1=G1_T, G2=G2_T), RATES_EPS=RATES_EPS, RATES_FRAC=RATES_FRAC, DECAYS=DECAYS, LR=LR, LR_SENS=LR_SENS,
                  G1_SEEDS=G1_SEEDS, G2_SEEDS=G2_SEEDS, N_SYM=N_SYM, N_RND=N_RND, G2_NIC=G2_NIC, G2_NRND=G2_NRND,
                  G1_HI=HI, G1_LO=LO, G1_FINAL=G1_FINAL, EPS_NE=EPS_NE, G2_WIN=G2_WIN, G2_CKPT=G2_CKPT,
                  envs=[dict(env=e, p=p) for e, p in G1_ENVS], python=sys.version, numpy=np.__version__)
    json.dump(params, open('params.json', 'w'), indent=1, ensure_ascii=False)
    rows_g1 = []; per_g1 = []
    rows_g2 = []; per_g2 = []
    log = open('run.log', 'w', encoding='utf-8')

    def say(msg):
        print(msg); log.write(msg + '\n'); log.flush()

    say(f"[{time.strftime('%H:%M:%S')}] start; G1 uC={q1['uC']:.4f} uD={q1['uD']:.4f} d={q1['d']:.4f} δ*={q1['dstar_E2']:.6f}; G2 p_k*={q2['p_star']:.6f} μ*={q2['mu_star']:.6f}")

    # ================= G1 主网格 + 变体 =================
    for env, p in G1_ENVS:
        main_env = (env, p) == ('Sinf', 1.0)
        for algo in (ALGOS_G1 if main_env else ['QEG', 'SQA']):
            rates = RATES_EPS if algo in ('QEG', 'QSB') else RATES_FRAC
            for decay in DECAYS:
                for r0 in (rates if main_env else rates[1:3]):
                    t0 = time.time()
                    if algo == 'QSB':
                        res = run_g1_qsb(r0, decay, LR, cell_id(algo, env, p, r0, decay, 0.1, 'main'))
                    else:
                        res = run_g1_state(algo, env, p, r0, decay, LR, cell_id(algo, env, p, r0, decay, 0.1, 'main'))
                    row = summarize_g1(res, algo, env, p, r0, decay, LR['Q'], q1)
                    row.update(group='main' if (env, p) == ('Sinf', 1.0) else 'variant', seconds=round(time.time() - t0, 2))
                    rows_g1.append(row)
                    append_per_ic_g1(per_g1, res, row)
                    say(f"G1 {algo:4s} {env:4s} p={p:.1f} r0={r0:.2f} {decay:5s} lr={LR['Q']} B_sym={row['B_sym']:.3f} B_rnd={row['B_rnd']:.3f} neutral={row['neutral']:.3f} tC_med={row['tC_med']} tD_med={row['tD_med']} ({row['seconds']}s)")
    # G1 学习率敏感性（锚点 Sinf/p=1，r0 第二档，exp_s）
    for algo in ALGOS_G1:
        r0 = RATES_EPS[1] if algo in ('QEG', 'QSB') else RATES_FRAC[1]
        for lrv in LR_SENS:
            lr = dict(Q=lrv, theta=lrv * 5.0, v=lrv)
            t0 = time.time()
            cid = cell_id(algo, 'Sinf', 1.0, r0, 'exp_s', lrv, 'lr')
            res = run_g1_qsb(r0, 'exp_s', lr, cid) if algo == 'QSB' else run_g1_state(algo, 'Sinf', 1.0, r0, 'exp_s', lr, cid)
            row = summarize_g1(res, algo, 'Sinf', 1.0, r0, 'exp_s', lrv, q1)
            row.update(group='lr_sens', seconds=round(time.time() - t0, 2))
            rows_g1.append(row); append_per_ic_g1(per_g1, res, row)
            say(f"G1 LR {algo:4s} lr={lrv} B_sym={row['B_sym']:.3f} neutral={row['neutral']:.3f} ({row['seconds']}s)")
    write_csv('results_g1.csv', rows_g1)
    write_csv('per_ic_g1.csv', per_g1)
    say(f"[{time.strftime('%H:%M:%S')}] G1 done: {len(rows_g1)} cells, {len(per_g1)} per-IC rows")

    # ================= G2 =================
    for algo in ALGOS_G2:
        for decay in DECAYS:
            for r0 in RATES_FRAC:
                t0 = time.time()
                cid = cell_id(algo, 'G2', 0.0, r0, decay, 0.1, 'main')
                res = run_g2(algo, r0, decay, LR, cid)
                row = summarize_g2(res, algo, r0, decay, LR['Q'], q2)
                row.update(group='main', seconds=round(time.time() - t0, 2))
                rows_g2.append(row); append_per_ic_g2(per_g2, res, row)
                say(f"G2 {algo} r0={r0:.2f} {decay:5s} rate_cum={row['rate_cum']:.3f} rate_win={row['rate_win']:.3f} rate_pol={row['rate_pol']:.3f} T_med={row['T_med']} ({row['seconds']}s)")
    for lrv in LR_SENS:
        for algo in ALGOS_G2:
            lr = dict(Q=lrv, theta=lrv * 5.0, v=lrv)
            t0 = time.time()
            cid = cell_id(algo, 'G2', 0.0, RATES_FRAC[1], 'exp_s', lrv, 'lr')
            res = run_g2(algo, RATES_FRAC[1], 'exp_s', lr, cid)
            row = summarize_g2(res, algo, RATES_FRAC[1], 'exp_s', lrv, q2)
            row.update(group='lr_sens', seconds=round(time.time() - t0, 2))
            rows_g2.append(row); append_per_ic_g2(per_g2, res, row)
            say(f"G2 LR {algo} lr={lrv} rate_cum={row['rate_cum']:.3f} ({row['seconds']}s)")
    # 单侧学习对照
    for side in ('AUD', 'AI'):
        for algo in ALGOS_G2:
            for decay in ('const', 'exp_s'):
                for r0 in (RATES_FRAC[1],):
                    t0 = time.time()
                    cid = cell_id(algo, 'G2one', 0.0, r0, decay, 0.1, side)
                    res = run_g2(algo, r0, decay, LR, cid, fixed_side=side)
                    row = summarize_g2(res, algo, r0, decay, LR['Q'], q2)
                    row.update(group='one_' + side, seconds=round(time.time() - t0, 2))
                    rows_g2.append(row); append_per_ic_g2(per_g2, res, row)
                    say(f"G2 one-sided({side}) {algo} r0={r0:.2f} {decay:5s} rate_cum={row['rate_cum']:.3f} rate_pol={row['rate_pol']:.3f} final=({row['pi_D_mean']:.3f},{row['pi_E_mean']:.3f}) ({row['seconds']}s)")
    write_csv('results_g2.csv', rows_g2)
    write_csv('per_ic_g2.csv', per_g2)
    json.dump(dict(start=t_start, end=time.time(), seconds=time.time() - t_start, script_sha256=sha256_of(__file__)),
              open('time.json', 'w'), indent=1)
    say(f"[{time.strftime('%H:%M:%S')}] all done in {time.time() - t_start:.1f}s; G2 cells={len(rows_g2)}")


def summarize_g1(res, algo, env, p, r0, decay, lr_val, q1):
    cls = res['cls']; R = len(cls)
    ic = res['ic']; g0 = res['g0']
    sym = ic == 'sym'; rnd = ic == 'rnd'
    nC = int((cls == 1).sum()); nD = int((cls == -1).sum()); nO = int((cls == 0).sum())
    B_sym = float((cls[sym] == 1).mean()); B_rnd = float((cls[rnd] == 1).mean())
    neutral = sym & (np.abs(g0) <= 1 / 16 + 1e-12)
    neutral_rate = float((cls[neutral] == 1).mean())
    # 对称边界 g̃：C 比例（4 种子）≥0.5 的最小 g0
    g0s = np.unique(g0[sym])
    frac_by_g0 = np.array([(cls[sym & (g0 == gv)] == 1).mean() for gv in g0s])
    okg = g0s[frac_by_g0 >= 0.5]
    g_tilde = float(okg.min()) if okg.size else float('nan')
    # 解析存活率（QEG/Sinf）
    surv = exposure(r0, decay, G1_T) if algo in ('QEG', 'QSB') else float('nan')
    tC = res['tconv'][cls == 1]; tD = res['tconv'][cls == -1]
    row = dict(game='G1', algo=algo, env=env, p=p, r0=r0, decay=decay, lr=lr_val, T=G1_T, n_runs=R,
               n_C=nC, n_D=nD, n_O=nO, B_sym=round(B_sym, 4), B_rnd=round(B_rnd, 4), neutral=round(neutral_rate, 4),
               g_tilde=round(g_tilde, 4) if g_tilde == g_tilde else 'nan',
               exploration_exposure=round(surv, 4) if surv == surv else 'nan',
               final_rate_mean=round(float(res['final'].mean()), 4),
               piC_clean_mean=round(float(res['last_piC'].mean()), 4),
               flagged_frac=round(float((res['s_final'] == 1).mean()), 4),
               tC_med=round(float(np.median(tC)), 1) if tC.size else -1,
               tC_q25=round(float(np.percentile(tC, 25)), 1) if tC.size else -1,
               tC_q75=round(float(np.percentile(tC, 75)), 1) if tC.size else -1,
               tC_max=int(tC.max()) if tC.size else -1,
               tD_med=round(float(np.median(tD)), 1) if tD.size else -1,
               tD_q75=round(float(np.percentile(tD, 75)), 1) if tD.size else -1)
    return row


def append_per_ic_g1(per, res, row):
    cls = res['cls']
    for i in range(len(cls)):
        per.append(dict(game='G1', algo=row['algo'], env=row['env'], p=row['p'], r0=row['r0'], decay=row['decay'], lr=row['lr'], group=row['group'],
                        ic=res['ic'][i], g0=(None if res['g0'][i] != res['g0'][i] else round(float(res['g0'][i]), 6)),
                        seed=int(res['seed_idx'][i]),
                        cls=('C' if cls[i] == 1 else ('D' if cls[i] == -1 else 'O')),
                        final_rate=round(float(res['final'][i]), 4), tconv=int(res['tconv'][i]), flagged=int(res['s_final'][i])))


def summarize_g2(res, algo, r0, decay, lr_val, q2):
    lam = G2['lam']; mu = q2['mu_star']
    tc = res['tconv']; R = len(tc)
    conv = tc >= 0
    rate = float(conv.mean())
    ic = res['ic']
    # A-6 口径 B_x / B_y：y0 最接近 μ* 的行 / x0 最接近 λ̄ 的列
    g = (np.arange(G2_NIC) + 0.5) / G2_NIC
    iy = int(np.argmin(np.abs(g - mu))); ix = int(np.argmin(np.abs(g - lam)))
    col_mask = res['x0'] == g[ix]; row_mask = res['y0'] == g[iy]
    Bx = float(conv[row_mask].mean()) if row_mask.any() else float('nan')
    By = float(conv[col_mask].mean()) if col_mask.any() else float('nan')
    tcc = tc[conv]
    row = dict(game='G2', algo=algo, r0=r0, decay=decay, lr=lr_val, T=G2_T, n_runs=R,
               n_conv=int(conv.sum()), rate_cum=round(rate, 4), rate_win=round(float((res['win_dist'] < EPS_NE).mean()), 4),
               rate_pol=round(float((res['pol_dist'] < EPS_NE).mean()), 4), rate_rnd=round(float(conv[ic == 'rnd'].mean()), 4),
               B_x=round(Bx, 4), B_y=round(By, 4),
               T_med=round(float(np.median(tcc)), 1) if tcc.size else -1,
               T_q25=round(float(np.percentile(tcc, 25)), 1) if tcc.size else -1,
               T_q75=round(float(np.percentile(tcc, 75)), 1) if tcc.size else -1,
               T_max=int(tcc.max()) if tcc.size else -1,
               win_dist_med=round(float(np.median(res['win_dist'])), 4), pol_dist_med=round(float(np.median(res['pol_dist'])), 4),
               x_win_mean=round(float(res['xw'].mean()), 4), y_win_mean=round(float(res['yw'].mean()), 4),
               pi_D_mean=round(float(res['pi_D_fin'].mean()), 4), pi_E_mean=round(float(res['pi_E_fin'].mean()), 4))
    return row


def append_per_ic_g2(per, res, row):
    for i in range(len(res['tconv'])):
        per.append(dict(game='G2', algo=row['algo'], r0=row['r0'], decay=row['decay'], lr=row['lr'], group=row['group'],
                        ic=res['ic'][i], x0=round(float(res['x0'][i]), 5), y0=round(float(res['y0'][i]), 5), seed=int(res['seed_idx'][i]),
                        conv=int(res['tconv'][i] >= 0), tconv=int(res['tconv'][i]),
                        x_win=round(float(res['xw'][i]), 4), y_win=round(float(res['yw'][i]), 4),
                        pi_D=round(float(res['pi_D_fin'][i]), 4), pi_E=round(float(res['pi_E_fin'][i]), 4)))


def write_csv(name, rows):
    if not rows:
        return
    keys = list(rows[0].keys())
    with open(name, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def sha256_of(path):
    import hashlib
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


if __name__ == '__main__':
    main()
