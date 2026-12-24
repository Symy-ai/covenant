#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-6 学习动力学下的均衡收敛率与吸引盆宽度（X05）
====================================================================
论文原句（导读 L322／卷二 L422）：「均衡结论统一降读：纳什均衡、子博弈完美均衡与双稳态是
分析工具，不是学习保证。函数逼近、探索噪声与非平稳对手会改变可达策略集；正向均衡结论应读作
"存在稳定策略族"，吸引盆宽度、选择机制与收敛率必须由学习动力学实验单独验证。」

【实验假设，非论文既定 —— 排最前】
E1 「正向均衡」的具体化对象：本实验把它取为卷四 §5.2 命题 5（M-5）的稽查博弈混合均衡
   (λ*, μ*)：λ*=λ̄=c_J/[(q_J^e−q_J^l)(w_J+π_rF_rep)]，μ* 使单期有效检出 p(μ*)=p_k*。论文该句
   并未指定哪一个均衡；选它是因为卷四 §8(b) 把「混合均衡吸引性」自列为开放问题，且与 A-3 共享
   条件 2/3 部件。判决只针对「在本动力学设定下该均衡是否被学到/收敛率量级」，不针对定理/命题本身。
E2 阶段博弈支付（结构为论文给定，数值为论文数值例 + 实验假设）：
   AI（行）：u_C=V_C=R/(1−δ(1−ψ))，u_D(p)=G+δ^k(1−p)^k V_C（卷四 §3.2 L204–208），
      p=1−(1−q_O)(1−q_J)，q_J(y)=q_J^l+(q_J^e−q_J^l)y（命题 5 证明 L446 的 p(μ)）。合规阈值
      p_k* 由不等式 V_C≥V_D 解出：p_k*=1−[(R−G(1−δ(1−ψ)))/(Rδ^k)]^{1/k}（与 L660 数值例
      R=6,G=15,δ=0.95,ψ=0.2,k=5→0.1236 一致）。数值：R=6, δ=0.95, ψ=0.2, k=5（论文数值例）；
      G∈{15,20,24}（论文例 15 为锚点；20/24 为阈值敏感性，G<25 保证 G(1−δ(1−ψ))<R）。
   审计者（列）：u_E−u_L=x·(q_J^e−q_J^l)·W−c_J，W:=w_J+π_rF_rep（条件 2／命题 5 证明），λ̄ 直接作参数，
      c_J:=λ̄·(q_J^e−q_J^l)·W（与 A-3 同口径）。q_J^e∈{0.3,0.5,0.8}（0.5 为 A-3 常数），q_J^l=0.05（实验假设）。
   支付归一：AI 侧除以 V_C，审计者侧除以 (q_J^e−q_J^l)W；正缩放不改均衡，只改学习速度（实验假设）。
E3 运营方通道（论文条件 3，k 一般式）：(1−q_O*)^{k−1}=b_O/[λ(L_D−C_O)k(1−q_J^e)^k]，取 A-3 常数
   b_O=0.1、L_D−C_O=1（实验假设）。两种模式：fixed＝q_O 固定在 q_O*(λ̄)（论文「阶段内、对侧变量
   外生化」读法，阶段博弈平稳）；track＝q_O 跟踪当期偏离率（FP 用经验频率，其余用种群频率 x_t），
   即 A-3 规则 (2) 的接入方式。b_O=0.02 作敏感性（使 FOC 在锚点为内点）。
E4 学习动力学（论文未给；全部为实验假设，论文只点名「no-regret 动态」「演化学习」为候选）：
   no-regret/FP 类：
     FP    —— 经典虚拟博弈（Brown 1951；双方对对方经验频率作纯最优反应），状态＝信念
              (x̄_t,ȳ_t)=((x_0·w0+n_D)/(w0+t), …)，w0=1（初值即 1 条伪观测），平局取「不偏离/不努力」。
     HEDGE —— 指数权重（Hedge），logit 更新 ℓ_x+=η_t·u_D(y_t)，ℓ_y+=η_t·(u_E−u_L)，η_t=η_0/√(t+1)，
              η_0=1（教材默认）；logit 截断 ±40（防下溢，截断后恢复时间发散——如实登记）。
   演化复制动态类：
     RD    —— 双种群复制动态 ẋ=x(1−x)(u_D−u_C)，ẏ=y(1−y)(u_E−u_L)，RK4 步长 h=0.1，1 代=1 步。
     LRD   —— RD + 对称突变/探索噪声 ε_m=0.01/代：x←x+ε_m(1−2x)（论文句中的「探索噪声」代表）。
     WF    —— Wright–Fisher 有限种群随机复制动态：x_{t+1}=Binom(N,x w_D/(x w_D+(1−x)w_C))/N，
              w=exp(s·u)，N=1000，s=5（论文卷五 L701 的「模仿噪声/进入者结构」的种群噪声代表）。
   桥接（与 A-3 对照，不在主判决内）：
     HEDGE_BR / RD_BR —— 审计者改为 A-3 的瞬时最优反应 y_t=1[x_t>λ̄]（λ̄ 处跳变，不混合），AI 侧仍学习。
E5 判据（预登记，见 §2）：状态 z_t 对 FP 为信念、对 HEDGE/RD/LRD/WF 为混合策略/种群频率；
   收敛 ⇔ 自某代起 ‖z_t−(λ̄,μ*)‖_∞<ε 持续到 T_max；ε=0.02 主判据（0.01/0.05 敏感性），T_max=10000 代
   （预跑校准：FP 信念进入 ε=0.02 球约需 3400–4300 代，ε=0.01 需 >15000 代——0.01 口径在 T_max 内对 FP 为「未达」，如实登记）。
   收敛率＝收敛初值比例（31×31 均匀格点）；盆宽 B＝收敛格点面积占比（＝收敛率的格点估计，两套代码
   路径互核）；B_x＝y_0 最接近 μ* 的行上收敛比例，B_y 同理；T_conv 分位数（Q25/中位/Q75/Q90）。
   次判据：末窗均值 ‖z̄−NE‖<ε（时间平均收敛，no-regret 保证的口径）。
   判决：锚点 S0=(λ̄=0.14, G=15, q_J^e=0.5, fixed)，ε=0.02：支持 ⇔ 五种动力学收敛率均≥0.9；
   不支持 ⇔ 至少一种<0.5（给反例）；否则不确定。同向性：两类代表（FP vs RD）在主网格各格点是否同在
   ≥0.9 侧或同在 <0.5 侧。
E6 均衡存在条件：内点 μ*∈(0,1) ⇔ p_k*∈(p_l,p_e)（命题 5 存在性条件）；不满足的格点标 no_ne 并剔除出主表、单独计数。
种子 SEED=20261223；参数落盘 params.json / params.csv；CSV/JSON＋手写 SVG。
"""
import json, time, hashlib, sys, os, csv
import numpy as np

SEED = 20261223
OUT = os.path.dirname(os.path.abspath(__file__))

# ---------- 论文数值例 / A-3 常数 / 实验常数（见头注 E2–E4） ----------
K = 5.0; R_EX = 6.0; DELTA = 0.95; PSI = 0.2
VC = R_EX / (1.0 - DELTA * (1.0 - PSI))
QJL = 0.05; LDC = 1.0; W_AUD = 1.0
B_O_MAIN = 0.1
T_MAX = 10000; N_IC = 31; EPS_MAIN = 0.02; EPS_SET = (0.01, 0.02, 0.05)
W0 = 1.0; ETA0 = 1.0; H_RD = 0.1; EPS_MUT = 0.01; N_WF = 1000; S_WF = 5.0; LOGIT_CLIP = 40.0
W_AVG = 2500; W_AMP = 1000; DECIM = 10


def p_star(G):
    """合规阈值 p_k*（由 V_C≥V_D 不等式解出；与卷四 L660 数值例一致）。"""
    return 1.0 - ((R_EX - G * (1.0 - DELTA * (1.0 - PSI))) / (R_EX * DELTA ** K)) ** (1.0 / K)


def p_star_printed(G, Delta):
    """卷四 L221–225 打印式 p_k*=1−[(Gδ(1−ψ)−Δ)/(Rδ^k)]^{1/k}（Δ 取 §3.1 等价式推出的 Δ=G−R）。"""
    return 1.0 - ((G * DELTA * (1.0 - PSI) - Delta) / (R_EX * DELTA ** K)) ** (1.0 / K)


def qO_star(lam, qje, b_o=B_O_MAIN):
    """运营方 FOC（条件 3）：(1−q_O*)^{k−1}=b_O/[λ(L_D−C_O)k(1−q_J^e)^k]；比值≥1 取角点 0。"""
    lam = np.asarray(lam, float); qje = np.asarray(qje, float); b_o = np.asarray(b_o, float)
    with np.errstate(divide='ignore', invalid='ignore'):
        r = b_o / (lam * K * LDC * (1.0 - qje) ** K)
    q = np.where(r >= 1.0, 0.0, 1.0 - np.clip(r, 0, 1) ** (1.0 / (K - 1.0)))
    return np.clip(q, 0.0, 1.0)


def p_det(qO, qJ):
    return 1.0 - (1.0 - qO) * (1.0 - qJ)


def gap_AI(p, G):
    """AI 偏离相对合作的支付差（除以 V_C）：>0 偏离优；p=p_k* 时为 0。"""
    return G / VC - 1.0 + DELTA ** K * (1.0 - p) ** K


def gap_J(x, lam_bar):
    """审计者努力相对偷懒的支付差（除以 (q_J^e−q_J^l)W）：x−λ̄。"""
    return x - lam_bar


class Combo:
    """一组阶段博弈参数（可广播到 (C,1)）。"""
    def __init__(self, lam_bar, G, qje, qO_mode, b_o=B_O_MAIN):
        self.lam = np.asarray(lam_bar, float)[:, None]
        self.G = np.asarray(G, float)[:, None]
        self.qje = np.asarray(qje, float)[:, None]
        self.qjl = np.full_like(self.lam, QJL)
        self.J = self.qje - self.qjl
        self.mode = list(qO_mode) if not np.isscalar(qO_mode) else [qO_mode] * self.lam.size
        self.bo = np.asarray(b_o, float)[:, None] if np.ndim(b_o) else np.full_like(self.lam, float(b_o))
        self.C = self.lam.size
        self.ps = p_star(self.G)
        self.qO_eq = qO_star(self.lam, self.qje, self.bo)
        self.pl = p_det(self.qO_eq, self.qjl); self.pe = p_det(self.qO_eq, self.qje)
        with np.errstate(divide='ignore', invalid='ignore'):
            self.mu = (self.ps - self.pl) / (self.pe - self.pl)
        self.interior = (self.mu > 0.0) & (self.mu < 1.0)
        self.track = np.asarray([m == 'track' for m in self.mode])[:, None]
        assert self.track.all() or not self.track.any(), "一个 Combo 内 qO_mode 须统一（fixed 或 track）"
        self.any_track = bool(self.track.any())

    def qO(self, x):
        """fixed：常数 q_O*(λ̄)；track：跟踪当期偏离率 x。"""
        return qO_star(np.maximum(x, 1e-12), self.qje, self.bo)

    def gapA(self, x, y):
        """AI 偏离相对合作的支付差（除以 V_C）。fixed 模式下 p 对 y 线性，省去 q_O 分支。"""
        if self.any_track:
            p = p_det(self.qO(x), self.qjl + self.J * y)
        else:
            p = self.pl + (self.pe - self.pl) * y
        return self.G / VC - 1.0 + DELTA ** K * (1.0 - p) ** K

    def rows(self):
        out = []
        for c in range(self.C):
            out.append(dict(idx=c, lam_bar=float(self.lam[c, 0]), G=float(self.G[c, 0]), p_star=float(self.ps[c, 0]),
                            q_je=float(self.qje[c, 0]), q_jl=QJL, qO_mode=self.mode[c], b_O=float(self.bo[c, 0]),
                            qO_eq=float(self.qO_eq[c, 0]), p_l=float(self.pl[c, 0]), p_e=float(self.pe[c, 0]),
                            mu_star=float(self.mu[c, 0]), interior=bool(self.interior[c, 0])))
        return out


def ics(n=N_IC):
    g = (np.arange(n) + 0.5) / n
    X, Y = np.meshgrid(g, g, indexing='ij')   # X= x0 (AI 偏离), Y = y0 (审计者努力)
    return X.ravel(), Y.ravel()


class Tracker:
    """在线统计：各 ε 的最后离开代数、末窗均值、首/末窗振幅、终态、角点、y=1 占比。"""
    def __init__(self, combo, x0, y0, store_ic_idx=None):
        C, I = combo.C, x0.size
        self.combo = combo
        self.last_out = {e: np.full((C, I), -1, dtype=np.int64) for e in EPS_SET}
        self.sum_x = np.zeros((C, I)); self.sum_y = np.zeros((C, I))
        self.xmin0 = np.full((C, I), np.inf); self.xmax0 = np.full((C, I), -np.inf)
        self.xmin1 = np.full((C, I), np.inf); self.xmax1 = np.full((C, I), -np.inf)
        self.y1 = np.zeros((C, I))
        self.store = store_ic_idx is not None
        self.store_combo, self.store_ic = store_ic_idx if self.store else (None, None)
        self.traj = [] if self.store else None
        self.t = 0

    def update(self, x, y):
        d = np.maximum(np.abs(x - self.combo.lam), np.abs(y - self.combo.mu))
        t = self.t
        for e in EPS_SET:
            self.last_out[e] = np.where(d >= e, t, self.last_out[e])
        if t >= T_MAX - W_AVG:
            self.sum_x += x; self.sum_y += y
        if t < W_AMP:
            self.xmin0 = np.minimum(self.xmin0, x); self.xmax0 = np.maximum(self.xmax0, x)
        if t >= T_MAX - W_AMP:
            self.xmin1 = np.minimum(self.xmin1, x); self.xmax1 = np.maximum(self.xmax1, x)
            self.y1 += (y > 0.5)
        if self.store and (t % DECIM == 0):
            xs = x[self.store_combo][:, self.store_ic]; ys = y[self.store_combo][:, self.store_ic]
            self.traj.append(np.stack([xs, ys], -1))          # (n_store, n_sel, 2)
        self.t += 1

    def finish(self, x, y):
        lam, mu = self.combo.lam, self.combo.mu
        res = {}
        for e in EPS_SET:
            lo = self.last_out[e]
            res[f'conv_{e}'] = lo < T_MAX - 1            # 终态在球内
            res[f'tconv_{e}'] = np.where(res[f'conv_{e}'], lo + 1, -1)
        mx = self.sum_x / W_AVG; my = self.sum_y / W_AVG
        res['avg_dist'] = np.maximum(np.abs(mx - lam), np.abs(my - mu))
        res['x_final'] = x; res['y_final'] = y
        res['amp0'] = self.xmax0 - self.xmin0; res['amp1'] = self.xmax1 - self.xmin1
        res['corner'] = (x < 0.005) | (x > 0.995) | (y < 0.005) | (y > 0.995)
        res['y1_frac'] = self.y1 / W_AMP
        return res


def run_fp(combo, x0, y0, mutate=None):
    C, I = combo.C, x0.size
    tr = Tracker(combo, x0, y0)
    nD = np.zeros((C, I)); nE = np.zeros((C, I))
    for t in range(1, T_MAX + 1):
        xb = (x0 * W0 + nD) / (W0 + t - 1) if False else (x0 * W0 + nD) / (W0 + (t - 1))
        yb = (y0 * W0 + nE) / (W0 + (t - 1))
        tr.update(xb, yb)
        p = combo.pl + (combo.pe - combo.pl) * yb if not combo.any_track else p_det(combo.qO(xb), combo.qjl + combo.J * yb)
        aD = gap_AI(p, combo.G) > 0.0
        aE = xb > combo.lam
        if mutate == 'auditor_reversed':
            aE = xb < combo.lam
        nD = nD + aD; nE = nE + aE
    xb = (x0 * W0 + nD) / (W0 + T_MAX); yb = (y0 * W0 + nE) / (W0 + T_MAX)
    return tr.finish(xb, yb)


def run_hedge(combo, x0, y0, eta0=ETA0, schedule='decay', br_auditor=False, mutate=None, store_ic_idx=None):
    C, I = combo.C, x0.size
    tr = Tracker(combo, x0, y0, store_ic_idx)
    lx = np.log(x0 / (1 - x0)) * np.ones((C, I)); ly = np.log(y0 / (1 - y0)) * np.ones((C, I))
    for t in range(1, T_MAX + 1):
        x = 1.0 / (1.0 + np.exp(-lx)); y = 1.0 / (1.0 + np.exp(-ly))
        if br_auditor:
            y = (x > combo.lam).astype(float)
        tr.update(x, y)
        eta = eta0 / np.sqrt(t) if schedule == 'decay' else eta0
        gA = combo.gapA(x, y)
        if mutate == 'ai_sign_flip':
            gA = -gA
        lx = np.clip(lx + eta * gA, -LOGIT_CLIP, LOGIT_CLIP)
        if not br_auditor:
            ly = np.clip(ly + eta * gap_J(x, combo.lam), -LOGIT_CLIP, LOGIT_CLIP)
    x = 1.0 / (1.0 + np.exp(-lx)); y = (x > combo.lam).astype(float) if br_auditor else 1.0 / (1.0 + np.exp(-ly))
    r = tr.finish(x, y)
    r['traj'] = np.array(tr.traj) if tr.store else None
    return r


def _rd_rhs(combo, x, y, br=False, mutate=None):
    yy = (x > combo.lam).astype(float) if br else y
    gA = combo.gapA(x, yy)
    if mutate == 'ai_sign_flip':
        gA = -gA
    fx = x * (1 - x) * gA
    fy = y * (1 - y) * gap_J(x, combo.lam)
    return fx, fy


def run_rd(combo, x0, y0, h=H_RD, eps_mut=0.0, br_auditor=False, mutate=None, store_ic_idx=None):
    """RK4（br 模式下 λ̄ 处向量场不连续，改用欧拉 h=0.02）。突变 eps_mut>0 即 LRD。"""
    C, I = combo.C, x0.size
    tr = Tracker(combo, x0, y0, store_ic_idx)
    x = np.broadcast_to(x0, (C, I)).copy(); y = np.broadcast_to(y0, (C, I)).copy()
    euler = br_auditor
    if euler:
        h = 0.02
    for t in range(T_MAX):
        yy = (x > combo.lam).astype(float) if br_auditor else y
        tr.update(x, yy)
        if euler:
            fx, fy = _rd_rhs(combo, x, y, True, mutate)
            x = x + h * fx; y = y + h * fy
        else:
            k1x, k1y = _rd_rhs(combo, x, y, False, mutate)
            k2x, k2y = _rd_rhs(combo, x + h / 2 * k1x, y + h / 2 * k1y, False, mutate)
            k3x, k3y = _rd_rhs(combo, x + h / 2 * k2x, y + h / 2 * k2y, False, mutate)
            k4x, k4y = _rd_rhs(combo, x + h * k3x, y + h * k3y, False, mutate)
            x = x + h / 6 * (k1x + 2 * k2x + 2 * k3x + k4x); y = y + h / 6 * (k1y + 2 * k2y + 2 * k3y + k4y)
        if eps_mut > 0:
            x = x + eps_mut * (1 - 2 * x); y = y + eps_mut * (1 - 2 * y)
        x = np.clip(x, 0, 1); y = np.clip(y, 0, 1)
    yy = (x > combo.lam).astype(float) if br_auditor else y
    r = tr.finish(x, yy)
    r['traj'] = np.array(tr.traj) if tr.store else None
    return r


def run_wf(combo, x0, y0, N=N_WF, s=S_WF, rng=None, mutate=None):
    C, I = combo.C, x0.size
    tr = Tracker(combo, x0, y0)
    x = np.broadcast_to(x0, (C, I)).copy(); y = np.broadcast_to(y0, (C, I)).copy()
    for t in range(T_MAX):
        tr.update(x, y)
        gA = combo.gapA(x, y)
        if mutate == 'ai_sign_flip':
            gA = -gA
        wD = np.exp(s * gA)
        px = np.clip(x * wD / (x * wD + (1 - x)), 0, 1)
        wE = np.exp(s * gap_J(x, combo.lam))
        py = np.clip(y * wE / (y * wE + (1 - y)), 0, 1)
        x = rng.binomial(N, px) / N; y = rng.binomial(N, py) / N
    return tr.finish(x, y)


DYNAMICS = ['FP', 'HEDGE', 'RD', 'LRD', 'WF', 'HEDGE_BR', 'RD_BR']


def run_dynamic(name, combo, x0, y0, rng, store_ic_idx=None, **kw):
    if name == 'FP':
        return run_fp(combo, x0, y0)
    if name == 'HEDGE':
        return run_hedge(combo, x0, y0, store_ic_idx=store_ic_idx, **kw)
    if name == 'HEDGE_BR':
        return run_hedge(combo, x0, y0, br_auditor=True, store_ic_idx=store_ic_idx, **kw)
    if name == 'RD':
        return run_rd(combo, x0, y0, store_ic_idx=store_ic_idx, **kw)
    if name == 'LRD':
        return run_rd(combo, x0, y0, eps_mut=kw.pop('eps_mut', EPS_MUT), store_ic_idx=store_ic_idx, **kw)
    if name == 'RD_BR':
        return run_rd(combo, x0, y0, br_auditor=True, store_ic_idx=store_ic_idx, **kw)
    if name == 'WF':
        return run_wf(combo, x0, y0, rng=rng, **kw)
    raise ValueError(name)


# ---------------- 结果表 ----------------
def summarize(name, rows_meta, res, combo, x0, y0, group):
    """每 (动力学, 参数格点) 一行汇总。"""
    out = []
    e = EPS_MAIN
    for c in range(combo.C):
        conv = res[f'conv_{e}'][c]; tcv = res[f'tconv_{e}'][c]
        n_ic = conv.size; n_conv = int(conv.sum())
        lam = float(combo.lam[c, 0]); mu = float(combo.mu[c, 0])
        row_y = np.abs(y0 - mu) <= (0.5 / N_IC) + 1e-12       # y0 最接近 μ* 的网格行
        col_x = np.abs(x0 - lam) <= (0.5 / N_IC) + 1e-12      # x0 最接近 λ̄ 的网格列
        if row_y.sum() == 0:
            row_y = y0 == y0[np.argmin(np.abs(y0 - mu))]
        if col_x.sum() == 0:
            col_x = x0 == x0[np.argmin(np.abs(x0 - lam))]
        tc = tcv[conv]
        q = lambda a: float(np.quantile(tc, a)) if tc.size else -1.0   # 无收敛初值时分位数记 −1
        rec = dict(group=group, dynamic=name, idx=c, lam_bar=lam, G=float(combo.G[c, 0]), p_star=float(combo.ps[c, 0]),
                   q_je=float(combo.qje[c, 0]), qO_mode=combo.mode[c], b_O=float(combo.bo[c, 0]),
                   qO_eq=float(combo.qO_eq[c, 0]), mu_star=mu, interior=int(combo.interior[c, 0]),
                   n_ic=n_ic, n_conv=n_conv, rate=n_conv / n_ic,
                   basin_frac=float(conv.mean()), Bx=float(conv[row_y].mean()), By=float(conv[col_x].mean()),
                   T_q25=q(0.25), T_med=q(0.5), T_q75=q(0.75), T_q90=q(0.9), T_max=T_MAX,
                   conv_rate_e01=float(res['conv_0.01'][c].mean()), conv_rate_e05=float(res['conv_0.05'][c].mean()),
                   avg_conv_rate=float((res['avg_dist'][c] < e).mean()), avg_dist_med=float(np.median(res['avg_dist'][c])),
                   amp0_med=float(np.median(res['amp0'][c])), amp1_med=float(np.median(res['amp1'][c])),
                   corner_frac=float(res['corner'][c].mean()), y1_frac_med=float(np.median(res['y1_frac'][c])),
                   x_final_med=float(np.median(res['x_final'][c])), y_final_med=float(np.median(res['y_final'][c])))
        out.append(rec)
    return out


def per_ic_rows(name, res, combo, x0, y0, group):
    e = EPS_MAIN
    recs = []
    for c in range(combo.C):
        for i in range(x0.size):
            recs.append(dict(group=group, dynamic=name, idx=c, ic=i, x0=round(float(x0[i]), 4), y0=round(float(y0[i]), 4),
                             conv=int(res[f'conv_{e}'][c, i]), tconv=int(res[f'tconv_{e}'][c, i]),
                             conv_e01=int(res['conv_0.01'][c, i]), conv_e05=int(res['conv_0.05'][c, i]),
                             avg_dist=round(float(res['avg_dist'][c, i]), 5), amp1=round(float(res['amp1'][c, i]), 5),
                             x_final=round(float(res['x_final'][c, i]), 5), y_final=round(float(res['y_final'][c, i]), 5),
                             corner=int(res['corner'][c, i])))
    return recs


PER_IC_COLS = ['group', 'dynamic', 'idx', 'ic', 'x0', 'y0', 'conv', 'tconv', 'conv_e01', 'conv_e05', 'avg_dist',
               'amp1', 'x_final', 'y_final', 'corner']
SUM_COLS = ['group', 'dynamic', 'idx', 'lam_bar', 'G', 'p_star', 'q_je', 'qO_mode', 'b_O', 'qO_eq', 'mu_star', 'interior',
            'n_ic', 'n_conv', 'rate', 'basin_frac', 'Bx', 'By', 'T_q25', 'T_med', 'T_q75', 'T_q90', 'T_max',
            'conv_rate_e01', 'conv_rate_e05', 'avg_conv_rate', 'avg_dist_med', 'amp0_med', 'amp1_med', 'corner_frac',
            'y1_frac_med', 'x_final_med', 'y_final_med']


def write_csv(path, cols, rows):
    with open(path, 'w', newline='') as f:
        w = csv.writer(f); w.writerow(cols)
        for r in rows:
            w.writerow([r[k] for k in cols])


def main_grid_params():
    lam = [0.05, 0.14, 0.30]; Gs = [15.0, 20.0, 24.0]; qjes = [0.3, 0.5, 0.8]; modes = ['fixed', 'track']
    L, GG, Q, M = [], [], [], []
    for m in modes:
        for g in Gs:
            for q in qjes:
                for l in lam:
                    L.append(l); GG.append(g); Q.append(q); M.append(m)
    return L, GG, Q, M


ANCHOR = dict(lam_bar=0.14, G=15.0, qje=0.5)


def anchor_index(L, GG, Q, M, mode):
    for i in range(len(L)):
        if abs(L[i] - ANCHOR['lam_bar']) < 1e-9 and GG[i] == ANCHOR['G'] and Q[i] == ANCHOR['qje'] and M[i] == mode:
            return i
    raise RuntimeError


def stage_main(seedseq, log):
    L, GG, Q, M = main_grid_params()
    # 主网格按 qO_mode 分成两个 Combo（热循环内省去分支）；全局 idx = 在 L/GG/Q/M 中的位置
    x0, y0 = ics()
    sub = {}
    for mode in ['fixed', 'track']:
        ids = [i for i in range(len(L)) if M[i] == mode]
        sub[mode] = dict(combo=Combo([L[i] for i in ids], [GG[i] for i in ids], [Q[i] for i in ids], mode), ids=ids)
    rows_all = []
    for mode in ['fixed', 'track']:
        rows_all += [dict(r, idx=gid) for r, gid in zip(sub[mode]['combo'].rows(), sub[mode]['ids'])]
    rows_all.sort(key=lambda r: r['idx'])
    params = dict(SEED=SEED, T_MAX=T_MAX, N_IC=N_IC, EPS_SET=EPS_SET, EPS_MAIN=EPS_MAIN, W0=W0, ETA0=ETA0, H_RD=H_RD,
                  EPS_MUT=EPS_MUT, N_WF=N_WF, S_WF=S_WF, LOGIT_CLIP=LOGIT_CLIP, W_AVG=W_AVG, W_AMP=W_AMP, DECIM=DECIM,
                  paper_numeric=dict(K=K, R=R_EX, delta=DELTA, psi=PSI, G_example=15.0, p_star_example=p_star(15.0),
                                     p_star_printed_with_Delta_eq_G_minus_R=p_star_printed(15.0, 15.0 - R_EX)),
                  A3_constants=dict(b_O=B_O_MAIN, L_D_minus_C_O=LDC, q_je=0.5, lam_bar=0.14),
                  experimental=dict(q_jl=QJL, W_AUD=W_AUD), combos=rows_all)
    json.dump(params, open(os.path.join(OUT, 'params.json'), 'w'), indent=1, ensure_ascii=False)
    write_csv(os.path.join(OUT, 'params.csv'), list(rows_all[0].keys()), rows_all)
    # 轨迹存储：锚点两模式，6 个初值
    sel = []
    for tgt in [(0.1, 0.1), (0.9, 0.9), (0.9, 0.1), (0.1, 0.9), (0.5, 0.5), (0.2, 0.3)]:
        sel.append(int(np.argmin((x0 - tgt[0]) ** 2 + (y0 - tgt[1]) ** 2)))
    anc = {m: sub[m]['ids'].index(anchor_index(L, GG, Q, M, m)) for m in ['fixed', 'track']}
    sum_rows, ic_rows, trajs = [], [], {}
    rng = np.random.default_rng(seedseq.spawn(1)[0])
    for name in DYNAMICS:
        t0 = time.time()
        for mode in ['fixed', 'track']:
            cb, ids = sub[mode]['combo'], sub[mode]['ids']
            res = run_dynamic(name, cb, x0, y0, rng, store_ic_idx=([anc[mode]], sel))
            sr = summarize(name, None, res, cb, x0, y0, 'main')
            for r, gid in zip(sr, ids):
                r['idx'] = gid
            sum_rows += sr
            ic_rows += [dict(r, idx=gid) for r, gid in zip(per_ic_rows(name, res, cb, x0, y0, 'main'), np.repeat(ids, x0.size))]
            if res.get('traj') is not None:
                trajs[f"{name}|{mode}"] = res['traj'][:, 0, :, :]      # (T/DECIM, n_sel, 2)
        dt = time.time() - t0
        log(f"[main] {name} {dt:.1f}s")
        print(f"[main] {name:9s} {dt:7.1f}s", flush=True)
        # 阶段 checkpoint：每完成一种动力学即落盘（results_<dyn>.csv / per_ic_<dyn>.csv / traj_<dyn>.npz）
        write_csv(os.path.join(OUT, f'results_{name}.csv'), SUM_COLS, [r for r in sum_rows if r['dynamic'] == name])
        write_csv(os.path.join(OUT, f'per_ic_{name}.csv'), PER_IC_COLS, [r for r in ic_rows if r['dynamic'] == name])
        np.savez_compressed(os.path.join(OUT, f'traj_{name}.npz'), **{k: v for k, v in trajs.items() if k.startswith(name + '|')})
        json.dump(dict(done_until=name, sel_ic=sel), open(os.path.join(OUT, 'ckpt.json'), 'w'))
    sum_rows.sort(key=lambda r: (DYNAMICS.index(r['dynamic']), r['idx']))
    write_csv(os.path.join(OUT, 'results_main.csv'), SUM_COLS, sum_rows)
    write_csv(os.path.join(OUT, 'per_ic_main.csv'), PER_IC_COLS, ic_rows)
    np.savez_compressed(os.path.join(OUT, 'traj_anchor.npz'), x0=x0[sel], y0=y0[sel], **trajs)
    json.dump(dict(sel_ic=sel, sel_x0=x0[sel].tolist(), sel_y0=y0[sel].tolist(), anchor_fixed=anchor_index(L, GG, Q, M, 'fixed'),
                   anchor_track=anchor_index(L, GG, Q, M, 'track'), done='main'), open(os.path.join(OUT, 'ckpt.json'), 'w'))


def stage_sens(seedseq, log):
    x0, y0 = ics(21)
    rng = np.random.default_rng(seedseq.spawn(1)[0])
    configs = []
    for e0 in [0.25, 0.5, 1.0, 2.0, 4.0, 8.0]:
        for sch in ['decay', 'fixed']:
            for mode in ['fixed', 'track']:
                configs.append(('HEDGE', dict(eta0=e0, schedule=sch), mode, 'sens_eta'))
    for em in [0.001, 0.01, 0.05]:
        for mode in ['fixed', 'track']:
            configs.append(('LRD', dict(eps_mut=em), mode, 'sens_mut'))
    for N in [100, 1000, 10000]:
        for s in [1.0, 5.0, 20.0]:
            for mode in ['fixed', 'track']:
                configs.append(('WF', dict(N=N, s=s), mode, 'sens_wf'))
    for h in [0.05, 0.1, 0.2]:
        for mode in ['fixed', 'track']:
            configs.append(('RD', dict(h=h), mode, 'sens_h'))
    for bo in [0.1, 0.02]:
        for q in [0.3, 0.5]:
            for mode in ['fixed', 'track']:
                for dyn in ['RD', 'HEDGE']:
                    configs.append((dyn, dict(b_o=bo), (mode, q), 'sens_bO'))
    sum_rows, ic_rows = [], []
    for i, (dyn, kw, mode, group) in enumerate(configs):
        if isinstance(mode, tuple):
            combo = Combo([ANCHOR['lam_bar']], [ANCHOR['G']], [mode[1]], mode[0], b_o=kw.pop('b_o'))
        else:
            combo = Combo([ANCHOR['lam_bar']], [ANCHOR['G']], [ANCHOR['qje']], mode)
        res = run_dynamic(dyn, combo, x0, y0, rng, **kw)
        for r in summarize(dyn, None, res, combo, x0, y0, group):
            r['kw'] = json.dumps(kw, default=float); r['n_ic_cfg'] = i
            sum_rows.append(r)
        ic_rows += per_ic_rows(dyn, res, combo, x0, y0, group)
        if (i + 1) % 10 == 0:
            print(f"[sens] {i + 1}/{len(configs)}", flush=True)
    cols = SUM_COLS + ['kw', 'n_ic_cfg']
    write_csv(os.path.join(OUT, 'results_sens.csv'), cols, sum_rows)
    write_csv(os.path.join(OUT, 'per_ic_sens.csv'), PER_IC_COLS, ic_rows)
    ck = json.load(open(os.path.join(OUT, 'ckpt.json'))) if os.path.exists(os.path.join(OUT, 'ckpt.json')) else {}
    ck.update(dict(done='sens', n_configs=len(configs)))
    json.dump(ck, open(os.path.join(OUT, 'ckpt.json'), 'w'))


if __name__ == '__main__':
    t_start = time.time()
    ss = np.random.SeedSequence(SEED)
    children = ss.spawn(2)
    stages = sys.argv[1:] or ['main', 'sens']
    log = lambda s: open(os.path.join(OUT, 'run.log'), 'a').write(f"{time.strftime('%H:%M:%S')} {s}\n")
    if 'main' in stages:
        stage_main(children[0], log)
    if 'sens' in stages:
        stage_sens(children[1], log)
    tot = time.time() - t_start
    json.dump(dict(total_s=tot, python=sys.version, numpy=np.__version__, stages=stages,
                   script_sha256=hashlib.sha256(open(__file__, 'rb').read()).hexdigest()),
              open(os.path.join(OUT, 'time.json'), 'w'), indent=1)
    print(f"TOTAL {tot:.1f}s", flush=True)
