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


def gate_table(macros, audit):
    gates = [read_csv(f"gates/gate_t{i}.csv") for i in range(1, 5)]
    summary = audit["theorem_gates"]
    rows = []
    for i, (key, scope) in enumerate((
        ("T1", "Map, medians, and boundary cases"),
        ("T2", "Conditional gain and funding arithmetic"),
        ("T3", "Causality and ledger fixtures"),
        ("T4", "Integer transition and arithmetic parity"),
    )):
        gate = gates[i]
        checks = sum(int(row.get("checks") or 0) for row in gate)
        passed = all(row["pass"] == "True" for row in gate)
        windows = sum(int(row.get("charged_windows") or 0) for row in gate)
        recorded = summary[key]
        if (checks, windows, passed) != (recorded["checks"], recorded["budget_windows"], recorded["pass"]):
            raise ValueError(f"Manifest disagrees with {key}")
        checks_tex = define(macros, "Gate" + ("One", "Two", "Three", "Four")[i], count(checks))
        rows.append((key + " " + scope, checks_tex, "Pass" if passed else "Fail"))
    define(macros, "GateThreeWindows", count(summary["T3"]["budget_windows"]))
    define(macros, "GateFourWindows", count(summary["T4"]["budget_windows"]))
    trace = indexed(gates[3], "case")
    define(macros, "DecoderParityRows", count(trace["phase3_ubsan_transition_parity",]["checks"]))
    resources = trace["strict_c11_bench_nm",]
    stack, panel = host_stack()
    define(macros, "PanelStack", count(panel))
    rows += [r"\midrule"]
    for label, name, value, unit in (
        ("Sender state per mote", "SenderBytes", resources["sizeof_node_bytes"], "B"),
        ("Gateway decoder state per mote", "GatewayBytes", resources["sizeof_gateway_bytes"], "B"),
        ("Roster per mote", "RosterBytes", resources["sizeof_roster_bytes"], "B"),
        ("Persistent kernel state per mote", "PersistentBytes", resources["sizeof_total_bytes"], "B"),
        ("Shared configuration", "SharedBytes", resources["sizeof_shared_config_bytes"], "B"),
        (r"Host \texttt{ew\_evaluate} stack frame", "HostStack", stack, "B"),
        ("Named heap allocator symbols", "HeapSymbols", resources["heap_symbols"], "symbols"),
    ):
        rows.append((label, define(macros, name, count(value)), unit))
    return table(
        "GatesTable", "tab:gates", "C11 Kernel Resources and T1--T4 Verification Gates",
        ("Check or resource", "Count", "Status/unit"), rows,
        r"T3 includes \GateThreeWindows{} charged fixture windows. T4 includes "
        r"\DecoderParityRows{} decoder transitions. Host stack is the individual "
        r"optimized function frame. Persistent state is the sum of the three per-mote rows.",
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


def main():
    if subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip() != "dev/tais-v2":
        raise SystemExit("Build the witness paper on dev/tais-v2")
    manifest = json.loads((RESULTS / "benchmark/manifest.json").read_text())
    calibration = json.loads((RESULTS / "feasibility/phase3_calibration.json").read_text())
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
        gate_table(macros, manifest["audit"]),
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
