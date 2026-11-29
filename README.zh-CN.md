# TAIS v2 — 双尺度时间传输 e-见证与目标导向确认调度（`Witness-Sched`）

[English](README.md) | **简体中文**

[![Branch](https://img.shields.io/badge/branch-dev%2Ftais--v2-006d77?style=flat-square)](https://github.com/Sver0411/TAIS/tree/dev/tais-v2)
[![Paper](https://img.shields.io/badge/IEEE%20TMC-12%E9%A1%B5%E8%AE%BA%E6%96%87%20(PDF)-1b365d?style=flat-square)](papers/tais-closed-loop-v2/manuscript.pdf)
[![C11 Kernel](https://img.shields.io/badge/ESP32--S3%20C11-350%20B%2F%E8%8A%82%E7%82%B9%20%C2%B7%200%E5%A0%86%E5%86%85%E5%AD%98-0e7490?style=flat-square)](src/tais/witness/c11/)
[![Audit](https://img.shields.io/badge/%E7%8B%AC%E7%AB%8B%E5%AE%A1%E8%AE%A1-72%2C192%E5%9C%BA%E5%9B%9E%E6%94%BE%20%C2%B7%200%E8%BF%9D%E8%A7%84-2a9d8f?style=flat-square)](results/v2/benchmark/manifest.json)
[![License: MIT](https://img.shields.io/badge/License-MIT-slate?style=flat-square)](LICENSE)

**面向受限丢包物联网的拜占庭容错序贯故障隔离与目标导向确认调度——全栈纯 Q16 定点整数实现，直接编译进 350 B/节点零堆内存 ESP32-S3 C11 内核。**

> **分支说明：** 本分支（`dev/tais-v2`）承载全新重构的 **TAIS v2（`Witness-Sched`）**（目标期刊：*IEEE Transactions on Mobile Computing*）。前期单节点链路自适应基线（`TAIS v1 / JALC+KNN`）完整保留在 [`main`](https://github.com/Sver0411/TAIS/tree/main) 分支，互不干扰。

[核心战绩](#核心战绩一览) · [系统架构](#系统架构) · [主基准实验](#1-主盲测基准mit-intel-berkeley-54节点室内无线传感网) · [多故障与抗造Kalman](#2-多故障类型毛刺免疫与抗造自适应-kalman-正面对决) · [瑞士高山野外验证](#3-第二套独立真实数据集epfl-sensorscope-瑞士高山气象网) · [形式化验证与ESP32-S3](#4-形式化数学定理与-esp32-s3-c11-内核剖析) · [一键复现](#快速复现) · [阅读论文 PDF](papers/tais-closed-loop-v2/manuscript.pdf)

---

## 核心战绩一览

在 **两套完全独立的真实物理世界传感器网络数据集**（**MIT Intel Berkeley 54 节点室内办公楼** + **瑞士 EPFL SensorScope 海拔 2,400 米高山露天部署**）与 **24 条真实 ESP32-S3 + E220 Sub-GHz LoRa 硬件丢包迹线** 上，累计完成 **72,192 场独立审计回放**（主实验 **35,882,084 帧** 逐帧核账 **0 次超预算违规**）：

| 核心维度 | `Witness-Sched`（本方法） | 最强 / 关键对比基线 | 领先幅度 |
| :--- | :---: | :---: | :--- |
| **主动确认 vs. 同解码器被动汇报** *(中预算 24 TX / 5 min)* | 单点 **85.94%** · 群体 **67.46%** · 综合 **70.28%** | `Passive-Witness`：63.54% · 49.34% · 52.10% | **0 额外流量**换来单点 **+22.40 pp** (`p=0.0030`)、群体 **+18.23 pp** (`p=1.95e-8`)、综合 **+18.18 pp** |
| **下行点名效率** *(每回包解决嫌疑比例)* | **65–79%** *(每发出点名 36.8–43.1%)* | `Whittle-AoI` / `Correlated-AoI`：**0–1%** | 诊断有效率提升约 **100 倍**，且发包次数少 **4–9 倍** |
| **突发阶跃偏置（$\pm 3.5^\circ$C）** *(15 分钟限时召回)* | **67.19%** *(延迟 7.46 min)* | `Passive`：10.94% · `Whittle-AoI`：6.25% | 比被动汇报高 **6.1 倍**，比 Whittle-AoI 高 **10.8 倍** |
| **瞬态 $\pm 5.0^\circ$C 单点毛刺免疫** *(误锁存率 ↓)* | **38.54%** | `Kalman`：100% · `ACI`：99.48% · `PCA`：97.40% | 误锁存率直降 **2.6 倍**（主动复查顺手给毛刺节点“洗白”） |
| **对抗加强版 Huber 自适应 Kalman** *(5 场景中预算)* | 综合召回 **72.60%** @ 风险 **12.39%** | `Adaptive-Kalman-Robust`：**32.21%** @ 12.11% | 同等低误报下高出 **+40.39 pp**（原版 Kalman 误报高达 64.35%，差 **5.2 倍**） |
| **高预算上限 & 真实断网压力** *(48 TX / 5 min；Mar. 10–11)* | **95.87%** 召回（**3.81 min**）· 达无上限理论值的 **96%** | `Oracle-Dense-Ref`（无丢包无预算天花板）：100% | 在共享有损无线预算下逼近无上限理论天花板 |
| **瑞士高山露天 WSN** *(EPFL SensorScope 20 站, 12 TX/5 min)* | 单点 **49.48%** · 受损参考 **45.83%** @ **8.36%** 风险 *(Alpine-$\delta$)* | `ACI`：51.48% · `Kalman`：70.42% · `PCA`：79.48% 风险 | 干净会话误报低 **6.2–9.5 倍**；零字节足迹外回退自动接管 **81.72%** 报告 |
| **ESP32-S3 单片机纯 C11 内核** *(Xtensa LX7 GCC 14.2)* | **350 B/节点** 状态 · **8,264 B `.text`** · **0 堆内存** | **59,732** 次 Python↔C11 逐比特对齐（UBSan 零报错） | ARM64 平均 **0.305 µs/次** · 静态栈仅 **1,328 B**（`1,239` 条指令） |

---

## 系统架构

![双尺度时间传输 e-见证与目标导向确认调度闭环架构图](results/v2/figures/fig0_architecture.png)

在真实物联网中，传统方案同时撞上四堵墙：**多分钟异步延迟**让同步空间检测直接失明（`TAIS-v1-JALC+KNN` 召回跌至 `2.08%`）；**空调开关与高山暴晒起云**让高斯滤波误报炸锅（`Spatial-Kalman-Active` 误报风险达 `64.35%` 室内 / `70.42%` 高山）；**3–5 节点抱团漂移**污染局部邻域方法（`ACI` / `Dynamic-PCA`）；**纯新鲜度 AoI 调度器**把 `99%` 以上的点名额度浪费在健康节点上。

`Witness-Sched` 在纯 Q16 定点整数（$Q_{16} = 65{,}536$）内将四个模块闭环协同，且所有阈值与增益均在物理隔离的 3 天前缀上一次性锁死：

1. **宏观足迹不相交斜率传输（`SEP-7` + 零字节足迹外回退）：** 从两两足迹互不相交的远距节点中位数估计公共环境斜率（**Theorem 1**），把几分钟前的异步邻居读数精准“搬运”到当前时刻；在严苛低占空比或稀疏带状拓扑下，零额外字节自动切换 11 节点足迹外多数面板（紧预算覆盖率 **99.22% vs. 28.11%**，高山 2.2 km 山谷自动覆盖 **81.72%**）。
2. **微观预热锚定局部差分（`NEAR-9` + 多米诺剥离）：** 通过开机预热基准差分抵消跨天空调偏移（去掉后误报暴涨 **+48%**），并在局部中位数计算前剔除已锁存/二级嫌疑邻居，防止受损参考节点带偏判定。
3. **精确 Q16 任意时刻有效 e-检测器：** 将双尺度残差等级送入满足精确有理数 Ville 不等式的整数资金过程（**Theorem 2**，$H = M = 24$，平稳误报上界 $4.17\%$），以确定性两次强命中锁存天然过滤偶发毛刺。
4. **目标导向 Q16 主动确认调度器：** 将未决嫌疑节点直接转化为 6 字节精准单点复查授权，严格计入与所有基线**完全相同的 5 分钟 TX/字节/空口时长上限**，每次回包精准解决 **65–79%** 的真实嫌疑。

---

## 1. 主盲测基准（MIT Intel Berkeley 54 节点室内无线传感网）

共 **40,320 场主回放**（`Mar. 2–9` 全盲测试 + `Mar. 10–11` 真实断网压力；6 场景 × 10 策略 × 3 档严格等预算 + 无上限参考 × 24 条 E220 实机丢包迹线；**35,882,084 帧独立审计 0 违规**）：

![中预算下 10 种策略跨 6 个场景的盲测全面对比](results/v2/figures/fig2_scenario_comparison.png)

![紧/中/宽三档严格等预算前沿曲线对比](results/v2/figures/fig1_budget_frontier.png)

![下行点名诊断有效率与群体漂移检出延迟对比](results/v2/figures/fig3_witness_sharing_and_latency.png)

- **全预算档位全面压制：** 相比同解码器被动汇报，在紧/中/宽三档预算下综合召回分别提升 **+13.19 pp / +18.18 pp / +6.56 pp**；宽预算（48 TX / 5 min）召回高达 **95.87%**、平均延迟仅 **3.81 分钟**。
- **真实断网压力（Mar. 10–11）：** 单点漂移召回 **88.54%**，达到无丢包无预算天花板（`92.71%`）的 **96%**。

---

## 2. 多故障类型、毛刺免疫与抗造自适应 Kalman 正面对决

在额外 **20,352 场独立审计扩展回放**（0 违规）中，系统验证了跨故障类型鲁棒性、组件消融与强基线公平性：

![多故障阶跃与毛刺免疫、抗造自适应 Kalman 对比以及瑞士高山 SensorScope 泛化结果](results/v2/figures/fig5_extensions_and_alpine.png)

- **突发阶跃偏置（$\pm 3.5^\circ$C）：** 限时召回 **67.19%**，是 `Passive-Witness`（`10.94%`）的 **6.1 倍**、`Whittle-AoI`（`6.25%`）的 **10.8 倍**，并全面领先 `Kalman`、`ACI` 与 `Dynamic-PCA`。
- **瞬态 $\pm 5.0^\circ$C 单点毛刺免疫：** 面对间隔 20 分钟的三次单点尖峰毛刺，`Kalman`（`100.00%`）、`ACI`（`99.48%`）、`PCA`（`97.40%`）几乎全军覆没误报警；`Witness-Sched` 仅 **38.54%**（降低 **2.6 倍**），因为主动确认在 48 秒后拉回正常读数并迅速清空毛刺累积证据。
- **Huber 门控 + 遗忘因子自适应 Kalman 对照：** 将 `Adaptive-Kalman-Robust` 调优到与 `Witness-Sched` 相同的干净会话风险（`12.11% vs. 12.39%`）后，其综合召回直接崩塌至 **32.21%**（落后 `Witness-Sched` 的 `72.60%` 整整 **−40.39 pp**），证明线性高斯模型在真实空调非平稳场中存在本质的“召回-风险墙”。
- **组件消融结论：** 去掉预热锚定导致误报风险飙升 **+49%**；去掉足迹外回退导致紧预算斜率覆盖暴跌 **−71.12 pp**；去掉多米诺剥离导致受损参考场景召回掉 **−3.38 pp** 且误报风险升至 `13.16%`；去掉二级抢占导致单点/混合召回分别掉 **−6.77 / −9.90 pp**。

---

## 3. 第二套独立真实数据集：EPFL SensorScope 瑞士高山气象网

在海拔 **2,280–2,466 米**、跨度 **2.2 公里**、高差 **186 米** 的瑞士大圣伯纳德高山露天传感网上（仅用 `Sep. 26–28` 3 天前缀自动剔除 3 个硬件损坏站点 `#6/#18/#19`，在 `Sep. 29–Oct. 6` 8 天全盲数据上运行 **9,216 场零样本 + 2,304 场 Alpine-$\delta$ 回放，12 TX / 5 min，0 违规**）：

- **零样本自保护（Indoor-$\delta = 2.5^\circ$C）：** 前缀 Ville 门控自动识别高山剧烈温差并切入 3-hit 保守增益，将干净风险死死压在 **8.78%**，而 `ACI`（`51.48%`）、`Kalman`（`70.42%`）、`PCA`（`79.48%`）全部陷入大规模误报风暴；零字节足迹外回退自动接管 **81.72%** 的评分报告。
- **前缀适配高山实质故障包络（Alpine-$\delta = 3.5^\circ$C，零测试集泄露）：** 前缀 Ville 门控立即通过满血 2-hit 认证（$u_2 = 1.96\%$），全场景召回暴涨 **+11.98 至 +16.15 pp**（单点 **49.48%**、群体 **38.02%**、混合 **35.94%**、受损参考 **45.83%**），**同时干净会话风险反而进一步降至 `8.36%`**，比 `Passive-Witness (Alpine-δ)` 仍高出 **+10.42 pp 单点 / +11.98 pp 混合 / +5.47 pp 受损参考**。

---

## 4. 形式化数学定理与 ESP32-S3 C11 内核剖析

![定理门控 T1–T2、系统属性门控 P1–P2 与 ESP32-S3 纯 C11 嵌入式内核资源审计](results/v2/figures/fig4_theorem_gates.png)

- **Theorem 1（Gate T1，8,368 项验证通过）：** 任意连续 5 节点拜占庭抱团无法控制 `SEP-7` 或 11 节点足迹外面板的奇数中位数。
- **Theorem 2（Gate T2，14,503 项验证通过）：** 精确 Q16 定点整数资助过程满足有理数 Ville 不等式（$H = M = 24$，平稳上界 $4.17\%$）且确定性 2-hit 锁存。
- **Property 1（Gate P1，53,014 项验证通过）：** 严格因果非前瞻（对未来数据任意篡改完全不变）且跨全部 72,192 场回放 0 预算违规。
- **Property 2（Gate P2，59,732 项验证通过）：** 纯 `-std=c11 -Werror` + UBSan 与 Python 逐比特完全一致（27,518 次完整状态转移）；`xtensa-esp32s3-elf-gcc 14.2.0` 交叉编译结果仅 **8,264 B `.text`**、**`.data=.bss=0 B`**、**350 B/节点** 持久内存、**1,328 B** 静态栈、**0 个堆分配符号**，ARM64 平均 **0.305 µs/次**。

---

## 快速复现

```sh
git clone -b dev/tais-v2 https://github.com/Sver0411/TAIS.git
cd TAIS
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements-lock.txt
python -m pip install -e . --no-build-isolation

# 1. 运行全部 57 项核心单元、C11 逐比特一致与门控验证测试
PYTHONPATH=src:scripts python -m pytest tests/test_witness_core.py tests/test_witness_benchmark.py -q

# 2. 校验全部 SHA-256 摘要并重新生成论文表格与 12 页 PDF
python scripts/build_v2_paper_tables.py
cd papers/tais-closed-loop-v2 && tectonic -X compile manuscript.tex
```

全量回放复现脚本位于 `scripts/`：`run_v2_benchmark.py`（主实验 40,320 场）、`run_v2_extensions.py`（扩展实验 20,352 场）、`run_v2_sensorscope.py`（高山零样本 9,216 场）与 `run_v2_sensorscope_alpine_delta.py`（高山 Alpine-$\delta$ 2,304 场）。

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。公开基准数据遵循 MIT CSAIL Intel Berkeley 与 EPFL SensorScope 原始许可条款。
