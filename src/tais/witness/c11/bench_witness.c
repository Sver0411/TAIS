#include "witness.h"

#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

static void print_sample(tais_witness_sample_t sample)
{
    printf(" %" PRIu64 " %" PRId32, sample.time_ms, sample.value_mC);
}

static void print_node(const tais_witness_node_t *node)
{
    printf(" %" PRIu32 " %" PRIu64, node->raw_ms, node->now_ms);
    for (size_t i = 0; i < TAIS_WITNESS_RESOURCES; ++i) {
        printf(" %" PRIu64, node->credit[i]);
    }
    printf(" %u %" PRIu64 " %u %" PRId32 " %" PRIu32 " %" PRIu32
           " %" PRIu32 " %" PRIu64 " %" PRIu64 " %d %u %u",
           (unsigned)node->sampled, node->last_sample_ms, (unsigned)node->has_candidate_base,
           node->candidate_base_mC, node->dropped, node->last_grant_id, node->last_tx_id,
           node->grant_until_ms, node->ack_until_ms, node->awaiting,
           (unsigned)node->grant_ready, (unsigned)node->queue_count);
    if (node->grant_ready) {
        print_sample(node->grant_sample);
    }
    for (size_t i = 0; i < node->queue_count; ++i) {
        print_sample(node->queue[i]);
    }
    putchar('\n');
}

static bool arithmetic(char command)
{
    uint32_t a, b, c, d, e;
    tais_witness_envelope_t env;
    if (command == 'R') {
        if (scanf("%" SCNu32 "%" SCNu32 "%" SCNu32 "%" SCNu32, &a, &b, &c, &d) != 4) {
            return false;
        }
        printf("%" PRIu32 "\n", tais_witness_audit_upper_q16(a, b, c, d));
        return true;
    }
    if (scanf("%" SCNu32 "%" SCNu32, &env.lambda_q16_mC_per_cm, &env.nu_q16_mC_per_ms) != 2) {
        return false;
    }
    if (command == 'E') {
        if (scanf("%" SCNu32 "%" SCNu32 "%" SCNu32 "%" SCNu32 "%" SCNu32,
                  &a, &b, &c, &d, &e) != 5) {
            return false;
        }
        printf("%d\n", tais_witness_is_eligible(env, a, b, c, d, e));
        return true;
    }
    tais_witness_anchor_t anchors[8];
    tais_witness_quorum_anchor_t quorum[8];
    tais_witness_interval_t normal;
    int32_t value_mC;
    uint64_t sample_ms, decision_ms;
    if (scanf("%" SCNd32 "%" SCNu32 "%" SCNu32 "%" SCNu64 "%" SCNu64
              "%" SCNu32 "%" SCNd64 "%" SCNd64 "%" SCNu32, &value_mC, &a, &b,
              &sample_ms, &decision_ms, &c, &normal.low_mC, &normal.high_mC, &d) != 9 || d > 8) {
        return false;
    }
    uint32_t f = 0;
    if (command == 'Q' && scanf("%" SCNu32, &f) != 1) {
        return false;
    }
    for (size_t i = 0; i < d; ++i) {
        tais_witness_anchor_t *anchor = &anchors[i];
        if (scanf("%" SCNd32 "%" SCNu32 "%" SCNu32 "%" SCNu64 "%" SCNu64,
                  &anchor->value_mC, &anchor->error_mC, &anchor->distance_cm,
                  &anchor->sample_ms, &anchor->received_ms) != 5) {
            return false;
        }
        if (command == 'Q') {
            uint32_t calibrated;
            quorum[i].sample = *anchor;
            if (scanf("%" SCNu32 "%" SCNu32, &calibrated, &quorum[i].spatial_bound_mC) != 2) {
                return false;
            }
            quorum[i].calibrated = calibrated != 0;
        }
    }
    const tais_witness_interval_t *range = c ? &normal : NULL;
    tais_witness_eval_t eval =
        command == 'Q' ? tais_witness_quorum_eval(env, value_mC, a, b, sample_ms, decision_ms,
                                                 quorum, d, f, range) :
                         tais_witness_interval_eval(env, value_mC, a, b, sample_ms, decision_ms,
                                                    anchors, d, range);
    printf("%d %d %d", eval.certificate, eval.has_intervals, eval.physical_excursion);
    if (eval.has_intervals) {
        printf(" %" PRId64 " %" PRId64 " %" PRId64 " %" PRId64,
               eval.field.low_mC, eval.field.high_mC, eval.fault.low_mC, eval.fault.high_mC);
    }
    putchar('\n');
    return true;
}

static int replay(void)
{
    tais_witness_node_t node = {0};
    char command;
    while (scanf(" %c", &command) == 1) {
        if (command == 'E' || command == 'I' || command == 'Q' || command == 'R') {
            if (!arithmetic(command)) {
                return 2;
            }
            continue;
        }
        uint32_t raw_ms, a, b, c;
        int32_t value_mC;
        int accepted = 1;
        tais_witness_tx_t tx = {0};
        tais_witness_config_t config;
        if (scanf("%" SCNu32, &raw_ms) != 1) {
            return 2;
        }
        switch (command) {
        case 'N':
            for (size_t i = 0; i < TAIS_WITNESS_RESOURCES; ++i) {
                if (scanf("%" SCNu32 "%" SCNu32, &config.burst[i], &config.per_second[i]) != 2) {
                    return 2;
                }
            }
            if (scanf("%" SCNu32 "%" SCNu32 "%" SCNu32, &config.min_sample_ms,
                      &config.trigger_mC, &config.ack_timeout_ms) != 3) {
                return 2;
            }
            tais_witness_init(&node, config, raw_ms);
            break;
        case 'S':
            if (scanf("%" SCNd32, &value_mC) != 1) {
                return 2;
            }
            accepted = tais_witness_sample(&node, raw_ms, value_mC);
            break;
        case 'G':
            if (scanf("%" SCNu32 "%" SCNu32, &a, &b) != 2) {
                return 2;
            }
            accepted = tais_witness_grant(&node, raw_ms, a, b);
            break;
        case 'D':
            if (scanf("%" SCNu32 "%" SCNu32 "%" SCNu32, &a, &b, &c) != 3) {
                return 2;
            }
            accepted = tais_witness_admit(&node, raw_ms, (tais_witness_frame_t)a, b, c, &tx);
            break;
        case 'A':
            if (scanf("%" SCNu32, &a) != 1) {
                return 2;
            }
            accepted = tais_witness_ack(&node, raw_ms, a);
            break;
        case 'T':
            accepted = tais_witness_tick(&node, raw_ms);
            break;
        case 'P':
            accepted = tais_witness_ready(&node, raw_ms);
            break;
        case 'Z': /* Seed saturation boundaries without billions of transitions. */
            if (scanf("%" SCNu32 "%" SCNu64, &a, &node.now_ms) != 2) {
                return 2;
            }
            node.last_tx_id = raw_ms;
            node.dropped = a;
            break;
        default:
            return 2;
        }
        printf("%d %d", accepted, tx.kind);
        if (tx.kind != TAIS_NO_FRAME) {
            printf(" %" PRIu32 " %" PRIu32 " %" PRIu32 " %" PRIu32,
                   tx.id, tx.grant_id, tx.bytes, tx.airtime_us);
            print_sample(tx.sample);
        }
        print_node(&node);
    }
    return 0;
}

enum { BENCH_MOTES = EW_NO_PEER };

static void ew_snapshot(const ew_gateway_t *state, ew_eval_t result)
{
    printf("%d %d %d %u %d %" PRId32 " %" PRId32 " %d %u",
           result.certificate, result.physical_excursion, result.tier,
           (unsigned)result.sep_votes, result.bet, result.anchor_ms, result.slope_q16,
           result.local_bin, (unsigned)result.panel);
    printf(" %" PRId32 " %" PRId32 " %" PRIu32 " %" PRIu32 " %u %u",
           (int32_t)state->stamp_plus_one - 1,
           state->bet_plus_one ? (int32_t)state->bet_plus_one - 1 : -45000,
           state->suspect_opened_ms, state->capital_q16, (unsigned)state->funded_bets,
           (unsigned)state->suspect_peak_tier);
    for (size_t i = 0; i < 8; ++i) {
        const uint8_t *bytes = state->warmup[i];
        const int32_t value = (bytes[0] | (int32_t)bytes[1] << 8 | (int32_t)bytes[2] << 16)
                              - 0x80000;
        printf(" %" PRId32, state->warmup_mask & (1u << i) ? value : INT32_MIN);
    }
    printf(" %u", (unsigned)state->ring_count);
    for (size_t i = 0; i < state->ring_count; ++i) {
        const uint64_t bits = state->ring[i].lo | ((uint64_t)state->ring[i].hi << 32);
        printf(" %" PRIu32 " %" PRId32 " %" PRId32, state->ring[i].lo & 0xffffffu,
               (int32_t)((bits >> 24) & 0xfffffu) - 0x80000, (int32_t)(bits >> 44) - 0x80000);
    }
    putchar('\n');
}

static int ew_replay(void)
{
    ew_gateway_t states[BENCH_MOTES] = {0};
    ew_roster_t rosters[BENCH_MOTES];
    ew_config_t config;
    size_t state_count = 0;
    char command;
    while (scanf(" %c", &command) == 1) {
        if (command == 'I') {
            if (scanf("%zu", &state_count) != 1 || !state_count || state_count > BENCH_MOTES) {
                return 2;
            }
            memset(states, 0, sizeof(states));
            memset(rosters, 0xff, sizeof(rosters));
            for (size_t i = 0; i < EW_BIN_COUNT; ++i) {
                if (scanf("%" SCNu32 "%" SCNu32, &config.thresholds[i][0],
                          &config.thresholds[i][1]) != 2) {
                    return 2;
                }
            }
            if (scanf("%" SCNu32 "%" SCNu32 "%" SCNu32, &config.gains[0],
                      &config.gains[1], &config.gains[2]) != 3) {
                return 2;
            }
            continue;
        }
        uint8_t mote;
        if (scanf("%" SCNu8, &mote) != 1 || mote >= state_count) {
            return 2;
        }
        if (command == 'P') {
            for (size_t i = 0; i < EW_SEP_CAP; ++i) {
                if (scanf("%" SCNu8, &rosters[mote].sep[i]) != 1
                        || (rosters[mote].sep[i] != EW_NO_PEER && rosters[mote].sep[i] >= state_count)) {
                    return 2;
                }
            }
            for (size_t i = 0; i < EW_NEAR_CAP; ++i) {
                if (scanf("%" SCNu8 "%" SCNd16, &rosters[mote].near[i], &rosters[mote].mu[i]) != 2
                        || (rosters[mote].near[i] != EW_NO_PEER && rosters[mote].near[i] >= state_count)) {
                    return 2;
                }
            }
        } else if (command == 'W') {
            uint32_t stamp, now;
            int32_t value, normal;
            if (scanf("%" SCNu32 "%" SCNu32 "%" SCNd32 "%" SCNd32,
                      &stamp, &now, &value, &normal) != 4) {
                return 2;
            }
            const ew_eval_t result = ew_evaluate(states, state_count, &rosters[mote], &config,
                                                mote, stamp, now, value, normal);
            ew_snapshot(&states[mote], result);
        } else {
            return 2;
        }
    }
    return 0;
}

static int ew_gains(void)
{
    uint32_t n, k1, k2;
    while (scanf("%" SCNu32 "%" SCNu32 "%" SCNu32, &n, &k1, &k2) == 3) {
        uint32_t gains[3] = {0};
        const bool qualified = ew_propose_gains(n, k1, k2, gains);
        printf("%" PRIu32 " %" PRIu32 " %" PRIu32 " %d\n",
               gains[0], gains[1], gains[2], qualified);
    }
    return feof(stdin) ? 0 : 2;
}

static int ew_thresholds(void)
{
    uint32_t q975[EW_BIN_COUNT], q99[EW_BIN_COUNT], thresholds[EW_BIN_COUNT][2];
    while (scanf("%" SCNu32, &q975[0]) == 1) {
        for (size_t i = 0; i < EW_BIN_COUNT; ++i) {
            if ((i && scanf("%" SCNu32, &q975[i]) != 1) || scanf("%" SCNu32, &q99[i]) != 1) {
                return 2;
            }
        }
        ew_freeze_thresholds(q975, q99, thresholds);
        for (size_t i = 0; i < EW_BIN_COUNT; ++i) {
            printf("%" PRIu32 " %" PRIu32 "%c", thresholds[i][0], thresholds[i][1],
                   i + 1 == EW_BIN_COUNT ? '\n' : ' ');
        }
    }
    return feof(stdin) ? 0 : 2;
}

int main(int argc, char **argv)
{
    if (argc == 2 && strcmp(argv[1], "--replay") == 0) {
        return replay();
    }
    if (argc == 2 && strcmp(argv[1], "--ew-replay") == 0) {
        return ew_replay();
    }
    if (argc == 2 && strcmp(argv[1], "--ew-gains") == 0) {
        return ew_gains();
    }
    if (argc == 2 && strcmp(argv[1], "--ew-thresholds") == 0) {
        return ew_thresholds();
    }
    if (argc != 1) {
        return 2;
    }
    tais_witness_config_t config = {{2, 64, 4000}, {1000, 32000, 2000000}, 1, 1, 2};
    tais_witness_node_t node;
    tais_witness_init(&node, config, 0);
    const uint32_t iterations = 1000000;
    clock_t start = clock();
    uint32_t sent = 0;
    for (uint32_t t = 1; t <= iterations; ++t) {
        tais_witness_tx_t tx;
        tais_witness_sample(&node, t, (int32_t)(t & 1));
        if (tais_witness_admit(&node, t, TAIS_CANDIDATE, 32, 2000, &tx)) {
            sent += tais_witness_ack(&node, t, tx.id);
        }
    }
    printf("sizeof_node_bytes=%zu iterations=%" PRIu32 " acked=%" PRIu32 " cpu_ticks=%jd\n",
           sizeof(node), iterations, sent, (intmax_t)(clock() - start));
    ew_gateway_t states[8] = {0};
    ew_config_t config_ew;
    const uint32_t empty[EW_BIN_COUNT] = {0};
    ew_freeze_thresholds(empty, empty, config_ew.thresholds);
    if (!ew_propose_gains(100000, 1200, 450, config_ew.gains)) {
        return 1;
    }
    ew_roster_t roster = {.near = {0, 1, 2, 3, 4, 5, 6, EW_NO_PEER, EW_NO_PEER},
                          .sep = {0, 1, 2, 3, 4, 5, 6}};
    const uint32_t visits = 8 * 480;
    uint32_t healthy = 0;
    start = clock();
    for (uint32_t t = 0; t < 480; ++t) {
        for (uint8_t i = 0; i < 8; ++i) {
            roster.sep[i < 7 ? i : 0] = 7;
            roster.near[i < 7 ? i : 0] = 7;
            if (i == 7) {
                roster.sep[0] = roster.near[0] = 0;
            }
            const ew_eval_t e = ew_evaluate(states, 8, &roster, &config_ew, i,
                                            30000 * t, 30000 * t, 20000 + i, 20000 + i);
            healthy += e.certificate == TAIS_HEALTHY;
            if (i < 7) {
                roster.sep[i] = roster.near[i] = i;
            }
        }
    }
    printf("sizeof_gateway_bytes=%zu sizeof_roster_bytes=%zu sizeof_total_bytes=%zu "
           "sizeof_shared_config_bytes=%zu ew_visits=%" PRIu32 " ew_healthy=%" PRIu32
           " ew_cpu_ticks=%jd\n",
           sizeof(ew_gateway_t), sizeof(ew_roster_t),
           sizeof(tais_witness_node_t) + sizeof(ew_gateway_t) + sizeof(ew_roster_t),
           sizeof(ew_config_t), visits, healthy, (intmax_t)(clock() - start));
    return sent == iterations && healthy == 8 * (480 - 120) ? 0 : 1;
}
