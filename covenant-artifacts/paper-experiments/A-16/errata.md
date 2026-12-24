# A-16 报告勘误注（coordinator，2026-12-24；报告原文不改）

1. report.md §5「R2 在 x≥1/4 时随 N 单调下降……x<1/4 时上升」中，后半句在 x=0.2 格点不准确。
   summary.json 的 N_limit 格点标记 R2_monotone 在 x=0.05、0.1 为 true，在 x=0.2、1/3、0.5、2/3、0.9 为 false。
   coordinator 复算 δ₂*(N)=[√(1+4xN²)−1]/(2(N−1))：x=0.2 时 N=6→0.4459、N=10→0.4444、N=100→0.4467、N=10⁸→0.4472，先降后升，非单调。
   准确表述：R2 下 δ*(N) 的「随 N 单调上升」在 x≥1/5 的全部受测格点上不成立（x≥1/4 的受测格点为单调下降）。判决与第 6 节三层结论不受影响。

2. coordinator 独立重跑（输出到 scratch，不覆盖原件）：rc=0、mutation_all_caught=true；samples.csv / samples_stress.csv / counterexamples.csv / seed.json sha256 与原件逐字节相同；summary.json 仅计时字段不同（5 项）。

3. report.md 附注称「α=0 ⇒ A=0 ⇒ δ*=√(κ/a)」有误：A=μG(α+βφ/N)=μGβφ/N，α=0 时 A≠0（基线 A=1/16，√(κ/a)=0.8281≠δ*=0.759725）。
   正确论证：α=0 时 a/A=N−1、aκ/A²=xN(N−1)，故 δ*=[√(1+4xN(N−1))−1]/(2(N−1))；N→∞ 时 A→0、a→μGβφ，得 √(κ/(μGβφ))。
   极限结论与数字不受影响。（该错误源于 coordinator 派单时给出的草稿句，已由起草批纠正。）
