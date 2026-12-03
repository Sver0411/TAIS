# TAIS v2 — 面向弱网无线传感网的协同故障确认调度（`Witness-Sched`）

[English](README.md) | **简体中文**

[![分支](https://img.shields.io/badge/%E5%88%86%E6%94%AF-dev%2Ftais--v2-006d77?style=flat-square)](https://github.com/Sver0411/TAIS/tree/dev/tais-v2)
[![论文](https://img.shields.io/badge/IEEE%20TMC-12%20%E9%A1%B5%E8%AE%BA%E6%96%87%20(PDF)-1b365d?style=flat-square)](papers/tais-closed-loop-v2/manuscript.pdf)
[![C11 内核](https://img.shields.io/badge/ESP32--S3%20C11-350%20B%2F%E8%8A%82%E7%82%B9%20%C2%B7%200%20%E5%A0%86-0e7490?style=flat-square)](src/tais/witness/c11/)
[![审计回放](https://img.shields.io/badge/%E5%AE%A1%E8%AE%A1%E5%9B%9E%E6%94%BE-72%2C192%20%E6%AC%A1%20%C2%B7%200%20%E8%BF%9D%E4%BE%8B-2a9d8f?style=flat-square)](results/v2/benchmark/manifest.json)
[![License: MIT](https://img.shields.io/badge/License-MIT-475569?style=flat-square)](LICENSE)

**TAIS v2（`Witness-Sched`）让无线传感网在严格发包预算、异步丢包与多节点同时故障下也能快速精准定位坏传感器——纯定点 C11 内核在 ESP32-S3 上每节点仅占 `350 B` 内存，并在 72,192 次真实数据集回放中完成验证。**

> **分支说明：** 本分支（`dev/tais-v2`）承载面向 *IEEE Transactions on Mobile Computing* 的 **TAIS v2（`Witness-Sched`）**；早期单节点版本（`TAIS v1`）完整保留在 [`main`](https://github.com/Sver0411/TAIS/tree/main) 分支。

[工作原理](#工作原理) · [核心实测效果](#核心实测效果) · [快速开始](#快速开始) · [论文 PDF](papers/tais-closed-loop-v2/manuscript.pdf)

---

## 解决什么问题

在真实建筑或高山气象无线传感网里，严格的射频占空比和丢包会让传统故障检测迅速失效：

- **节点上报不同步。** 邻居之间经常隔几分钟才各自发包，依赖同步对照的检测器直接“失明”（`TAIS v1` 召回率跌到 `2.1%`）。
- **真实环境远非理想高斯分布。** 空调启停与高山昼夜温差会让卡尔曼滤波器陷入假告警风暴（误报风险 `64%–70%`），而强行收紧阈值又会把召回率打残（跌到 `32%`）。
- **只看新鲜度的调度器几乎全在白费力气。** 传统 AoI 调度把 `99%` 以上的轮询机会浪费在刷新健康节点上，真正可疑的坏节点却迟迟得不到复核。

---

## 工作原理

`Witness-Sched` 全程使用纯定点 Q16 整数运算（无需浮点单元，所有参数仅在 3 天前缀数据上冻结），组合了四项机制：

- **跨时差邻居折算（`SEP-7` + 零字节回退）：** 用互不干扰的远邻组估算全局温度斜率，把几分钟前的邻居旧读数平滑折算到当前时刻，极紧预算下覆盖率仍达 `99.2%`。
- **局部微气候锚定 + 多米诺剥离（`NEAR-9`）：** 消除空调口/日照等固定局部温差，同时自动剥离已可疑或已锁定的邻居，防止多个坏节点抱团污染参考基准。
- **二次命中可随时停止检验：** 基于精确整数超鞅（Ville 不等式）要求二次确认才锁定故障，单次突发毛刺会被后续复核自动排空，大幅减少误锁定。
- **6 字节精准复核轮询：** 在与所有基线**完全相同**的 5 分钟发包/字节/空口上限下，把宝贵的轮询额度精准投给最可疑的节点，每次返回授权可解决 **65–79%** 的可疑目标。

![TAIS v2 双尺度时差折算与主动确认闭环架构](results/v2/figures/fig0_architecture.png)

---

## 核心实测效果

在两大独立真实传感网数据集（**MIT Intel Berkeley 54 节点室内办公网** + **EPFL SensorScope 2,400 米高山气象网**）与 **24 份真实 ESP32-S3/E220 LoRa 丢包日志**上完成 **72,192 次**回放审计（`3,588 万` 帧 **0** 预算违例）：

| 测试维度 | `Witness-Sched`（本文） | 关键基线对比 |
|---|---|---|
| **主动确认 vs. 同解码器被动等待** *(24 TX / 5 min)* | 单点 **85.9%** · 群体 **67.5%** · 综合 **70.3%** | **零额外字节**下超同解码器 `Passive-Witness` **+22.4 pp**（单点）/ **+18.2 pp**（综合） |
| **轮询效率与突变阶跃故障（`±3.5 °C`）** | 每次返回授权解决 **65–79%** · 阶跃召回 **67.2%** | 授权利用率达 `Whittle-AoI`（`0–1%`）的 **~100 倍** · 阶跃召回为被动方案 **6.1 倍** |
| **瞬时尖峰抗干扰（`±5.0 °C`）** | 假锁定率压至 **38.5%** | 比 `Kalman`（`100%`）、`ACI`（`99.5%`）、`Dyn-PCA`（`97.4%`）少 **2.6 倍**误锁 |
| **对比鲁棒 Huber 自适应卡尔曼** | 召回 **72.6%** @ **12.4%** 风险 | 同等风险下召回高出 **+40.4 pp**（`Adaptive-Kalman-Robust` 仅 `32.2%` @ `12.1%` 风险） |
| **户外高山实测（EPFL SensorScope）** | 单点 **49.5%** · 污染参考 **45.8%** @ **8.4%** 风险 *(Alpine-δ)* | 误报风险比 `ACI`（`51.5%`）、`Kalman`（`70.4%`）、`PCA`（`79.5%`）低 **6.2–9.5 倍** |
| **ESP32-S3 Xtensa C11 内核** | **350 B/节点** RAM · **8.3 KB** Flash · **0 B** 堆 | ARM64 **0.305 µs/次** · **59,732** 项 Python↔C11 逐位一致检验（`UBSan` 全通过） |

![紧/中/宽三档等预算下的召回-风险前沿](results/v2/figures/fig1_budget_frontier.png)

![多故障类型、尖峰免疫、Huber-Kalman 对比与 EPFL 高山泛化结果](results/v2/figures/fig5_extensions_and_alpine.png)

完整消融实验、形式化定理门禁（`T1–T2`、`P1–P2`）及静默卡死故障边界详见 [论文 PDF](papers/tais-closed-loop-v2/manuscript.pdf)。

---

## 快速开始

依赖 **Python 3.11+** 与 **C11 编译器**（`clang` 或 `gcc`）：

```sh
git clone -b dev/tais-v2 https://github.com/Sver0411/TAIS.git
cd TAIS
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements-lock.txt
python -m pip install -e . --no-build-isolation

# 1. 运行全部 57 项单元、C11 UBSan 逐位一致性与定理门禁测试
PYTHONPATH=src:scripts python -m pytest tests/test_witness_core.py tests/test_witness_benchmark.py -q

# 2. 校验全部 SHA-256 清单并重新生成论文数据表
python scripts/build_v2_paper_tables.py
```

| 目录 | 说明 |
|---|---|
| `src/tais/witness/` | 定点 Q16 双尺度核心（`core.py`）、等预算 E220 回放（`replay.py`）、全部对比基线及 ESP32-S3 零堆分配 C11 内核（`c11/witness.{h,c}`） |
| `scripts/run_v2_*.py` | 40,320 次 Intel Berkeley 主实验、20,352 次多故障/消融扩展与 11,520 次 EPFL 高山评测脚本 |
| `papers/tais-closed-loop-v2/` | 12 页 IEEE TMC 终稿 LaTeX 源码与 [manuscript.pdf](papers/tais-closed-loop-v2/manuscript.pdf) |
| `results/v2/` | 审计 CSV、SHA-256 清单、定理核验与论文图表 |

---

## 开源协议与研究体系

采用 [MIT License](LICENSE) 开源（MIT CSAIL Intel Berkeley 与 EPFL SensorScope 数据集沿用各自原始许可）。

属于四层 AIoT 与 CPS 研究体系的 **L2 · 自适应观测层**：**L1** [ShiftProof-CSI](https://github.com/Sver0411/ShiftProof-CSI) · [SensorTrust](https://github.com/Sver0411/SensorTrust) | **L2** **TAIS (v2)** · [AdaptiveSense](https://github.com/Sver0411/AdaptiveSense) | **L3** [PQ-Slipstream](https://github.com/Sver0411/PQ-Slipstream) · [IoT-MPQUIC-Scheduler](https://github.com/Sver0411/IoT-MPQUIC-Scheduler) · [NetAdapt-IoT](https://github.com/Sver0411/NetAdapt-IoT) · [sqrtw-aoi-csit-artifacts](https://github.com/Sver0411/sqrtw-aoi-csit-artifacts) | **L4** [SafeAge-ROS2](https://github.com/Sver0411/SafeAge-ROS2) · [AgriTinyVision](https://github.com/Sver0411/AgriTinyVision) · [EdgeFaultLab](https://github.com/Sver0411/EdgeFaultLab)
