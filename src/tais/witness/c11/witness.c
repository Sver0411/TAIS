#include "witness.h"

static uint64_t ceil_div(uint64_t number, uint64_t denominator)
{
    return number / denominator + (number % denominator != 0);
}

static uint64_t radius_mC(tais_witness_envelope_t envelope, uint32_t distance_cm,
                          uint32_t lag_ms)
{
    uint64_t space = (uint64_t)envelope.lambda_q16_mC_per_cm * distance_cm;
    uint64_t time = (uint64_t)envelope.nu_q16_mC_per_ms * lag_ms;
    return space / TAIS_WITNESS_Q16 + time / TAIS_WITNESS_Q16 +
           ceil_div(space % TAIS_WITNESS_Q16 + time % TAIS_WITNESS_Q16,
                    TAIS_WITNESS_Q16);
}

bool tais_witness_is_eligible(tais_witness_envelope_t envelope, uint32_t distance_cm,
                              uint32_t lag_ms, uint32_t target_error_mC,
                              uint32_t anchor_error_mC, uint32_t delta_mC)
{
    return 2 * (radius_mC(envelope, distance_cm, lag_ms) + target_error_mC +
                anchor_error_mC) < delta_mC;
}

static bool anchor_bounds(tais_witness_envelope_t envelope, const tais_witness_anchor_t *anchor,
                          uint64_t sample_ms, uint64_t decision_ms, const uint32_t *spatial,
                          tais_witness_interval_t *bounds)
{
    uint64_t lag = sample_ms > anchor->sample_ms ? sample_ms - anchor->sample_ms :
                                                   anchor->sample_ms - sample_ms;
    if (anchor->sample_ms > anchor->received_ms || anchor->received_ms > decision_ms ||
        lag > UINT32_MAX) {
        return false;
    }
    uint64_t radius = spatial ? *spatial + ceil_div(envelope.nu_q16_mC_per_ms * lag, TAIS_WITNESS_Q16) :
                                radius_mC(envelope, anchor->distance_cm, (uint32_t)lag);
    int64_t spread = (int64_t)(radius + anchor->error_mC);
    *bounds = (tais_witness_interval_t){anchor->value_mC - spread, anchor->value_mC + spread};
    return true;
}

static tais_witness_eval_t evaluate_bounds(int32_t value, uint32_t error, uint32_t delta,
                                           int64_t low, int64_t high,
                                           const tais_witness_interval_t *normal,
                                           bool require_margin)
{
    tais_witness_eval_t result = {0};
    result.has_intervals = true;
    result.field = (tais_witness_interval_t){low, high};
    result.fault = (tais_witness_interval_t){value - high - error, value - low + error};
    bool healthy = result.fault.low_mC <= 0 && result.fault.high_mC >= 0;
    bool fault = result.fault.low_mC <= -(int64_t)delta || result.fault.high_mC >= delta;
    result.certificate = healthy ? (fault ? TAIS_UNRESOLVED : TAIS_HEALTHY) :
                                   (fault ? TAIS_FAULT : TAIS_OUTSIDE_MODEL);
    if (require_margin && result.certificate == TAIS_FAULT &&
        result.fault.low_mC < delta && result.fault.high_mC > -(int64_t)delta) {
        result.certificate = TAIS_UNRESOLVED;
    }
    result.physical_excursion = normal && (high < normal->low_mC || low > normal->high_mC);
    return result;
}

tais_witness_eval_t tais_witness_interval_eval(
    tais_witness_envelope_t envelope, int32_t value_mC, uint32_t error_mC,
    uint32_t delta_mC, uint64_t sample_ms, uint64_t decision_ms,
    const tais_witness_anchor_t *anchors, size_t count,
    const tais_witness_interval_t *normal)
{
    tais_witness_eval_t result = {0};
    if (sample_ms > decision_ms) {
        return result;
    }
    int64_t low = INT64_MIN, high = INT64_MAX;
    for (size_t i = 0; i < count; ++i) {
        tais_witness_interval_t bound;
        if (anchor_bounds(envelope, &anchors[i], sample_ms, decision_ms, NULL, &bound)) {
            low = bound.low_mC > low ? bound.low_mC : low;
            high = bound.high_mC < high ? bound.high_mC : high;
        }
    }
    if (low == INT64_MIN) {
        return result;
    }
    if (low > high) {
        result.certificate = TAIS_OUTSIDE_MODEL;
        return result;
    }
    return evaluate_bounds(value_mC, error_mC, delta_mC, low, high, normal, false);
}

static void sort_endpoints(int64_t *points, size_t n)
{
    int64_t scratch[2 * TAIS_WITNESS_MAX_QUORUM_ANCHORS];
    for (size_t width = 1; width < n; width *= 2) {
        for (size_t start = 0; start < n; start += 2 * width) {
            size_t mid = start + width < n ? start + width : n;
            size_t end = mid + width < n ? mid + width : n;
            size_t i = start, j = mid;
            for (size_t k = start; k < end; ++k) {
                scratch[k] = j == end || (i < mid && points[i] <= points[j]) ? points[i++] : points[j++];
            }
        }
        for (size_t k = 0; k < n; ++k) {
            points[k] = scratch[k];
        }
    }
}

tais_witness_eval_t tais_witness_quorum_eval(
    tais_witness_envelope_t envelope, int32_t value_mC, uint32_t error_mC,
    uint32_t delta_mC, uint64_t sample_ms, uint64_t decision_ms,
    const tais_witness_quorum_anchor_t *anchors, size_t count, size_t f,
    const tais_witness_interval_t *normal)
{
    tais_witness_eval_t result = {0};
    if (sample_ms > decision_ms || count > TAIS_WITNESS_MAX_QUORUM_ANCHORS || f >= count) {
        return result;
    }
    int64_t points[2 * TAIS_WITNESS_MAX_QUORUM_ANCHORS];
    size_t m = 0;
    for (size_t i = 0; i < count; ++i) {
        tais_witness_interval_t bounds;
        const uint32_t *spatial = anchors[i].calibrated ? &anchors[i].spatial_bound_mC : NULL;
        if (anchor_bounds(envelope, &anchors[i].sample, sample_ms, decision_ms, spatial, &bounds)) {
            /* Even starts sort before odd ends at an equal closed endpoint. */
            points[2 * m] = 2 * bounds.low_mC;
            points[2 * m + 1] = 2 * bounds.high_mC + 1;
            ++m;
        }
    }
    if (!m || (f > (m - 1) / 2 && !(m == 2 && f == 1))) {
        return result;
    }
    size_t quorum = m == 2 && f == 1 ? 2 : m - f;
    sort_endpoints(points, 2 * m);
    int64_t low = INT64_MAX, high = INT64_MIN;
    size_t depth = 0;
    for (size_t i = 0; i < 2 * m; ++i) {
        int64_t edge = points[i];
        if (edge % 2 == 0) {
            if (++depth == quorum && low == INT64_MAX) {
                low = edge / 2;
            }
        } else if (depth-- == quorum) {
            high = (edge - 1) / 2;
        }
    }
    bool two = m == 2 && f == 1;
    if (low == INT64_MAX) {
        result.certificate = two ? TAIS_UNRESOLVED : TAIS_OUTSIDE_MODEL;
        return result;
    }
    result = evaluate_bounds(value_mC, error_mC, delta_mC, low, high, two ? NULL : normal, f != 0);
    if (two && (result.certificate != TAIS_HEALTHY ||
                value_mC - points[0] / 2 + error_mC >= delta_mC ||
                value_mC - (points[3] - 1) / 2 - error_mC <= -(int64_t)delta_mC)) {
        result.certificate = TAIS_UNRESOLVED;
    }
    return result;
}

uint32_t tais_witness_audit_upper_q16(uint32_t n, uint32_t pessimistic_errors,
                                      uint32_t audit_bits, uint32_t alpha_bits)
{
    if (n == 0) {
        return TAIS_WITNESS_Q16;
    }
    uint64_t log2_upper = alpha_bits;
    for (uint64_t x = (uint64_t)n * ((uint64_t)n + 1) - 1; x; x >>= 1) {
        ++log2_upper;
    }
    uint64_t square = ceil_div(n * log2_upper * 355, 1024);
    /* With 32-bit n and alpha_bits <= 32, square < 2^38. */
    uint64_t low = 0, high = UINT64_C(1) << 19;
    while (low < high) {
        uint64_t mid = (low + high) / 2;
        if (mid * mid < square) {
            low = mid + 1;
        } else {
            high = mid;
        }
    }
    uint64_t upper = ((uint64_t)pessimistic_errors + low) << audit_bits;
    return upper >= n ? TAIS_WITNESS_Q16 :
                        (uint32_t)ceil_div(upper * TAIS_WITNESS_Q16, n);
}

void tais_witness_init(tais_witness_node_t *node, tais_witness_config_t config,
                       uint32_t raw_ms)
{
    *node = (tais_witness_node_t){.config = config, .now_ms = raw_ms, .raw_ms = raw_ms};
    for (size_t r = 0; r < TAIS_WITNESS_RESOURCES; ++r) {
        node->credit[r] = (uint64_t)config.burst[r] * 1000;
    }
}

bool tais_witness_tick(tais_witness_node_t *node, uint32_t raw_ms)
{
    uint32_t elapsed = raw_ms - node->raw_ms;
    if (elapsed > INT32_MAX || node->now_ms > UINT64_MAX - UINT32_MAX - elapsed) {
        return false;
    }
    node->raw_ms = raw_ms;
    node->now_ms += elapsed;
    for (size_t r = 0; r < TAIS_WITNESS_RESOURCES; ++r) {
        uint64_t cap = (uint64_t)node->config.burst[r] * 1000;
        uint64_t credit = node->credit[r] + (uint64_t)elapsed * node->config.per_second[r];
        node->credit[r] = credit < cap ? credit : cap;
    }
    if (node->grant_until_ms && node->now_ms >= node->grant_until_ms) {
        node->grant_until_ms = 0;
        node->grant_ready = false;
    }
    if (node->ack_until_ms && node->now_ms >= node->ack_until_ms) {
        node->ack_until_ms = 0;
        node->awaiting = TAIS_NO_FRAME;
    }
    return true;
}

bool tais_witness_sample(tais_witness_node_t *node, uint32_t raw_ms, int32_t value_mC)
{
    if (!tais_witness_tick(node, raw_ms) ||
        (node->sampled && node->now_ms - node->last_sample_ms < node->config.min_sample_ms)) {
        return false;
    }
    tais_witness_sample_t sample = {node->now_ms, value_mC};
    node->sampled = true;
    node->last_sample_ms = node->now_ms;
    if (node->grant_until_ms && !node->grant_ready) {
        node->grant_sample = sample;
        node->grant_ready = true;
    }
    int64_t change = (int64_t)value_mC - node->candidate_base_mC;
    if (!node->has_candidate_base || (change < 0 ? -change : change) >= node->config.trigger_mC) {
        if (node->queue_count == TAIS_WITNESS_QUEUE_CAPACITY) {
            if (node->dropped < UINT32_MAX) {
                ++node->dropped;
            }
        } else {
            node->queue[node->queue_count++] = sample;
            node->has_candidate_base = true;
            node->candidate_base_mC = value_mC;
        }
    }
    return true;
}

bool tais_witness_grant(tais_witness_node_t *node, uint32_t raw_ms,
                        uint32_t grant_id, uint32_t expires_raw_ms)
{
    uint32_t ttl_ms = expires_raw_ms - raw_ms;
    if (!tais_witness_tick(node, raw_ms) || node->grant_until_ms ||
        node->awaiting == TAIS_WITNESS_RESPONSE || grant_id <= node->last_grant_id ||
        ttl_ms == 0 || ttl_ms > INT32_MAX) {
        return false;
    }
    node->last_grant_id = grant_id;
    node->grant_until_ms = node->now_ms + ttl_ms;
    return true;
}

tais_witness_frame_t tais_witness_ready(tais_witness_node_t *node, uint32_t raw_ms)
{
    if (!tais_witness_tick(node, raw_ms) || node->awaiting || node->last_tx_id == UINT32_MAX) {
        return TAIS_NO_FRAME;
    }
    if (node->grant_ready) {
        return TAIS_WITNESS_RESPONSE;
    }
    return node->queue_count ? TAIS_CANDIDATE : TAIS_NO_FRAME;
}

bool tais_witness_admit(tais_witness_node_t *node, uint32_t raw_ms,
                        tais_witness_frame_t expected, uint32_t bytes,
                        uint32_t airtime_us, tais_witness_tx_t *tx)
{
    tais_witness_frame_t kind = tais_witness_ready(node, raw_ms);
    if (kind == TAIS_NO_FRAME || kind != expected || bytes == 0 || airtime_us == 0 ||
        node->config.ack_timeout_ms == 0) {
        return false;
    }
    uint64_t cost[TAIS_WITNESS_RESOURCES] = {1000, (uint64_t)bytes * 1000,
                                                  (uint64_t)airtime_us * 1000};
    for (size_t r = 0; r < TAIS_WITNESS_RESOURCES; ++r) {
        if (node->credit[r] < cost[r]) {
            return false;
        }
    }
    for (size_t r = 0; r < TAIS_WITNESS_RESOURCES; ++r) {
        node->credit[r] -= cost[r];
    }

    *tx = (tais_witness_tx_t){.kind = kind, .id = ++node->last_tx_id,
                              .bytes = bytes, .airtime_us = airtime_us};
    node->awaiting = kind;
    node->ack_until_ms = node->now_ms + node->config.ack_timeout_ms;
    if (kind == TAIS_WITNESS_RESPONSE) {
        tx->sample = node->grant_sample;
        tx->grant_id = node->last_grant_id;
        if (node->grant_until_ms < node->ack_until_ms) {
            node->ack_until_ms = node->grant_until_ms;
        }
        node->grant_until_ms = 0;
        node->grant_ready = false;
    } else {
        tx->sample = node->queue[0];
        --node->queue_count;
        for (size_t i = 0; i < node->queue_count; ++i) {
            node->queue[i] = node->queue[i + 1];
        }
    }
    return true;
}

bool tais_witness_ack(tais_witness_node_t *node, uint32_t raw_ms, uint32_t tx_id)
{
    if (!tais_witness_tick(node, raw_ms) || !node->awaiting || tx_id != node->last_tx_id) {
        return false;
    }
    node->awaiting = TAIS_NO_FRAME;
    node->ack_until_ms = 0;
    return true;
}

enum {
    EW_WARMUP_MS = 3600000, EW_RING_BUCKET_MS = 240000, EW_PEEL_MS = 900000,
    EW_BET_SPACING_MS = 45000, EW_SLOPE_CLIP = 150,
    EW_NEAR_AGE_MS = 3300000, EW_SEP_AGE_MS = 3300000, EW_OUTSIDE_AGE_MS = 3600000,
    EW_SEP_SPAN_MS = 5100000, EW_OUTSIDE_SPAN_MS = 5700000, EW_PANEL_CAP = 11,
    EW_CLOCK_MASK = 0xffffff, EW_VALUE_MASK = 0xfffff, EW_VALUE_BIAS = 0x80000
};

static uint64_t ew_apply_gain(uint32_t capital, uint32_t funding, uint32_t gain)
{
    return ((uint64_t)capital + funding) * gain / TAIS_WITNESS_Q16;
}

static uint32_t ew_clamp(uint32_t value, uint32_t low, uint32_t high)
{
    return value < low ? low : value > high ? high : value;
}

void ew_freeze_thresholds(const uint32_t q975[EW_BIN_COUNT], const uint32_t q99[EW_BIN_COUNT],
                          uint32_t thresholds[EW_BIN_COUNT][2])
{
    static const uint16_t bounds[EW_BIN_COUNT][4] = {
        {1650, 2100, 2200, 2600}, {1750, 2150, 2250, 2650}, {2100, 2350, 2600, 2950},
        {1900, 2200, 2400, 2750}, {2150, 2450, 2650, 2950}
    };
    for (size_t i = 0; i < EW_BIN_COUNT; ++i) {
        const uint32_t weak = ew_clamp(q975[i], bounds[i][0], bounds[i][1]);
        const uint32_t strong_floor = weak + 350 > bounds[i][2] ? weak + 350 : bounds[i][2];
        thresholds[i][0] = weak;
        thresholds[i][1] = ew_clamp(q99[i], strong_floor, bounds[i][3]);
    }
}

bool ew_propose_gains(uint32_t n, uint32_t k1, uint32_t k2, uint32_t gains[3])
{
    if (!n || k1 > n || k2 > k1) {
        return false;
    }
    const uint64_t den = (uint64_t)n + 1, tail1 = (uint64_t)k1 + 1, tail2 = (uint64_t)k2 + 1;
    gains[0] = TAIS_WITNESS_Q16 / 4;
    const uint64_t g1 = gains[0] + (TAIS_WITNESS_Q16 / 5) * den / tail1;
    gains[1] = g1 < 10 * TAIS_WITNESS_Q16 ? (uint32_t)g1 : 10 * TAIS_WITNESS_Q16;
    const uint64_t g2 = gains[1] + (11 * TAIS_WITNESS_Q16 / 20) * den / tail2;
    gains[2] = g2 < 36 * TAIS_WITNESS_Q16 ? (uint32_t)g2 : 36 * TAIS_WITNESS_Q16;
    const uint64_t ville_num = gains[0] * den + (gains[1] - gains[0]) * tail1
                               + (gains[2] - gains[1]) * tail2;
    const uint32_t first = (uint32_t)ew_apply_gain(0, EW_FUND_Q16, gains[2]);
    const uint64_t second = ew_apply_gain(first, EW_FUND_Q16, gains[2]);
    return ville_num <= TAIS_WITNESS_Q16 * den && first < EW_ALARM_Q16 && EW_ALARM_Q16 <= second;
}

typedef struct {
    uint32_t stamp;
    int32_t value, normal;
} ew_sample_t;

typedef struct {
    uint8_t id, latest_slot;
} ew_history_t;

typedef struct {
    ew_sample_t latest;
    uint32_t mismatch;
    int32_t slope;
    uint8_t id;
} ew_vote_t;

static ew_sample_t ew_unpack(ew_ring_sample_t packed)
{
    const uint64_t bits = packed.lo | ((uint64_t)packed.hi << 32);
    return (ew_sample_t){
        packed.lo & EW_CLOCK_MASK,
        (int32_t)((bits >> 24) & EW_VALUE_MASK) - EW_VALUE_BIAS,
        (int32_t)(bits >> 44) - EW_VALUE_BIAS
    };
}

static void ew_push(ew_gateway_t *state, uint32_t stamp, int32_t value, int32_t normal)
{
    size_t n = state->ring_count;
    if (n && (stamp / EW_RING_BUCKET_MS ==
                  (state->ring[n - 1].lo & EW_CLOCK_MASK) / EW_RING_BUCKET_MS
              || (n > 1 && stamp - (state->ring[n - 2].lo & EW_CLOCK_MASK) < EW_RING_BUCKET_MS))) {
        --n;
    } else if (n == EW_RING_CAP) {
        --n;
        for (size_t i = 0; i < n; ++i) {
            state->ring[i] = state->ring[i + 1];
        }
    } else {
        ++state->ring_count;
    }
    const uint64_t bits = stamp | ((uint64_t)(value + EW_VALUE_BIAS) << 24)
                                | ((uint64_t)(normal + EW_VALUE_BIAS) << 44);
    state->ring[n] = (ew_ring_sample_t){(uint32_t)bits, (uint32_t)(bits >> 32)};
}

static int64_t ew_median(int64_t *values, size_t n)
{
    for (size_t i = 1; i < n; ++i) {
        const int64_t next = values[i];
        size_t j = i;
        while (j && next < values[j - 1]) {
            values[j] = values[j - 1];
            --j;
        }
        values[j] = next;
    }
    return values[n / 2];
}

static int32_t ew_warmup(const ew_gateway_t *state)
{
    int64_t values[8];
    size_t n = 0;
    for (size_t i = 0; i < 8; ++i) {
        if (state->warmup_mask & (1u << i)) {
            const uint8_t *bytes = state->warmup[i];
            values[n++] = (bytes[0] | (int32_t)bytes[1] << 8 | (int32_t)bytes[2] << 16)
                           - EW_VALUE_BIAS;
        }
    }
    return (int32_t)ew_median(values, n);
}

static bool ew_excluded(const ew_gateway_t *state, uint32_t now)
{
    return state->capital_q16 == EW_ALARM_Q16 || (state->suspect_peak_tier == 2
           && now <= (uint64_t)state->suspect_opened_ms + EW_PEEL_MS);
}

static bool ew_latest(const ew_gateway_t *state, uint32_t stamp, uint32_t max_age,
                      ew_sample_t *latest)
{
    for (size_t n = state->ring_count; n; --n) {
        *latest = ew_unpack(state->ring[n - 1]);
        if (latest->stamp <= stamp) {
            return stamp - latest->stamp <= max_age;
        }
    }
    return false;
}

static uint32_t ew_distance(uint32_t a, uint32_t b)
{
    return a >= b ? a - b : b - a;
}

static bool ew_pair_lag(uint32_t latest, uint32_t earlier, uint32_t max_span)
{
    return earlier < latest && latest - earlier >= 180000 && latest - earlier <= max_span;
}

static bool ew_history(const ew_gateway_t *states, uint8_t id, uint32_t stamp,
                       uint32_t now, uint32_t max_age, uint32_t max_span, ew_history_t *entry)
{
    const ew_gateway_t *peer = &states[id];
    if (peer->ring_count < 2 || ew_excluded(peer, now)) {
        return false;
    }
    for (size_t slot = peer->ring_count - 1; slot; --slot) {
        const uint32_t tb = peer->ring[slot].lo & EW_CLOCK_MASK;
        if (tb <= stamp) {
            if (stamp - tb > max_age) {
                return false;
            }
            for (size_t i = 0; i < slot; ++i) {
                if (ew_pair_lag(tb, peer->ring[i].lo & EW_CLOCK_MASK, max_span)) {
                    *entry = (ew_history_t){id, (uint8_t)slot};
                    return true;
                }
            }
            return false;
        }
    }
    return false;
}

static bool ew_in_footprint(const ew_roster_t *roster, uint8_t target, uint8_t id)
{
    return id == target || id == roster->near[0] || id == roster->near[1]
           || id == roster->near[2] || id == roster->near[3];
}

static bool ew_precedes(ew_vote_t a, ew_vote_t b)
{
    if (a.latest.stamp != b.latest.stamp) {
        return a.latest.stamp > b.latest.stamp;
    }
    if (a.mismatch != b.mismatch) {
        return a.mismatch < b.mismatch;
    }
    return a.id < b.id;
}

static size_t ew_panel_size(size_t n)
{
    const size_t capped = n < EW_PANEL_CAP ? n : EW_PANEL_CAP;
    return capped % 2 ? capped : capped - 1;
}

static int32_t ew_panel(const ew_gateway_t *states, const ew_history_t *history,
                        size_t n, uint32_t at, uint32_t max_span, ew_vote_t *votes)
{
    const size_t odd = ew_panel_size(n);
    size_t count = 0;
    for (size_t i = 0; i < n; ++i) {
        const ew_history_t h = history[i];
        const ew_ring_sample_t *ring = states[h.id].ring;
        const ew_sample_t latest = ew_unpack(ring[h.latest_slot]);
        if (count == odd && latest.stamp < votes[count - 1].latest.stamp) {
            continue;
        }
        ew_sample_t earlier = {0};
        uint32_t mismatch = UINT32_MAX;
        /* Chronological iteration keeps the earlier stamp on a mismatch tie. */
        for (size_t j = 0; j < h.latest_slot; ++j) {
            const ew_sample_t a = ew_unpack(ring[j]);
            const uint32_t distance = ew_distance(a.stamp, at);
            if (distance < mismatch && ew_pair_lag(latest.stamp, a.stamp, max_span)) {
                earlier = a;
                mismatch = distance;
            }
        }
        const int64_t dy_q16 = (int64_t)(latest.value - earlier.value) * TAIS_WITNESS_Q16;
        const int64_t lag = latest.stamp - earlier.stamp;
        const int64_t floor_slope = dy_q16 / lag - (dy_q16 % lag < 0);
        const int32_t slope = floor_slope < -EW_SLOPE_CLIP ? -EW_SLOPE_CLIP
                            : floor_slope > EW_SLOPE_CLIP ? EW_SLOPE_CLIP : (int32_t)floor_slope;
        const ew_vote_t next = {latest, mismatch, slope, h.id};
        if (count == odd && !ew_precedes(next, votes[count - 1])) {
            continue;
        }
        size_t j = count < odd ? count++ : count - 1;
        while (j && ew_precedes(next, votes[j - 1])) {
            votes[j] = votes[j - 1];
            --j;
        }
        votes[j] = next;
    }
    int64_t slopes[EW_PANEL_CAP];
    for (size_t i = 0; i < odd; ++i) {
        slopes[i] = votes[i].slope;
    }
    return (int32_t)ew_median(slopes, odd);
}

static int64_t ew_transport(int32_t slope, uint32_t lag)
{
    return (int64_t)slope * lag / TAIS_WITNESS_Q16;
}

static int64_t ew_abs(int64_t value)
{
    return value < 0 ? -value : value;
}

static int8_t ew_tier(int64_t residual, const uint32_t *thresholds)
{
    return (int8_t)((residual > thresholds[0]) + (residual > thresholds[1]));
}

static int8_t ew_local(const ew_gateway_t *states, const ew_roster_t *roster,
                       const ew_config_t *config, const ew_gateway_t *target, ew_eval_t *result,
                       uint32_t stamp, uint32_t now, int32_t value)
{
    int64_t warmup[5], pair[5];
    size_t nw = 0, np = 0;
    const int32_t target_warmup = target->warmup_mask ? ew_warmup(target) : 0;
    for (size_t i = 0; i < EW_NEAR_CAP; ++i) {
        const uint8_t id = roster->near[i];
        if (id == EW_NO_PEER || ew_excluded(&states[id], now)) {
            continue;
        }
        const ew_gateway_t *peer = &states[id];
        ew_sample_t latest;
        if (!ew_latest(peer, stamp, EW_NEAR_AGE_MS, &latest)) {
            continue;
        }
        const int64_t projected = latest.value + ew_transport(result->slope_q16, stamp - latest.stamp);
        if (target->warmup_mask && peer->warmup_mask) {
            warmup[nw++] = target_warmup + projected - ew_warmup(peer);
            if (nw == 5) {
                break;
            }
        } else if (roster->mu[i] != EW_NO_OFFSET && np < 5) {
            pair[np++] = projected + roster->mu[i];
        }
    }
    if (nw >= 3) {
        result->local_bin = 3;
        return ew_tier(ew_abs(value - ew_median(warmup, nw % 2 ? nw : nw - 1)), config->thresholds[3]);
    }
    if (np >= 3) {
        result->local_bin = 4;
        return ew_tier(ew_abs(value - ew_median(pair, np % 2 ? np : np - 1)), config->thresholds[4]);
    }
    return -1;
}

static void ew_temporal(const ew_gateway_t *states, const ew_gateway_t *state,
                        const ew_config_t *config, const ew_history_t *history, size_t n,
                        uint32_t max_span, uint32_t stamp, int32_t value, ew_eval_t *result)
{
    size_t anchors[EW_RING_CAP], count = 0, old = EW_RING_CAP, young = EW_RING_CAP;
    for (size_t i = 0; i < state->ring_count; ++i) {
        const uint32_t lag = stamp - (state->ring[i].lo & EW_CLOCK_MASK);
        if (lag >= EW_RING_BUCKET_MS && lag <= 1800000) {
            anchors[count++] = i;
        } else if (lag > 1800000 && lag <= 5700000) {
            old = i;
        } else if (lag >= 120000 && lag < EW_RING_BUCKET_MS && young == EW_RING_CAP) {
            young = i;
        }
    }
    if (!count && (old != EW_RING_CAP || young != EW_RING_CAP)) {
        anchors[count++] = old != EW_RING_CAP ? old : young;
    }

    ew_vote_t panel[EW_PANEL_CAP], candidate[EW_PANEL_CAP];
    const size_t odd = ew_panel_size(n);
    int64_t best_ratio = -1;
    for (size_t i = 0; i < count; ++i) {
        const ew_sample_t a = ew_unpack(state->ring[anchors[i]]);
        const int32_t slope = ew_panel(states, history, n, a.stamp, max_span, candidate);
        const uint32_t lag = stamp - a.stamp;
        const size_t bin = lag <= 900000 ? 0 : lag <= 1800000 ? 1 : 2;
        const int64_t residual = ew_abs(value - a.value - ew_transport(slope, lag));
        const int8_t tier = ew_tier(residual, config->thresholds[bin]);
        const int64_t ratio = residual * TAIS_WITNESS_Q16 / config->thresholds[bin][1];
        /* Chronological anchors keep the earliest stamp on a tier/ratio tie. */
        if (tier > result->tier || (tier == result->tier && ratio > best_ratio)) {
            result->tier = tier;
            best_ratio = ratio;
            result->anchor_ms = (int32_t)a.stamp;
            result->slope_q16 = slope;
            for (size_t j = 0; j < odd; ++j) {
                panel[j] = candidate[j];
            }
        }
    }
    if (!count) {
        result->slope_q16 = ew_panel(states, history, n, stamp - 900000, max_span, panel);
    }
    int64_t excursions[EW_PANEL_CAP];
    for (size_t i = 0; i < odd; ++i) {
        const ew_sample_t b = panel[i].latest;
        excursions[i] = b.value + ew_transport(result->slope_q16, stamp - b.stamp) - b.normal;
    }
    result->physical_excursion = ew_abs(ew_median(excursions, odd)) >= 1250;
}

ew_eval_t ew_evaluate(ew_gateway_t *states, size_t state_count, const ew_roster_t *roster,
                      const ew_config_t *config, uint8_t target,
                      uint32_t stamp, uint32_t now, int32_t value, int32_t normal)
{
    ew_eval_t result = {.anchor_ms = -1, .tier = -1, .local_bin = -1};
    if (target >= state_count || state_count > EW_NO_PEER) {
        return result;
    }
    ew_gateway_t *state = &states[target];
    if (stamp > now || stamp > EW_CLOCK_MASK || stamp + 1 <= state->stamp_plus_one
            || value < -EW_VALUE_BIAS || value >= EW_VALUE_BIAS
            || normal < -EW_VALUE_BIAS || normal >= EW_VALUE_BIAS) {
        return result;
    }
    state->stamp_plus_one = stamp + 1;
    if (stamp < EW_WARMUP_MS) {
        const size_t bucket = stamp / (EW_WARMUP_MS / 8);
        const uint32_t encoded = (uint32_t)(value + EW_VALUE_BIAS);
        state->warmup_mask |= (uint8_t)(1u << bucket);
        for (size_t i = 0; i < 3; ++i) {
            state->warmup[bucket][i] = (uint8_t)(encoded >> (8 * i));
        }
        ew_push(state, stamp, value, normal);
        return result;
    }

    if (state->capital_q16 == EW_ALARM_Q16) {
        result.certificate = TAIS_FAULT;
    }
    ew_history_t history[EW_NO_PEER];
    size_t n = 0;
    for (size_t i = 0; i < EW_SEP_CAP; ++i) {
        const uint8_t id = roster->sep[i];
        if (id != EW_NO_PEER && ew_history(states, id, stamp, now, EW_SEP_AGE_MS,
                                            EW_SEP_SPAN_MS, &history[n])) {
            ++n;
        }
    }
    uint32_t max_span = EW_SEP_SPAN_MS;
    if (n >= 3) {
        result.panel = EW_PANEL_STRICT;
    } else {
        n = 0;
        max_span = EW_OUTSIDE_SPAN_MS;
        for (size_t i = 0; i < state_count; ++i) {
            const uint8_t id = (uint8_t)i;
            if (!ew_in_footprint(roster, target, id)
                    && ew_history(states, id, stamp, now, EW_OUTSIDE_AGE_MS, max_span, &history[n])) {
                ++n;
            }
        }
        if (n >= 3) {
            result.panel = EW_PANEL_OUTSIDE;
        }
    }
    result.sep_votes = (uint8_t)n;
    if (result.panel != EW_PANEL_NONE) {
        ew_temporal(states, state, config, history, n, max_span, stamp, value, &result);
    }
    const int8_t local = ew_local(states, roster, config, state, &result, stamp, now, value);
    if (local > result.tier) {
        result.tier = local;
    }

    if (result.certificate != TAIS_FAULT && result.tier >= 0
            && (!state->bet_plus_one || stamp + 1 - state->bet_plus_one >= EW_BET_SPACING_MS)) {
        const uint32_t funding = state->funded_bets < EW_MAX_FUNDED_BETS ? EW_FUND_Q16 : 0;
        state->funded_bets += funding != 0;
        const uint64_t capital = ew_apply_gain(state->capital_q16, funding, config->gains[result.tier]);
        state->capital_q16 = capital < EW_ALARM_Q16 ? (uint32_t)capital : EW_ALARM_Q16;
        state->bet_plus_one = stamp + 1;
        result.bet = true;
    }
    if (state->capital_q16 == EW_ALARM_Q16) {
        result.certificate = TAIS_FAULT;
    } else if (result.tier == 0) {
        state->suspect_peak_tier = 0;
        ew_push(state, stamp, value, normal);
        result.certificate = TAIS_HEALTHY;
    } else if (result.tier > 0) {
        if (!state->suspect_peak_tier || now > (uint64_t)state->suspect_opened_ms + EW_PEEL_MS) {
            state->suspect_opened_ms = now;
            state->suspect_peak_tier = 0;
        }
        if (state->suspect_peak_tier < result.tier) {
            state->suspect_peak_tier = (uint8_t)result.tier;
        }
    }
    return result;
}
