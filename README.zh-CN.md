# TAIS — 信任感知重要性调度器

[English](README.md) | **简体中文**

[![论文 PDF](https://img.shields.io/badge/%E8%AE%BA%E6%96%87-IEEE%20%E6%89%8B%E7%A8%BF%20(PDF)-b31b1b?style=flat-square)](papers/tais-closed-loop/manuscript.pdf)
[![TAIS v2 分支](https://img.shields.io/badge/TAIS%20v2-dev%2Ftais--v2%20(IEEE%20TMC)-0e7490?style=flat-square)](https://github.com/Sver0411/TAIS/tree/dev/tais-v2)
[![ESP32-S3 C11](https://img.shields.io/badge/ESP32--S3%20C11-3.25%20KB%20RAM%20%C2%B7%200%20B%20%E5%A0%86-16a34a?style=flat-square)](#核心实测效果)
[![License: MIT](https://img.shields.io/badge/License-MIT-475569?style=flat-square)](LICENSE)

**TAIS 让低功耗物联网节点按需调节采样与发包频率，同时实时揪出漂移或故障传感器——零堆分配 C11 内核在 ESP32-S3 上仅占 `3.25 KB` 内存，并在 24 份真实 LoRa 硬件链路日志与 54 节点 Intel Berkeley 实测数据集上完成验证。**

> **找 TAIS v2（`Witness-Sched`）？** 面向 *IEEE TMC* 的后续多节点抗拜占庭协同隔离与确认调度系统（覆盖 Intel Berkeley 与 EPFL 高山无线传感网共 72,192 次审计回放）位于 [`dev/tais-v2`](https://github.com/Sver0411/TAIS/tree/dev/tais-v2) 分支。

[工作原理](#工作原理) · [核心实测效果](#核心实测效果) · [快速开始](#快速开始) · [论文 PDF](papers/tais-closed-loop/manuscript.pdf)

---

## 解决什么问题

野外传感器读数突然跳动时，边缘节点必须当场判断：**这是真的环境突变、传感器坏了在漂移，还是普通噪声？** 常规物联网方案常见三个痛点：

- **固定周期上报既费电又怕丢包。** 环境平稳时白白消耗电量和信道占空比，一旦遇上连续丢包又错过关键突发事件。
- **故障传感器会骗过简单变化检测。** 传感器卡死、尖峰或慢漂如果不先做健康体检，就会不停触发假告警。
- **单节点分不清慢漂移与真实大范围环境变化。** 缺少周边邻居对照时，缓慢漂移极易和房间整体升温混为一谈。

---

## 工作原理

TAIS 在一个严格因果的轻量闭环里串联四步（提供 ESP32-S3 零堆分配 C11 核心）：

- **传感器健康门控（`SensorTrust` C11）：** 实时识别卡死、超量程、尖峰、缺失与漂移，先拦截坏数据再上报。
- **变化感知闭环采样（`AdaptiveSense` + `TAIS-JALC`）：** 5 状态轻量状态机（`QUIET_ECO` / `PROBE` / `TRACK` / `SAFE_FALLBACK` / `DIAG_VERIFY`）在平稳期降频省电、事件起势时加密跟踪，并在弱网下自动保底新鲜度心跳。
- **空间邻居交叉辨识（`SpatialKNN`）：** 与物理距离最近的 4 个邻居节点做因果差分对比，把单节点慢漂和真实公共环境变化干净分开。
- **紧凑二进制编码（`Binary v1`）：** 只上传有信息量的事件与健康状态跳变，大幅压缩无效流量。

![TAIS 系统总览图](papers/tais-closed-loop/graphical_abstract.png)

---

## 核心实测效果

| 测试维度 | TAIS（`JALC-Full` / `SpatialKNN`） | 对比与收益 |
|---|---|---|
| **30% 丢包与突发衰落弱网** | 接收端 F1 提升 **+10.6 至 +11.6 pp** · P95 AoI 稳在 **42–51 s** | 开环基线 AoI 恶化至 **140–190 s** |
| **24 份真实 ESP32-S3 + E220 LoRa 日志** | F1 提升 **+7.7 至 +9.5 pp** · P95 AoI **46.4 s**（对比 **225.9 s**） | 物理射频空口时长还**低于**固定 20 s 采样（`41.6 s` vs. `43.8 s`） |
| **54 节点 Intel Berkeley × 真实 E220 丢包** | 真实墙钟 P95 AoI 直降 **-912 s**（`2,225 s → 1,313 s`） | 事件召回率提升 **+15.6 pp**（`79.4%` vs. `63.8%`） |
| **空间邻居漂移辨识（54 节点）** | 单节点漂移假告警降 **-75.0%**（`1.58 → 0.40 次/轮`） | 识别 **88.3%** 漂移且保持 **85.8%** 公共事件召回（超同成本对照 **+45.4 pp**） |
| **ESP32-S3 零堆分配 C11 内核** | 总静态内存 **3.25 KB**（控制器 `1,072 B`）· Flash **7.6 KB** · **0 B** 堆 | 主机耗时 **1.44 µs/步** · **27/27** 轨迹与 Python 逐位一致 |

![24 份真实 ESP32-S3 + E220 LoRa 硬件链路日志下的 F1、AoI 与射频空口时长对比](results/phase5_hw_trace/fig05_e220_hardware_trace_validation.png)

![54 节点 Intel Berkeley 数据集上的空间漂移识别与误报抑制效果](results/phase6_intel_berkeley/figures/fig02_spatial_identifiability_drift_vs_events.png)

完整边界分析（包括 $\le 10\text{ s}$ 超短脉冲、600 s 极缓斜坡与单点局域慢事件边界）及模块消融实验见 [论文 PDF](papers/tais-closed-loop/manuscript.pdf) 与 [docs/README.md](docs/README.md)。

---

## 快速开始

依赖 **Python 3.10+** 与 **C11 编译器**（`clang` 或 `gcc`）：

```sh
git clone --recurse-submodules https://github.com/Sver0411/TAIS.git
cd TAIS
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements-lock.txt
python -m pip install -e . --no-build-isolation

# 1. 运行核心单元测试与 Python↔C11 逐位一致性检验
python -m pytest tests/test_core_stream.py tests/test_wire_codec.py tests/test_closed_loop.py tests/test_closed_loop_c11_parity.py -q

# 2. 运行本地端到端演示
python examples/tais-core/run.py --scenario missing_cross_long --seed 20 --pace 0 --ui quiet --verify --out results/scratch/quickstart-01
python examples/tais-core/view_run.py results/scratch/quickstart-01 --tail 12
```

| 目录 | 说明 |
|---|---|
| `src/tais/closed_loop/` | `TAIS-JALC` 闭环调度器与零堆分配 ESP32-S3 C11 实现（`c11/tais_jalc.c`） |
| `src/tais/real_data/` | 因果空间 $k$-NN 漂移辨识与 MIT Intel Berkeley 54 节点数据加载器 |
| `papers/tais-closed-loop/` | 完整 IEEEtran 论文手稿（[manuscript.pdf](papers/tais-closed-loop/manuscript.pdf)）与图表 |
| `examples/`、`scripts/`、`docs/` | 本地命令行演示、E220/Intel Berkeley 基准脚本与技术报告 |

---

## 开源协议与研究体系

代码与文档采用 [MIT License](LICENSE) 开源（上游依赖见 [vendor/](vendor) 与 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）。

属于四层 AIoT 与 CPS 研究体系的 **L2 · 自适应观测层**：**L1** [ShiftProof-CSI](https://github.com/Sver0411/ShiftProof-CSI) · [SensorTrust](https://github.com/Sver0411/SensorTrust) | **L2** **TAIS** · [AdaptiveSense](https://github.com/Sver0411/AdaptiveSense) | **L3** [PQ-Slipstream](https://github.com/Sver0411/PQ-Slipstream) · [IoT-MPQUIC-Scheduler](https://github.com/Sver0411/IoT-MPQUIC-Scheduler) · [NetAdapt-IoT](https://github.com/Sver0411/NetAdapt-IoT) · [sqrtw-aoi-csit-artifacts](https://github.com/Sver0411/sqrtw-aoi-csit-artifacts) | **L4** [SafeAge-ROS2](https://github.com/Sver0411/SafeAge-ROS2) · [AgriTinyVision](https://github.com/Sver0411/AgriTinyVision) · [EdgeFaultLab](https://github.com/Sver0411/EdgeFaultLab)
