#!/usr/bin/env python3
"""Build IEEE paper metrics and tables from the audited TAIS replay artifacts."""
import csv
import json
import os
import subprocess
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results/v2"
PAPER = ROOT / "papers/tais-closed-loop-v2"
POLICIES = {
    "Witness-Sched": ("Witness", "Witness-Sched"),
    "Passive-Witness": ("Passive", "Passive-Witness"),
    "Whittle-AoI": ("Whittle", "Whittle-AoI"),
    "Correlated-AoI": ("Correlated", "Correlated-AoI"),
    "Innovation-Trigger": ("Innovation", "Innovation-Trigger"),
    "Spatial-Kalman-Active": ("Kalman", "Spatial-Kalman-Active"),
    "Dynamic-PCA": ("Pca", "Dynamic-PCA"),
    "Adaptive-Conformal-AgeBlind": ("Aci", "Adaptive-Conformal-AgeBlind"),
    "TAIS-v1-JALC+KNN": ("Tais", "TAIS-v1-JALC+KNN"),
    "Oracle-Dense-Ref": ("Dense", "Oracle-Dense-Ref"),
}
SCENARIOS = {
    "single_drift": ("Single", "Single drift"),
    "cohort_multi_drift": ("Cohort", "Cohort drift"),
    "drift_plus_event": ("Mixed", "Drift + ramp"),
    "corrupted_ref_stress": ("Corrupt", "Corrupt reference"),
    "clean_background": ("Clean", "Clean background"),
    "common_env_ramp": ("Ramp", "Common ramp"),
}
MAIN_METRICS = (
    ("single_drift", "timely_fault_recall", "Recall", "Single"),
    ("cohort_multi_drift", "timely_fault_recall", "Recall", "Cohort"),
    ("drift_plus_event", "timely_fault_recall", "Recall", "Mixed"),
    ("corrupted_ref_stress", "timely_fault_recall", "Recall", "Corrupt"),
    ("clean_background", "false_fault_rate", "False", "Clean FF"),
    ("clean_background", "unresolved_rate", "Unresolved", "Clean U"),
    ("common_env_ramp", "event_false_fault_rate", "False", "Ramp FF"),
    ("common_env_ramp", "physical_event_recall", "Recall", "Ramp E"),
    ("clean_background", "first_latch_session_risk", "Risk", "Clean risk"),
)
FRONTIER_METRICS = (
    ("mean_tx", "Frames", "Frames", ".1f"),
    ("mean_bytes", "Bytes", "Bytes", ",.0f"),
    ("mean_aux_airtime_s", "Aux", "AUX (s)", ".2f"),
    ("timely_fault_recall", "Recall", "Fault recall", "%"),
    ("clean_false_fault", "False", "Clean FF", "%"),
    ("unresolved_rate", "Unresolved", "U", "%"),
    ("physical_event_recall", "Event", "Event recall", "%"),
    ("deadline_censored_latency_min", "Latency", "Delay (min)", ".2f"),
    ("first_latch_session_risk", "Risk", "Pooled risk", "%"),
)
FIGURES = (
    "fig1_budget_frontier.pdf", "fig2_scenario_comparison.pdf",
    "fig3_witness_sharing_and_latency.pdf", "fig4_theorem_gates.pdf",
)


def read_csv(relative):
    with (RESULTS / relative).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def indexed(rows, *keys):
    index = {}
    for row in rows:
        key = tuple(row[k] for k in keys)
        if key in index:
            raise ValueError(f"Duplicate record for {key}")
        index[key] = row
    return index


def number(value, spec):
    if value in ("", None):
        return r"\textemdash"
    if spec == "%":
        return format(Decimal(str(value)) * 100, ".2f")
    return format(Decimal(str(value)), spec)


def count(value):
    return number(value, ",.0f")


def probability(value):
    value = float(value)
    if value >= .001:
        return f"{value:.6g}"
    coefficient, exponent = f"{value:.2e}".split("e")
    return rf"\ensuremath{{{coefficient}\!\times\!10^{{{int(exponent)}}}}}"


def define(macros, name, value):
    if name in macros and macros[name] != str(value):
        raise ValueError(f"Conflicting values for {name}")
    macros[name] = str(value)
    return "\\" + name


def table(name, label, caption, headers, rows, note, *, columns=None, wide=True):
    env = "table*" if wide else "table"
    note_width = r".98\textwidth" if wide else r"\columnwidth"
    columns = columns or "@{}l" + "r" * (len(headers) - 1) + "@{}"

    def line(cells):
        return " & ".join(cells) + r" \\"

    body = [
        rf"\begin{{tabular}}{{{columns}}}", r"\toprule", line(headers),
        r"\midrule", *[row if isinstance(row, str) else line(row) for row in rows],
        r"\bottomrule", r"\end{tabular}",
    ]
    if wide:
        body = [r"\setlength{\tabcolsep}{4.5pt}", r"\resizebox{\textwidth}{!}{%", *body, "}"]
    return "\n".join([
        rf"\newcommand{{\{name}}}{{%",
        rf"\begin{{{env}}}[!t]", r"\centering",
        rf"\caption{{{caption}}}", rf"\label{{{label}}}", r"\footnotesize",
        *body, r"\par\smallskip",
        rf"\parbox{{{note_width}}}{{\footnotesize {note}}}",
        rf"\end{{{env}}}", "}",
    ])


def host_stack():
    source = ROOT / "src/tais/witness/c11/witness.c"
    with TemporaryDirectory(prefix="tais-paper-stack-") as tmp:
        obj = Path(tmp) / "witness.o"
        subprocess.run(
            [os.environ.get("CC", "clang"), "-std=c11", "-O2", "-fstack-usage",
             "-c", source, "-o", obj], check=True,
        )
        report = obj.with_suffix(".su").read_text()
    frames = {line.split("\t")[0].rsplit(":", 1)[-1]: int(line.split("\t")[1])
              for line in report.splitlines()}
    return frames["ew_evaluate"], frames["ew_panel"]


def headline_table(macros, summary, frontier, split):
    outage = split != "held_out"
    prefix = "Outage" if outage else "Medium"
    fields = MAIN_METRICS if not outage else tuple(
        m for m in MAIN_METRICS if m[2] != "Unresolved"
    )
    rows = []
    for arm, (short, label) in POLICIES.items():
        budget = "dense" if short == "Dense" else "medium"
        pooled = frontier[split, budget, arm]
        cells = [label]
        for scenario, field, suffix, _ in fields:
            data = summary[split, budget, scenario, arm]
            cells.append(define(macros, prefix + short + SCENARIOS[scenario][0] + suffix,
                                number(data[field], "%")))
        cells.extend((
            define(macros, prefix + short + "Pooled",
                   number(pooled["timely_fault_recall"], "%")),
            define(macros, prefix + short + "Delay",
                   number(pooled["deadline_censored_latency_min"], ".2f")),
        ))
        if short == "Witness":
            cells = [rf"\textbf{{{cell}}}" for cell in cells]
        if short == "Dense":
            rows.append(r"\midrule")
        rows.append(cells)
    common = (r"Rates are percentages. FF denotes false fault, E denotes event recall, and "
              r"clean risk counts any fault decision per healthy mote-session. "
              r"Delay is pooled deadline-censored latency. The dense reference is uncapped.")
    return table(
        "OutageTable" if outage else "MediumTable",
        "tab:outage" if outage else "tab:medium",
        (r"Outage Stress Split, \OutageDates{} (Medium Cap)"
         if outage else "Main Held-Out Medium Comparison"),
        ("Policy", *(m[3] for m in fields), "Pooled", "Delay (min)"), rows,
        common + (r" The first day contributes warm-up only." if outage else r" U denotes unresolved."),
    )


def frontier_table(macros, frontier, budgets):
    rows = []
    for budget in (*budgets, "dense"):
        if rows:
            rows.append(r"\midrule")
        cap_name = budget.capitalize()
        cap = (rf"\{cap_name}CapFrames/\{cap_name}CapBytes/\{cap_name}CapAux"
               if budget != "dense" else r"\textemdash")
        rows.append(rf"\multicolumn{{10}}{{@{{}}l}}{{\textit{{{cap_name} ({cap})}}}} \\")
        for arm, (short, label) in POLICIES.items():
            if (key := ("held_out", budget, arm)) not in frontier:
                continue
            data = frontier[key]
            cells = [label]
            for field, suffix, _, spec in FRONTIER_METRICS:
                if budget == "dense" and field in ("mean_tx", "mean_bytes", "mean_aux_airtime_s"):
                    cells.append(r"\textemdash")
                else:
                    cells.append(define(macros, "Front" + cap_name + short + suffix,
                                        number(data[field], spec)))
            if short == "Witness":
                cells = [rf"\textbf{{{cell}}}" for cell in cells]
            rows.append(cells)
    return table(
        "FrontierTable", "tab:frontier", "Equal-Cap Budget Frontier (Held-Out)",
        ("Policy", *(m[2] for m in FRONTIER_METRICS)), rows,
        r"Group headings give caps per \BudgetMinutes{} min in frames/bytes/ms of AUX proxy. "
        r"Actual charges are means per session. Rates are percentages. FF is false fault, U is "
        r"unresolved, and pooled risk includes healthy mote-sessions across all scenarios.",
    )


def paired_table(macros, pairs):
    recall = "timely_fault_recall"
    selected = (
        ("single_drift", "Passive-Witness", recall, "Single recall"),
        ("single_drift", "Dynamic-PCA", recall, "Single recall"),
        ("single_drift", "Passive-Witness", "deadline_censored_latency_min", "Single delay"),
        ("cohort_multi_drift", "Passive-Witness", recall, "Cohort recall"),
        ("cohort_multi_drift", "Adaptive-Conformal-AgeBlind", recall, "Cohort recall"),
        ("cohort_multi_drift", "Spatial-Kalman-Active", recall, "Cohort recall"),
        ("drift_plus_event", "Passive-Witness", recall, "Mixed recall"),
        ("corrupted_ref_stress", "Passive-Witness", recall, "Corrupt-ref. recall"),
        ("clean_background", "Passive-Witness", "false_fault_rate", "Clean false fault"),
        ("clean_background", "Passive-Witness", "first_latch_session_risk", "Clean risk"),
        ("clean_background", "Adaptive-Conformal-AgeBlind", "first_latch_session_risk", "Clean risk"),
        ("clean_background", "Spatial-Kalman-Active", "first_latch_session_risk", "Clean risk"),
        ("common_env_ramp", "Passive-Witness", "physical_event_recall", "Ramp event recall"),
        ("common_env_ramp", "Spatial-Kalman-Active", "event_false_fault_rate", "Ramp false fault"),
    )
    fields = {"p_holm": "SeedHolm", "day_p_exact": "DayExact",
              "day_p_holm": "DayHolm", "p_exact": "SeedExact"}
    rows = []
    for scenario, arm, metric, label in selected:
        short, baseline = POLICIES[arm]
        d = pairs["held_out", "medium", scenario, arm, metric]
        stem = "Pair" + SCENARIOS[scenario][0] + short + {
            recall: "Recall", "deadline_censored_latency_min": "Delay", "false_fault_rate": "False",
            "first_latch_session_risk": "Risk", "physical_event_recall": "Event",
            "event_false_fault_rate": "False",
        }[metric]
        scale = 1 if d["unit"] == "min" else 100

        def signed(field):
            return f"{Decimal(d[field]) * scale:+.2f}"

        effect = define(macros, stem + "Effect", signed("paired_difference"))
        intervals = []
        for prefix, suffix in (("", "Seed"), ("day_", "Day")):
            lo = define(macros, stem + suffix + "Low", signed(prefix + "ci95_low"))
            hi = define(macros, stem + suffix + "High", signed(prefix + "ci95_high"))
            intervals.append(f"[{lo}, {hi}]")
        pvalues = {field: define(macros, stem + suffix, probability(d[field]))
                   for field, suffix in fields.items()}
        rows.append([label, baseline, effect, intervals[0], pvalues["p_holm"],
                     intervals[1], pvalues["day_p_exact"], pvalues["day_p_holm"]])
    return table(
        "PairedTable", "tab:paired", "Paired Statistical Contrasts (Held-Out Medium)",
        ("Endpoint", "Comparator", r"$\Delta$", r"Day$\times$seed CI", r"Holm $p$",
         "Day CI", r"Day exact $p$", r"Day Holm $p$"), rows,
        r"Effects are Witness-Sched minus comparator in percentage points or minutes (delay). "
        r"CIs are pointwise 95\% bootstrap intervals. Holm families include all "
        r"\HolmTests{} contrasts per split and analysis, including contrasts outside this table.",
        columns="@{}llrrrrrr@{}",
    )


def gate_table(macros, audit, esp32):
    gates = [read_csv(f"gates/gate_t{i}.csv") for i in range(1, 5)]
    summary = audit["theorem_gates"]
    rows = []
    for i, (key, label_prefix, scope) in enumerate((
        ("T1", "T1", "Footprint map, medians, boundaries"),
        ("T2", "T2", "Ville gain and funding arithmetic"),
        ("T3", "P1", "Causality and ledger fixtures"),
        ("T4", "P2", "Integer C11 transition parity"),
    )):
        gate = gates[i]
        checks = sum(int(row.get("checks") or 0) for row in gate)
        passed = all(row["pass"] == "True" for row in gate)
        windows = sum(int(row.get("charged_windows") or 0) for row in gate)
        recorded = summary[key]
        if (checks, windows, passed) != (recorded["checks"], recorded["budget_windows"], recorded["pass"]):
            raise ValueError(f"Manifest disagrees with {key}")
        checks_tex = define(macros, "Gate" + ("One", "Two", "Three", "Four")[i], count(checks))
        rows.append((label_prefix + " " + scope, checks_tex, "Pass" if passed else "Fail"))
    define(macros, "GateThreeWindows", count(summary["T3"]["budget_windows"]))
    define(macros, "GateFourWindows", count(summary["T4"]["budget_windows"]))
    trace = indexed(gates[3], "case")
    define(macros, "DecoderParityRows", count(trace["phase3_ubsan_transition_parity",]["checks"]))
    resources = trace["strict_c11_bench_nm",]
    stack, panel = host_stack()
    define(macros, "PanelStack", count(panel))
    esp_abi = esp32["abi_struct_sizes_bytes"]
    esp_stack = esp32["function_stack_usage"]["ew_evaluate"]["bytes"]
    esp_panel = esp32["function_stack_usage"]["ew_panel"]["bytes"]
    esp_text = esp32["object_section_sizes_bytes"][".text"]
    esp_total_text = esp32["size_berkeley_totals_bytes"]["text"]
    esp_insns = esp32["ew_evaluate_static_instruction_count"]
    arm_mean = esp32["arm64_host_timing"]["mean_us_per_call"]
    arm_p99 = esp32["arm64_host_timing"]["p99_us"]
    define(macros, "EspTextBytes", count(esp_text))
    define(macros, "EspTotalTextBytes", count(esp_total_text))
    define(macros, "EspStackBytes", count(esp_stack))
    define(macros, "EspPanelStackBytes", count(esp_panel))
    define(macros, "EspStaticInsns", count(esp_insns))
    define(macros, "ArmMeanUs", f"{arm_mean:.3f}")
    define(macros, "ArmPnnUs", f"{arm_p99:.2f}")
    define(macros, "HostStack", count(stack))
    if (esp_abi["tais_witness_node_t"], esp_abi["ew_gateway_t"], esp_abi["ew_roster_t"],
            esp_abi["ew_config_t"]) != (208, 108, 34, 52):
        raise ValueError("ESP32-S3 ABI sizes differ from expected 350 B/mote + 52 B")
    rows += [r"\midrule"]
    for label, name, value, unit in (
        ("Sender / gateway / roster (32-bit Xtensa)", "PersistentBytes", resources["sizeof_total_bytes"], "B/mote"),
        ("Shared frozen configuration", "SharedBytes", resources["sizeof_shared_config_bytes"], "B"),
        ("ESP32-S3 Xtensa \\texttt{.text} (GCC 14.2)", "EspTextRow", esp_text, "B"),
        ("ESP32-S3 \\texttt{ew\\_evaluate} stack / insns", "EspStackRow", esp_stack, rf"B ({count(esp_insns)} insns)"),
        ("Named heap allocator symbols", "HeapSymbols", resources["heap_symbols"], "symbols"),
        ("ARM64 host timing (27,518 calls)", "ArmTimingRow", f"{arm_mean:.3f}", rf"$\mu$s (p99 {arm_p99:.1f})"),
    ):
        val = value if name == "ArmTimingRow" else count(value)
        rows.append((label, define(macros, name, val), unit))
    define(macros, "SenderBytes", count(resources["sizeof_node_bytes"]))
    define(macros, "GatewayBytes", count(resources["sizeof_gateway_bytes"]))
    define(macros, "RosterBytes", count(resources["sizeof_roster_bytes"]))
    return table(
        "GatesTable", "tab:gates", "Verification Gates and ESP32-S3 C11 Kernel Profile",
        ("Gate or embedded resource", "Count", "Status / unit"), rows,
        r"T1--T2 are mathematical theorem gates; P1--P2 are verified system properties "
        r"(P1 covers \GateThreeWindows{} fixture windows; P2 covers \DecoderParityRows{} "
        r"decoder transitions). Persistent per-mote state is \SenderBytes{}+\GatewayBytes{}+\RosterBytes{}=\PersistentBytes{}~B "
        r"on both 32-bit Xtensa LX7 and 64-bit ARM64; ESP32-S3 \texttt{.data}=\texttt{.bss}=0~B, total text=\EspTotalTextBytes{}~B.",
        wide=False, columns="@{}lrl@{}",
    )


def protocol_macros(macros, manifest, calibration):
    put = lambda name, value: define(macros, name, count(value))
    for split, prefix in (("prefix", "Prefix"), ("held_out", "Held"), ("blind_confirmatory", "Outage")):
        dates = manifest[split + "_dates"]
        months = ("Jan.", "Feb.", "Mar.", "Apr.", "May", "Jun.", "Jul.", "Aug.",
                  "Sep.", "Oct.", "Nov.", "Dec.")
        first, last = dates[0].split("-"), dates[-1].split("-")
        start = f"{months[int(first[1]) - 1]}~{int(first[2])}"
        end = str(int(last[2])) if first[1] == last[1] else f"{months[int(last[1]) - 1]}~{int(last[2])}"
        define(macros, prefix + "Dates", start + "--" + end)
        put(prefix + "Days", len(dates))
    for field, name in (("warmup_ms", "Warmup"), ("session_length_ms", "Session"),
                        ("deadline_ms", "Deadline"), ("budget_window_ms", "Budget"),
                        ("assessment_window_ms", "Assessment")):
        put(name + "Minutes", manifest[field] // 60_000)
    start = manifest["session_start_ms_of_day"]
    end = start + manifest["session_length_ms"]
    define(macros, "SessionClock", "--".join(f"{t // 3_600_000:02d}:{t // 60_000 % 60:02d}" for t in (start, end)))
    for cap in manifest["budgets"]:
        stem = cap["name"].capitalize() + "Cap"
        put(stem + "Frames", cap["tx"])
        put(stem + "Bytes", cap["bytes"])
        define(macros, stem + "Aux", number(Decimal(cap["aux_us"]) / 1000, ".1f"))
    for frame, size in manifest["frame_bytes"].items():
        put(frame.capitalize() + "Bytes", size)
    put("AuxProxy", manifest["frame_aux_proxy_us"])
    put("Occupancy", manifest["exclusive_channel_occupancy_ms"])
    put("MappedMotes", len(calibration["mote_ids_in_roster_order"]))
    put("CommissionedMotes", len(calibration["commissioning_offsets_mC"]))
    put("TraceCount", len(manifest["traces"]))
    put("TraceRegimes", len({p["regime"] for p in manifest["traces"]}))
    put("HardwareSeeds", len({p["id"].rsplit("seed", 1)[1] for p in manifest["traces"]}))
    put("PolicyCount", len(manifest["policies"]))
    put("ScenarioCount", len(manifest["scenarios"]))
    put("ModelDigests", len(manifest["frozen_model_sha256"]))
    put("ManifestSourceCount", len(manifest["source_sha256"]))
    put("ManifestArtifactCount", len(manifest["artifact_sha256"]))
    put("RunCount", manifest["run_rows"])
    put("BootstrapDraws", manifest["bootstrap_draws"])
    put("HolmTests", manifest["inference"]["tests_per_holm_family"])
    put("LatencyResolution", manifest["inference"]["paired_latency_resolution_ms"])
    put("DriftMargin", manifest["frozen_operating_point"]["delta_mC"])
    put("BetSeconds", calibration["bet_spacing_ms"] // 1000)
    date = manifest["blind_confirmatory_dates"][0]
    put("OutageFirstRaw", manifest["coverage"][date]["raw_observations"])
    put("OutageLastRaw", manifest["coverage"][manifest["blind_confirmatory_dates"][-1]]["raw_observations"])
    audit = manifest["audit"]
    put("AuditedRuns", audit["budgeted_rows_recomputed_from_packets"])
    put("CapViolations", audit["budget_violations"])
    put("AuditedFrames", sum(v for k, v in audit["per_kind_transmissions"].items() if k != "retries"))
    for key, val in audit["per_kind_transmissions"].items():
        put("Charged" + key.capitalize(), val)

    gate = read_csv("gates/gate_t2.csv")[0]
    q = 1 << 16
    h = int(gate["alarm_q16"]) // q
    put("RiskDenom", h)
    put("FundedBets", int(gate["reserve_q16"]) // (q // h))
    put("ReserveQ", gate["reserve_q16"])
    put("AlarmQ", gate["alarm_q16"])
    put("FundQ", q // h)
    put("OneStrongQ", gate["one_hit_q16"])
    put("TwoStrongQ", gate["two_hit_q16_before_cap"])
    define(macros, "VilleRisk", f"{100 / h:.2f}")
    gains = calibration["gains_q16"]
    for name, val in zip(("Zero", "One", "Two"), gains, strict=True):
        put("Gain" + name, val)
    n = calibration["null_bets"]
    for name, key in (("NullBets", "n"), ("WeakNullBets", "k1"), ("StrongNullBets", "k2")):
        put(name, n[key])
    if any(Fraction(n[key]) != Fraction(gate[key]) for key in ("n", "k1", "k2", "u1", "u2")):
        raise ValueError("Calibration and T2 gate disagree")
    for name, key in (("WeakTail", "u1"), ("StrongTail", "u2")):
        define(macros, name, f"{100 * float(Fraction(n[key])):.2f}")
    define(macros, "VilleMeanGain", f"{float(Fraction(gate['lhs_q16']) / q):.6f}")
    strata = n["strata"]
    put("TailStrata", len(strata))
    put("FailingStrata", sum(
        gains[0] + (gains[1] - gains[0]) * Fraction(s["k1"], s["n"])
        + (gains[2] - gains[1]) * Fraction(s["k2"], s["n"]) > q
        for s in strata if s["n"]
    ))
    define(macros, "LargestStrongTail", f"{100 * max(float(Fraction(s['u2'])) for s in strata):.2f}")
    for bin_key, suffix in zip(
        ("temp_le15", "temp_15_30", "temp_gt30", "loc_warmup", "loc_pair"),
        ("Short", "Middle", "Long", "Warm", "Pair"), strict=True,
    ):
        weak, strong = calibration["thresholds_mC"][bin_key]
        put("Weak" + suffix, weak)
        put("Strong" + suffix, strong)
        put("Pool" + suffix, calibration["quantiles"][bin_key]["n"])


def replay_diagnostics(macros, manifest, summary, frontier, pairs):
    def pct(name, x):
        return define(macros, name, f"{100 * x:.2f}")

    def get(budget, scenario, arm, split="held_out"):
        return summary[split, budget, scenario, arm]

    def pooled(budget, arm):
        return float(frontier["held_out", budget, arm]["timely_fault_recall"])

    w, p, k, a = "Witness-Sched", "Passive-Witness", "Spatial-Kalman-Active", "Adaptive-Conformal-AgeBlind"
    for budget in ("tight", "medium", "generous"):
        pct(budget.capitalize() + "ActiveGain", pooled(budget, w) - pooled(budget, p))
    pct("AciCohortGain", float(get("medium", "cohort_multi_drift", w)["timely_fault_recall"])
        - float(get("medium", "cohort_multi_drift", a)["timely_fault_recall"]))
    for name, scenario, field in (
        ("KalmanCleanRatio", "clean_background", "false_fault_rate"),
        ("KalmanRampRatio", "common_env_ramp", "event_false_fault_rate"),
        ("KalmanRiskRatio", "clean_background", "first_latch_session_risk"),
    ):
        ratio = float(get("medium", scenario, k)[field]) / float(get("medium", scenario, w)[field])
        define(macros, name, f"{ratio:.1f}")

    single = get("medium", "single_drift", w, "blind_confirmatory")
    dense = get("dense", "single_drift", "Oracle-Dense-Ref", "blind_confirmatory")
    define(macros, "OutageDenseShare", f"{100 * float(single['timely_fault_recall']) / float(dense['timely_fault_recall']):.0f}")
    for name, row in (("OutageWitness", single), ("OutageDense", dense)):
        define(macros, name + "Hits", count(row["fault_hits"]))
        define(macros, name + "Episodes", count(row["fault_total"]))
    for key, rows in (("Held", [r for r in pairs.values() if r["split"] == "held_out"]),
                      ("Outage", [r for r in pairs.values() if r["split"] == "blind_confirmatory"])):
        define(macros, key + "SeedPairs", count(rows[0]["n_pairs"]))
        define(macros, key + "TracePairs", count(rows[0]["n_trace_pairs"]))
        define(macros, key + "DayHolmRejects", count(sum(float(r["day_p_holm"]) <= .05 for r in rows)))
        define(macros, key + "SeedHolmRejects", count(sum(float(r["p_holm"]) <= .05 for r in rows)))
        define(macros, key + "MinDayExact", probability(min(float(r["day_p_exact"]) for r in rows)))
    clean = get("medium", "clean_background", w)
    define(macros, "CleanFalseSessions", count(clean["first_latch_false_mote_sessions"]))
    define(macros, "CleanSessions", count(clean["healthy_mote_sessions"]))

    runs = read_csv("benchmark/runs.csv")
    if len(runs) != manifest["run_rows"]:
        raise ValueError("Unexpected run count")
    outage_first, outage_last = manifest["blind_confirmatory_dates"]
    first_dense = [r for r in runs if r["day"] == outage_first and r["budget"] == "dense"
                   and r["scenario"] == "clean_background"]
    if not first_dense or any(int(r["witness_samples"]) for r in first_dense):
        raise ValueError("First outage date is no longer warm-up only")
    define(macros, "OutageFirstScored", count(first_dense[0]["witness_samples"]))
    last_dense = next(r for r in runs if r["day"] == outage_last and r["budget"] == "dense"
                      and r["scenario"] == "clean_background")
    define(macros, "OutageLastScored", count(last_dense["witness_samples"]))
    medium = [r for r in runs if r["split"] == "held_out" and r["budget"] == "medium"]
    wclean = [r for r in medium if r["policy"] == w and r["scenario"] == "clean_background"]
    flags = sum(int(r["physical_excursion_samples"]) for r in wclean)
    scored = sum(int(r["witness_samples"]) for r in wclean)
    define(macros, "CleanFlags", count(flags))
    define(macros, "CleanReports", count(scored))
    pct("CleanExcursion", flags / scored)
    prefix = [r for r in read_csv("feasibility/phase3_prefix_sanity_runs.csv")
              if r["policy"] == w and r["budget"] == "medium" and r["scenario"] == "clean_background"]
    pct("PrefixExcursion", sum(int(r["physical_excursion_samples"]) for r in prefix)
        / sum(int(r["witness_samples"]) for r in prefix))
    corrupt = [r for r in medium if r["policy"] == w and r["scenario"] == "corrupted_ref_stress"]
    both = sum(int(r["fault_hits"]) == 2 for r in corrupt)
    define(macros, "BothFaultHits", count(both))
    define(macros, "BothFaultRuns", count(len(corrupt)))
    pct("BothFaultRecall", both / len(corrupt))
    pct("PrimaryCorruptRecall", float(get("medium", "corrupted_ref_stress", w)["primary_stress_fault_recall"]))
    pct("ReferenceCorruptRecall", float(get("medium", "corrupted_ref_stress", w)["corrupt_reference_recall"]))

    grant_rates, aoi_rates = [], []
    for scenario, (short, _) in SCENARIOS.items():
        for policy in (w, "Whittle-AoI", "Correlated-AoI"):
            row = get("medium", scenario, policy)
            stem = "Grant" + short + POLICIES[policy][0]
            sent, returned, settled = (int(row[key]) for key in
                                       ("polls_sent", "polls_returned", "poll_target_resolutions"))
            for key, value in (("Sent", sent), ("Returned", returned), ("Resolved", settled)):
                define(macros, stem + key, count(value))
            pct(stem + "PerSent", settled / sent)
            pct(stem + "PerReturn", settled / returned)
            (grant_rates if policy == w else aoi_rates).append(settled / returned)
    define(macros, "GrantReturnLow", f"{100 * min(grant_rates):.0f}")
    define(macros, "GrantReturnHigh", f"{100 * max(grant_rates):.0f}")
    define(macros, "AoiReturnLow", f"{100 * min(aoi_rates):.0f}")
    define(macros, "AoiReturnHigh", f"{100 * max(aoi_rates):.0f}")
    wmedium = [r for r in medium if r["policy"] == w]
    define(macros, "MultiTargetPolls", count(sum(int(r["multi_target_polls"]) for r in wmedium)))
    for key, suffix in (("strict_slope_samples", "Strict"), ("outside_slope_samples", "Outside"),
                        ("local_only_samples", "LocalOnly")):
        pct("Clean" + suffix + "Coverage", sum(int(r[key]) for r in wclean) / scored)


def extension_tables(macros):
    ext_manifest = json.loads((RESULTS / "extensions/manifest.json").read_text())
    for name, expected in ext_manifest["artifact_sha256"].items():
        if sha256((RESULTS / "extensions" / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Extension checksum mismatch for {name}")
    define(macros, "ExtAuditedRuns", count(ext_manifest["radio_audit"]["held_out_runs"]))

    ab_med = indexed(read_csv("extensions/ablation_medium.csv"), "variant", "scenario")
    ab_tight = indexed(read_csv("extensions/ablation_tight_fallback.csv"), "variant", "scenario")
    rk = indexed(read_csv("extensions/robust_kalman_check.csv"), "variant", "scenario")
    bet = indexed(read_csv("extensions/bet_spacing_sensitivity.csv"), "bet_spacing_ms")
    mf = indexed(read_csv("extensions/multifault_medium.csv"), "scenario", "policy")

    # Table IV: Ablations + Tight Fallback + Robust Kalman + Post-Hoc Bet Spacing
    ab_rows = [r"\multicolumn{9}{@{}l}{\textit{Component ablations (Held-out Medium, 24 TX / 5 min)}} \\"]
    for variant, short in (
        ("Full (Witness-Sched)", "Full"),
        ("w/o Outside-Footprint Fallback", "NoOutside"),
        ("w/o Domino Peeling", "NoPeel"),
        ("w/o Warmup Anchoring", "NoWarm"),
        ("w/o Tier-2 Preemption", "NoPreempt"),
        ("w/o Active Confirmation", "NoActive"),
    ):
        r = ab_med[variant, "pooled"]
        cells = [
            variant,
            define(macros, f"Abl{short}Single", number(r["single_recall"], "%")),
            define(macros, f"Abl{short}Cohort", number(r["cohort_recall"], "%")),
            define(macros, f"Abl{short}Corrupt", number(r["corrupt_recall"], "%")),
            define(macros, f"Abl{short}Pooled", number(r["pooled_recall"], "%")),
            define(macros, f"Abl{short}CleanFF", number(r["clean_false_fault"], "%")),
            define(macros, f"Abl{short}Risk", number(r["clean_session_risk"], "%")),
            define(macros, f"Abl{short}Delay", number(r["censored_latency_min"], ".2f")),
            define(macros, f"Abl{short}Slope", number(Decimal(r["slope_coverage_pct"]) / 100, "%")),
        ]
        if short == "Full":
            cells = [rf"\textbf{{{c}}}" for c in cells]
        ab_rows.append(cells)

    ab_rows += [r"\midrule", r"\multicolumn{9}{@{}l}{\textit{Outside-footprint fallback impact at Tight budget (12 TX / 5 min)}} \\"]
    for variant, short in (("Full (Witness-Sched)", "TightFull"), ("w/o Outside-Footprint Fallback", "TightNoOut")):
        r = ab_tight[variant, "pooled"]
        cells = [
            variant + " (Tight)",
            define(macros, f"Abl{short}Single", number(r["single_recall"], "%")),
            define(macros, f"Abl{short}Cohort", number(r["cohort_recall"], "%")),
            define(macros, f"Abl{short}Corrupt", number(r["corrupt_recall"], "%")),
            define(macros, f"Abl{short}Pooled", number(r["pooled_recall"], "%")),
            define(macros, f"Abl{short}CleanFF", number(r["clean_false_fault"], "%")),
            define(macros, f"Abl{short}Risk", number(r["clean_session_risk"], "%")),
            define(macros, f"Abl{short}Delay", number(r["censored_latency_min"], ".2f")),
            define(macros, f"Abl{short}Slope", number(Decimal(r["slope_coverage_pct"]) / 100, "%")),
        ]
        if short == "TightFull":
            cells = [rf"\textbf{{{c}}}" for c in cells]
        ab_rows.append(cells)

    ab_rows += [r"\midrule", r"\multicolumn{9}{@{}l}{\textit{Adaptive Huber-gated Kalman check (5-scenario Medium comparison, excl.\ Mixed)}} \\"]
    for variant, short in (("Witness-Sched", "RkWitness"), ("Spatial-Kalman-Active", "RkKalman"), ("Adaptive-Kalman-Robust", "RkRobust")):
        r = rk[variant, "pooled"]
        cells = [
            variant,
            define(macros, f"{short}Single", number(r["single_recall"], "%")),
            define(macros, f"{short}Cohort", number(r["cohort_recall"], "%")),
            define(macros, f"{short}Corrupt", number(r["corrupt_recall"], "%")),
            define(macros, f"{short}Pooled", number(r["pooled_recall"], "%")),
            define(macros, f"{short}CleanFF", number(r["clean_false_fault"], "%")),
            define(macros, f"{short}Risk", number(r["clean_session_risk"], "%")),
            define(macros, f"{short}Delay", number(r["censored_latency_min"], ".2f")),
            r"\textemdash" if short != "RkWitness" else "100.00",
        ]
        if short == "RkWitness":
            cells = [rf"\textbf{{{c}}}" for c in cells]
        ab_rows.append(cells)

    ab_rows += [r"\midrule", r"\multicolumn{9}{@{}l}{\textit{Post-hoc diagnostic bet-spacing sensitivity (Medium, Clean/Single/Cohort/Ramp)}} \\"]
    for ms, sec, tag in (("45000", "45", "FortyFive"), ("90000", "90", "Ninety"), ("120000", "120", "OneTwenty"), ("180000", "180", "OneEighty")):
        r = bet[(ms,)]
        cells = [
            rf"Witness-Sched ($\Delta_{{\mathrm{{bet}}}}={sec}$~s)",
            define(macros, f"Bet{tag}Single", number(r["single_recall"], "%")),
            define(macros, f"Bet{tag}Cohort", number(r["cohort_recall"], "%")),
            r"\textemdash",
            define(macros, f"Bet{tag}Pooled", number(r["pooled_single_cohort_recall"], "%")),
            define(macros, f"Bet{tag}CleanFF", number(r["clean_false_fault"], "%")),
            define(macros, f"Bet{tag}Risk", number(r["clean_session_risk"], "%")),
            define(macros, f"Bet{tag}Delay", number(r["cohort_censored_latency_min"], ".2f")),
            define(macros, f"Bet{tag}Grants", count(r["grants_sent"])),
        ]
        ab_rows.append(cells)

    ablation_tbl = table(
        "AblationTable", "tab:ablation",
        "Component Ablations, Adaptive Kalman Check, and Post-Hoc Bet-Spacing Sensitivity (Held-Out)",
        ("Variant / configuration", "Single", "Cohort", "Corrupt", "Pooled", "Clean FF", "Clean risk", "Delay", "Slope / Grants"),
        ab_rows,
        r"Rates are percentages; Delay is deadline-censored latency (min; cohort delay in the $\Delta_{\mathrm{bet}}$ block). "
        r"Pooled recall averages over all 6 scenarios in the ablation and Tight blocks, 5 scenarios (excluding Mixed) in the Adaptive Kalman block, and Single+Cohort in the 4-scenario $\Delta_{\mathrm{bet}}$ block. "
        r"The rightmost column reports macro slope-transport coverage (\%) for ablations and total sent grants for $\Delta_{\mathrm{bet}}$. "
        r"Adaptive-Kalman-Robust adds a $2.5\sigma$ Huber gate, $0.98$/10-min forgetting factor, and prefix-fitted threshold. "
        r"All \ExtAuditedRuns{} extension replays passed equal-cap ledger auditing with 0 violations.",
    )

    # Table V: Multi-Fault Taxonomy & Critical-Amplitude Sweep
    mf_policies = (
        ("Witness-Sched", "Witness"),
        ("Passive-Witness", "Passive"),
        ("Whittle-AoI", "Whittle"),
        ("Spatial-Kalman-Active", "Kalman"),
        ("Adaptive-Conformal-AgeBlind", "Aci"),
        ("Dynamic-PCA", "Pca"),
    )
    mf_rows = []
    for pol, short in mf_policies:
        step = mf["step_bias_3500", pol]
        d20 = mf["drift_2000_subcrit", pol]
        d25 = mf["drift_2500_boundary", pol]
        d30 = mf["drift_3000_moderate", pol]
        spk = mf["intermittent_spike_5000", pol]
        stk = mf["stuck_at_ramp", pol]
        cells = [
            pol,
            define(macros, f"Mf{short}Step", number(step["timely_fault_recall"], "%")),
            define(macros, f"Mf{short}StepDelay", number(step["censored_latency_min"], ".2f")),
            define(macros, f"Mf{short}DriftTwoFive", number(d25["timely_fault_recall"], "%")),
            define(macros, f"Mf{short}DriftThree", number(d30["timely_fault_recall"], "%")),
            define(macros, f"Mf{short}SubCrit", number(d20["target_fault_session_rate"], "%")),
            define(macros, f"Mf{short}SpikeRisk", number(spk["target_fault_session_rate"], "%")),
            define(macros, f"Mf{short}StuckSess", number(stk["target_fault_session_rate"], "%")),
        ]
        if short == "Witness":
            cells = [rf"\textbf{{{c}}}" for c in cells]
        mf_rows.append(cells)

    multifault_tbl = table(
        "MultiFaultTable", "tab:multifault",
        "Multi-Fault Taxonomy, Critical-Amplitude Sweep, and Transient-Spike Immunity (Held-Out Medium)",
        ("Policy", r"Step $\pm 3.5^\circ$C", "Step delay", r"Drift $\pm 2.5^\circ$C", r"Drift $\pm 3.0^\circ$C",
         r"Sub-$\delta$ ($2.0^\circ$C, sess.)", r"Spike false latch $\downarrow$", "Stuck session"),
        mf_rows,
        r"Rates are percentages (192 runs/scenario); Step delay is deadline-censored latency (min). "
        r"Step $\pm 3.5^\circ$C and Drift $\pm 2.5/\pm 3.0^\circ$C report timely 15-min recall from material onset ($\delta{=}2.5^\circ$C); "
        r"Sub-$\delta$ ($2.0^\circ$C, sess.) never crosses $\delta$ (no onset clock) and reports full-session target latch rate (measuring sub-threshold restraint vs.\ over-alarming). "
        r"Spike false latch counts healthy targets falsely latched across three isolated $\pm 5.0^\circ$C single-sample glitches (lower is better). "
        r"All six policies scored 0.00\% timely 15-min recall on silent stuck-at ramps because $\Delta y{=}0$ never triggers node-local uplinks; "
        r"the last column reports full-session stuck detection.",
    )

    # Table VI: Second Independent Outdoor Dataset (EPFL SensorScope Grand-St-Bernard)
    ss_manifest = json.loads((RESULTS / "sensorscope/manifest.json").read_text())
    for name, expected in ss_manifest["output_sha256"].items():
        if sha256((RESULTS / "sensorscope" / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"SensorScope checksum mismatch for {name}")
    ss_alp_manifest = json.loads((RESULTS / "sensorscope/alpine_delta_manifest.json").read_text())
    for name, expected in ss_alp_manifest["output_sha256"].items():
        if sha256((RESULTS / "sensorscope" / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"SensorScope Alpine-delta checksum mismatch for {name}")
    if ss_alp_manifest["gain_status"] != "qualified" or ss_alp_manifest["equal_cap_audit"]["budget_violations"] != 0:
        raise ValueError("SensorScope Alpine-delta gate or audit did not pass")
    ss_alp_cal = json.loads((RESULTS / "sensorscope/alpine_delta_calibration.json").read_text())
    ss_alp_sum = indexed(read_csv("sensorscope/alpine_delta_summary.csv"), "scenario", "policy")
    ss_alp_runs = read_csv("sensorscope/alpine_delta_runs.csv")
    ss_runs = read_csv("sensorscope/sensorscope_runs.csv")
    ss_sum = indexed(read_csv("sensorscope/sensorscope_summary.csv"), "scenario", "policy")
    define(macros, "SsRuns", count(ss_manifest["run_rows"]))
    define(macros, "SsAlpineRuns", count(ss_alp_manifest["run_rows"]))
    define(macros, "SsViolations", count(ss_manifest["equal_cap_audit"]["budget_violations"]))
    define(macros, "SsStations", count(len(ss_manifest["station_ids"])))
    define(macros, "SsRawStations", count(len(ss_manifest["station_ids"]) + len(ss_manifest["excluded_station_ids"])))
    define(macros, "SsExcludedCount", count(len(ss_manifest["excluded_station_ids"])))
    ws_ss = [r for r in ss_runs if r["policy"] == "Witness-Sched"]
    ss_out_share = sum(int(r["outside_slope_samples"]) for r in ws_ss) / sum(int(r["witness_samples"]) for r in ws_ss)
    define(macros, "SsOutsideShare", f"{100 * ss_out_share:.2f}")
    ws_alp = [r for r in ss_alp_runs if r["policy"] == "Witness-Sched (Alpine-\u03b4)"]
    ss_alp_out_share = sum(int(r["outside_slope_samples"]) for r in ws_alp) / sum(int(r["witness_samples"]) for r in ws_alp)
    define(macros, "SsAlpineOutsideShare", f"{100 * ss_alp_out_share:.2f}")
    alp_u2 = Fraction(ss_alp_cal["null_bets"]["u2"])
    define(macros, "SsAlpineUtwo", f"{100 * float(alp_u2):.2f}")
    define(macros, "SsAlpineGainTwo", count(ss_alp_cal["gains_q16"][2]))
    ss_policies = (
        ("Witness-Sched", "Witness", "Witness-Sched (Indoor-$\\delta$)"),
        ("Passive-Witness", "Passive", "Passive-Witness"),
        ("Whittle-AoI", "Whittle", "Whittle-AoI"),
        ("Correlated-AoI", "Correlated", "Correlated-AoI"),
        ("Spatial-Kalman-Active", "Kalman", "Spatial-Kalman-Active"),
        ("Dynamic-PCA", "Pca", "Dynamic-PCA"),
        ("Adaptive-Conformal-AgeBlind", "Aci", "Adaptive-Conformal-AgeBlind"),
    )
    ss_rows = [r"\multicolumn{9}{@{}l}{\textit{Zero-shot transfer with indoor $\delta{=}2.5^\circ$C bounds (self-flagged 3-hit diagnostic gains)}} \\"]
    for pol, short, label in ss_policies:
        s1 = ss_sum["single_drift", pol]
        sc = ss_sum["cohort_multi_drift", pol]
        sm = ss_sum["drift_plus_event", pol]
        sr = ss_sum["corrupted_ref_stress", pol]
        cl = ss_sum["clean_background", pol]
        rm = ss_sum["common_env_ramp", pol]
        cells = [
            label,
            define(macros, f"Ss{short}Single", number(s1["timely_fault_recall"], "%")),
            define(macros, f"Ss{short}Cohort", number(sc["timely_fault_recall"], "%")),
            define(macros, f"Ss{short}Mixed", number(sm["timely_fault_recall"], "%")),
            define(macros, f"Ss{short}Corrupt", number(sr["timely_fault_recall"], "%")),
            define(macros, f"Ss{short}CleanFF", number(cl["false_fault_rate"], "%")),
            define(macros, f"Ss{short}RampFF", number(rm["event_false_fault_rate"], "%")),
            define(macros, f"Ss{short}RampE", number(rm["physical_event_recall"], "%")),
            define(macros, f"Ss{short}Risk", number(cl["first_latch_session_risk"], "%")),
        ]
        if short == "Witness":
            cells = [rf"\textbf{{{c}}}" for c in cells]
        ss_rows.append(cells)

    ss_rows += [r"\midrule", r"\multicolumn{9}{@{}l}{\textit{Prefix-calibrated alpine materiality ($\delta{=}3.5^\circ$C; qualified 2-hit Ville gate, identical 2.5$^\circ$C onset scoring)}} \\"]
    for pol, short, label in (
        ("Witness-Sched (Alpine-\u03b4)", "AlpineWitness", r"Witness-Sched (Alpine-$\delta$)"),
        ("Passive-Witness (Alpine-\u03b4)", "AlpinePassive", r"Passive-Witness (Alpine-$\delta$)"),
    ):
        s1 = ss_alp_sum["single_drift", pol]
        sc = ss_alp_sum["cohort_multi_drift", pol]
        sm = ss_alp_sum["drift_plus_event", pol]
        sr = ss_alp_sum["corrupted_ref_stress", pol]
        cl = ss_alp_sum["clean_background", pol]
        rm = ss_alp_sum["common_env_ramp", pol]
        cells = [
            label,
            define(macros, f"Ss{short}Single", number(s1["timely_fault_recall"], "%")),
            define(macros, f"Ss{short}Cohort", number(sc["timely_fault_recall"], "%")),
            define(macros, f"Ss{short}Mixed", number(sm["timely_fault_recall"], "%")),
            define(macros, f"Ss{short}Corrupt", number(sr["timely_fault_recall"], "%")),
            define(macros, f"Ss{short}CleanFF", number(cl["false_fault_rate"], "%")),
            define(macros, f"Ss{short}RampFF", number(rm["event_false_fault_rate"], "%")),
            define(macros, f"Ss{short}RampE", number(rm["physical_event_recall"], "%")),
            define(macros, f"Ss{short}Risk", number(cl["first_latch_session_risk"], "%")),
        ]
        if short == "AlpineWitness":
            cells = [rf"\textbf{{{c}}}" for c in cells]
        ss_rows.append(cells)

    ss_rows.append(r"\midrule")
    s1 = ss_sum["single_drift", "Oracle-Dense-Ref"]
    sc = ss_sum["cohort_multi_drift", "Oracle-Dense-Ref"]
    sm = ss_sum["drift_plus_event", "Oracle-Dense-Ref"]
    sr = ss_sum["corrupted_ref_stress", "Oracle-Dense-Ref"]
    cl = ss_sum["clean_background", "Oracle-Dense-Ref"]
    rm = ss_sum["common_env_ramp", "Oracle-Dense-Ref"]
    ss_rows.append([
        "Oracle-Dense-Ref (uncapped)",
        define(macros, "SsDenseSingle", number(s1["timely_fault_recall"], "%")),
        define(macros, "SsDenseCohort", number(sc["timely_fault_recall"], "%")),
        define(macros, "SsDenseMixed", number(sm["timely_fault_recall"], "%")),
        define(macros, "SsDenseCorrupt", number(sr["timely_fault_recall"], "%")),
        define(macros, "SsDenseCleanFF", number(cl["false_fault_rate"], "%")),
        define(macros, "SsDenseRampFF", number(rm["event_false_fault_rate"], "%")),
        define(macros, "SsDenseRampE", number(rm["physical_event_recall"], "%")),
        define(macros, "SsDenseRisk", number(cl["first_latch_session_risk"], "%")),
    ])

    for scen, tag in (("single_drift", "Single"), ("cohort_multi_drift", "Cohort"),
                      ("drift_plus_event", "Mixed"), ("corrupted_ref_stress", "Corrupt")):
        alp_val = Decimal(ss_alp_sum[scen, "Witness-Sched (Alpine-\u03b4)"]["timely_fault_recall"])
        ind_val = Decimal(ss_sum[scen, "Witness-Sched"]["timely_fault_recall"])
        pas_val = Decimal(ss_alp_sum[scen, "Passive-Witness (Alpine-\u03b4)"]["timely_fault_recall"])
        define(macros, f"SsAlpineDelta{tag}", f"{(alp_val - ind_val) * 100:+.2f}")
        define(macros, f"SsAlpineActive{tag}", f"{(alp_val - pas_val) * 100:+.2f}")

    sensorscope_tbl = table(
        "SensorScopeTable", "tab:sensorscope",
        r"Second Independent Dataset: EPFL SensorScope Grand-St-Bernard Outdoor Alpine WSN (20 Stations, 12 TX / 5 min)",
        ("Policy", "Single", "Cohort", "Mixed", "Corrupt", "Clean FF", "Ramp FF", "Ramp E", "Clean risk"),
        ss_rows,
        r"Eight unseen alpine days (Sep.~29--Oct.~6, 2007; \SsRuns{} zero-shot + \SsAlpineRuns{} Alpine-$\delta$ runs, 0 budget violations) after prefix-only commissioning on Sep.~26--28 "
        r"(automatically excluding \SsExcludedCount{} broken stations). Under indoor $2.5^\circ$C caps, the Ville gate self-flags 3-hit diagnostic gains while outside-footprint fallback covers \SsOutsideShare{}\% of reports. "
        r"Matching prefix materiality to alpine swings ($\delta{=}3.5^\circ$C; $u_2{=}\SsAlpineUtwo{}\%$, qualified 2-hit $g_2{=}\SsAlpineGainTwo{}$) lifts recall by \SsAlpineDeltaSingle{} to \SsAlpineDeltaCorrupt{}~pp while further cutting clean risk to \SsAlpineWitnessRisk{}\%.",
    )
    return [ablation_tbl, multifault_tbl, sensorscope_tbl]


def main():
    if subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip() != "dev/tais-v2":
        raise SystemExit("Build the witness paper on dev/tais-v2")
    manifest = json.loads((RESULTS / "benchmark/manifest.json").read_text())
    calibration = json.loads((RESULTS / "feasibility/phase3_calibration.json").read_text())
    esp32 = json.loads((RESULTS / "extensions/esp32s3_profile.json").read_text())
    inputs = ("summary.csv", "paired_effects.csv", "budget_frontier.csv",
              "blind_confirmatory.csv", "runs.csv")
    for relative in [*(f"benchmark/{name}" for name in inputs), *(f"figures/{name}" for name in FIGURES)]:
        if sha256((RESULTS / relative).read_bytes()).hexdigest() != manifest["artifact_sha256"][relative]:
            raise ValueError(f"Checksum mismatch for {relative}")
    if (manifest["prefix_dates"] != calibration["prefix_dates"]
            or manifest["phase3_calibration_sha256"] != calibration["sha256"]
            or manifest["frozen_model_sha256"] != calibration["frozen_model_sha256"]):
        raise ValueError("Manifest and frozen calibration disagree")
    summary = indexed(read_csv("benchmark/summary.csv"), "split", "budget", "scenario", "policy")
    outage = indexed(read_csv("benchmark/blind_confirmatory.csv"), "split", "budget", "scenario", "policy")
    if outage != {key: row for key, row in summary.items() if key[0] == "blind_confirmatory"}:
        raise ValueError("Outage CSV disagrees with split summary")
    frontier = indexed(read_csv("benchmark/budget_frontier.csv"), "split", "budget", "policy")
    pairs = indexed(read_csv("benchmark/paired_effects.csv"), "split", "budget", "scenario", "baseline", "metric")
    macros = {}
    if list(POLICIES) != manifest["policies"] or set(SCENARIOS) != set(manifest["scenarios"]):
        raise ValueError("Publication labels do not match archived policies/scenarios")
    protocol_macros(macros, manifest, calibration)
    replay_diagnostics(macros, manifest, summary, frontier, pairs)
    tables = [
        headline_table(macros, summary, frontier, "held_out"),
        frontier_table(macros, frontier, [cap["name"] for cap in manifest["budgets"]]),
        paired_table(macros, pairs),
        headline_table(macros, outage, frontier, "blind_confirmatory"),
        gate_table(macros, manifest["audit"], esp32),
        *extension_tables(macros),
    ]
    definitions = [rf"\newcommand{{\{key}}}{{{val}}}" for key, val in sorted(macros.items())]
    (PAPER / "generated_metrics.tex").write_text(
        "\n\n".join(["% Generated by scripts/build_v2_paper_tables.py. Do not edit by hand.",
                     "\n".join(definitions), *tables]) + "\n", encoding="utf-8",
    )
    (PAPER / "figures").mkdir(exist_ok=True)
    for name in FIGURES:
        copyfile(RESULTS / "figures" / name, PAPER / "figures" / name)
    print(f"Generated {len(macros)} macros and {len(tables)} tables and copied {len(FIGURES)} figures.")


if __name__ == "__main__":
    main()
