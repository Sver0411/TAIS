#ifndef TAIS_WITNESS_H
#define TAIS_WITNESS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define TAIS_WITNESS_Q16 UINT32_C(65536)
#define TAIS_WITNESS_QUEUE_CAPACITY 4u
#define TAIS_WITNESS_RESOURCES 3u
#define TAIS_WITNESS_MAX_QUORUM_ANCHORS 7u

enum { TAIS_ATTEMPTS, TAIS_BYTES, TAIS_AIRTIME_US };

typedef struct {
    uint32_t lambda_q16_mC_per_cm, nu_q16_mC_per_ms;
} tais_witness_envelope_t;

typedef struct {
    int32_t value_mC;
    uint32_t error_mC, distance_cm;
    uint64_t sample_ms, received_ms;
} tais_witness_anchor_t;

typedef struct {
    tais_witness_anchor_t sample;
    uint32_t spatial_bound_mC;
    bool calibrated;
} tais_witness_quorum_anchor_t;

typedef enum {
    TAIS_UNRESOLVED, TAIS_HEALTHY, TAIS_FAULT, TAIS_OUTSIDE_MODEL
} tais_witness_certificate_t;

typedef struct {
    int64_t low_mC, high_mC;
} tais_witness_interval_t;

typedef struct {
    tais_witness_certificate_t certificate;
    bool has_intervals, physical_excursion;
    tais_witness_interval_t field, fault;
} tais_witness_eval_t;

bool tais_witness_is_eligible(tais_witness_envelope_t envelope, uint32_t distance_cm,
                              uint32_t lag_ms, uint32_t target_error_mC,
                              uint32_t anchor_error_mC, uint32_t delta_mC);

/* Raw clocks must already be extended. Anchors more than UINT32_MAX ms
 * from the target are outside the supported horizon and are ignored. */
tais_witness_eval_t tais_witness_interval_eval(
    tais_witness_envelope_t envelope, int32_t value_mC, uint32_t error_mC,
    uint32_t delta_mC, uint64_t sample_ms, uint64_t decision_ms,
    const tais_witness_anchor_t *anchors, size_t count,
    const tais_witness_interval_t *normal);

/* The caller selects at most MAX_QUORUM_ANCHORS distinct peer identities.
 * Invalid clocks are ignored. f=0 uses the Phase 1 hypothesis rule.
 * With f>0, a FAULT requires the hull to certify the full signed margin. */
tais_witness_eval_t tais_witness_quorum_eval(
    tais_witness_envelope_t envelope, int32_t value_mC, uint32_t error_mC,
    uint32_t delta_mC, uint64_t sample_ms, uint64_t decision_ms,
    const tais_witness_quorum_anchor_t *anchors, size_t count, size_t f,
    const tais_witness_interval_t *normal);

/* alpha_bits and audit_bits are in [0, 32] and [0, 31], respectively. */
uint32_t tais_witness_audit_upper_q16(uint32_t n, uint32_t pessimistic_errors,
                                      uint32_t audit_bits, uint32_t alpha_bits);

typedef struct {
    uint32_t burst[TAIS_WITNESS_RESOURCES], per_second[TAIS_WITNESS_RESOURCES];
    uint32_t min_sample_ms, trigger_mC, ack_timeout_ms;
} tais_witness_config_t;

typedef struct {
    uint64_t time_ms;
    int32_t value_mC;
} tais_witness_sample_t;

typedef enum { TAIS_NO_FRAME, TAIS_CANDIDATE, TAIS_WITNESS_RESPONSE } tais_witness_frame_t;

typedef struct {
    tais_witness_sample_t sample;
    uint32_t id, grant_id, bytes, airtime_us;
    tais_witness_frame_t kind;
} tais_witness_tx_t;

typedef struct {
    tais_witness_config_t config;
    uint64_t credit[TAIS_WITNESS_RESOURCES];
    uint64_t now_ms, last_sample_ms, grant_until_ms, ack_until_ms;
    tais_witness_sample_t queue[TAIS_WITNESS_QUEUE_CAPACITY], grant_sample;
    int32_t candidate_base_mC;
    uint32_t raw_ms, last_grant_id, last_tx_id, dropped;
    uint8_t queue_count;
    bool sampled, has_candidate_base, grant_ready;
    tais_witness_frame_t awaiting;
} tais_witness_node_t;

/* Calls are serialized by the owner. A wrapping raw 32-bit clock advances
 * by at most INT32_MAX ms per call. IDs start at 1 and are never reused.
 * Grant and ACK deadlines are exclusive. A frame is charged and dequeued
 * once on admission; ACKs change delivery state only. */
void tais_witness_init(tais_witness_node_t *node, tais_witness_config_t config,
                       uint32_t raw_ms);
bool tais_witness_tick(tais_witness_node_t *node, uint32_t raw_ms);
bool tais_witness_sample(tais_witness_node_t *node, uint32_t raw_ms, int32_t value_mC);
/* Grant expiry is an absolute timestamp on the node raw clock. */
bool tais_witness_grant(tais_witness_node_t *node, uint32_t raw_ms,
                        uint32_t grant_id, uint32_t expires_raw_ms);
/* Costs are the complete serialized frame selected for this attempt.
 * Use ready() to determine its kind, then admit with that expected kind. */
tais_witness_frame_t tais_witness_ready(tais_witness_node_t *node, uint32_t raw_ms);
bool tais_witness_admit(tais_witness_node_t *node, uint32_t raw_ms,
                        tais_witness_frame_t expected, uint32_t bytes,
                        uint32_t airtime_us, tais_witness_tx_t *tx);
bool tais_witness_ack(tais_witness_node_t *node, uint32_t raw_ms, uint32_t tx_id);

/* Phase 3. Session clocks fit in 24 bits (up to 4 h 39 min).
 * Sample and normal inputs are signed 20-bit integer mC. Mote indices are
 * 0..254; use EW_NO_PEER for unused roster slots and EW_NO_OFFSET for an
 * unavailable commissioned pair offset. Initialize the gateway array to zero.
 * The first four near peers and target define the excluded footprint.
 * Pass the full gateway array and its length (at most 255); all used roster
 * indices must be within that array.
 * Thresholds are positive, ordered weak then strong within each bin. */
#define EW_NO_PEER UINT8_MAX
#define EW_NO_OFFSET INT16_MIN
#define EW_SEP_CAP 7u
#define EW_NEAR_CAP 9u
#define EW_RING_CAP 8u
#define EW_BIN_COUNT 5u
#define EW_RISK_DENOM_H 24u
#define EW_MAX_FUNDED_BETS 24u
#define EW_FUND_Q16 (TAIS_WITNESS_Q16 / EW_MAX_FUNDED_BETS)
#define EW_ALARM_Q16 (EW_RISK_DENOM_H * TAIS_WITNESS_Q16)

typedef struct {
    int16_t mu[EW_NEAR_CAP];
    uint8_t sep[EW_SEP_CAP], near[EW_NEAR_CAP];
} ew_roster_t;

typedef struct {
    uint32_t lo, hi;
} ew_ring_sample_t;

typedef struct {
    ew_ring_sample_t ring[EW_RING_CAP];
    uint32_t stamp_plus_one, bet_plus_one, suspect_opened_ms, capital_q16;
    uint8_t warmup[8][3];
    uint8_t warmup_mask, ring_count, funded_bets, suspect_peak_tier;
} ew_gateway_t;

typedef struct {
    uint32_t thresholds[EW_BIN_COUNT][2];
    uint32_t gains[3];
} ew_config_t;

enum { EW_PANEL_NONE, EW_PANEL_STRICT, EW_PANEL_OUTSIDE };

typedef struct {
    tais_witness_certificate_t certificate;
    int32_t anchor_ms, slope_q16;
    int8_t tier, local_bin;
    uint8_t sep_votes, panel;
    bool physical_excursion, bet;
} ew_eval_t;

_Static_assert(sizeof(tais_witness_node_t) == 208, "sender ABI size");
_Static_assert(sizeof(tais_witness_node_t) + sizeof(ew_gateway_t) + sizeof(ew_roster_t)
               <= 352, "Phase 3 attributable state exceeds 352 B/mote");
_Static_assert(EW_MAX_FUNDED_BETS * EW_FUND_Q16 <= TAIS_WITNESS_Q16,
               "Funded reserve exceeds one unit of capital");

/* Compute the gain proposal from nested prefix counts and return qualification. */
bool ew_propose_gains(uint32_t n, uint32_t k1, uint32_t k2, uint32_t gains[3]);

/* Clamp the offline nearest-rank quantiles. Pass zero for an empty bin. */
void ew_freeze_thresholds(const uint32_t q975[EW_BIN_COUNT], const uint32_t q99[EW_BIN_COUNT],
                          uint32_t thresholds[EW_BIN_COUNT][2]);

ew_eval_t ew_evaluate(ew_gateway_t *states, size_t state_count, const ew_roster_t *roster,
                      const ew_config_t *config, uint8_t target,
                      uint32_t stamp, uint32_t now, int32_t value, int32_t normal);

#endif
