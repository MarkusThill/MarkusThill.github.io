/*
 * Values and gradients of the n-tuple network for many Connect-4 positions on a CPU.
 *
 * The network is the one of techdays26 (NTupleNetwork). Two properties of the game make it cheap to evaluate:
 *
 * 1. Only the realisable table entries are stored (realisable_states.py), R per player instead of M * 4^N.
 * 2. The index of a table entry is a sum of seven numbers, one per column of the board. A column has 127 possible
 *    states, so the seven numbers of all patterns are precomputed in C[column][state][pattern]. A move changes one
 *    column, and the indices of its afterstate therefore differ from those of the position in one summand.
 *
 * The state of column c is (x >> 9c) & 127 with x = all stones + yellow stones: a column with h stones contributes
 * 2^h - 1 plus the bit pattern of its yellow stones.
 *
 * connect4_training.py compiles this file and calls it through ctypes.
 */
#include <math.h>
#include <stdint.h>

#define COLS 7
#define STATES 127
#define CHUNK 64

typedef int64_t i64;
typedef int32_t i32;

static inline i64 yellow_stones(i64 all, i64 act, i64 left) { return (left & 1) ? (all ^ act) : act; }

static inline int has_four(i64 y) {
    static const int dir[4] = {1, 9, 8, 10};
    for (int k = 0; k < 4; k++) {
        i64 x = y & (y << (2 * dir[k]));
        if (x & (x << dir[k])) return 1;
    }
    return 0;
}

/* Indices of the P = 2M table entries of a position, without the offset of the player's tables. */
static inline void indices(i64 x, const i32 *restrict C, const i32 *restrict offset, int P, i32 *restrict idx) {
    const i32 *c[COLS];
    for (int k = 0; k < COLS; k++) c[k] = C + (i64)(k * STATES + ((x >> (9 * k)) & 127)) * P;
    for (int p = 0; p < P; p++)
        idx[p] = offset[p] + c[0][p] + c[1][p] + c[2][p] + c[3][p] + c[4][p] + c[5][p] + c[6][p];
}

/* out[b] = V(board b) */
void c4_values(i64 n, const i64 *all, const i64 *act, const i64 *left, const float *W, const i32 *C, const i32 *offset,
               int P, i64 R, float *out) {
#pragma omp parallel for schedule(static, CHUNK)
    for (i64 b = 0; b < n; b++) {
        i32 idx[P];
        indices(all[b] + yellow_stones(all[b], act[b], left[b]), C, offset, P, idx);
        const float *w = W + (left[b] & 1) * R;
        float s0 = 0, s1 = 0, s2 = 0, s3 = 0;
        for (int p = 0; p < P; p += 4) {
            s0 += w[idx[p]];
            s1 += w[idx[p + 1]];
            s2 += w[idx[p + 2]];
            s3 += w[idx[p + 3]];
        }
        out[b] = tanhf((s0 + s1) + (s2 + s3));
    }
}

/*
 * out[b][c] = value of the position after a move in column c: the reward if the move ends the game (over[b][c] = 1),
 * the value of the network otherwise, and NaN if the column is full.
 */
void c4_afterstate_values(i64 n, const i64 *all, const i64 *act, const i64 *left, const float *W, const i32 *C,
                          const i32 *offset, int P, i64 R, float *out, uint8_t *over) {
#pragma omp parallel for schedule(static, CHUNK)
    for (i64 b = 0; b < n; b++) {
        i32 idx[P];
        const int yellow = !(left[b] & 1);
        const i64 x = all[b] + yellow_stones(all[b], act[b], left[b]);
        const float *w = W + (yellow ? R : 0); /* the other player is to move in the afterstate */
        indices(x, C, offset, P, idx);
        for (int c = 0; c < COLS; c++) {
            const i64 stones = (all[b] >> (9 * c)) & 63;
            const i64 landing = stones + 1; /* 2^h, the bit of the landing cell within the column */
            float *o = out + b * COLS + c;
            over[b * COLS + c] = 0;
            if (landing == 64) {
                *o = NAN;
            } else if (has_four(act[b] | (landing << (9 * c)))) {
                *o = yellow ? 1.0f : -1.0f;
                over[b * COLS + c] = 1;
            } else if (left[b] == 1) {
                *o = 0.0f;
                over[b * COLS + c] = 1;
            } else {
                const i64 state = (x >> (9 * c)) & 127;
                const i32 *before = C + (c * STATES + state) * P;
                const i32 *after = C + (c * STATES + state + (yellow ? 2 : 1) * landing) * P;
                float s0 = 0, s1 = 0, s2 = 0, s3 = 0;
                for (int p = 0; p < P; p += 4) {
                    s0 += w[idx[p] - before[p] + after[p]];
                    s1 += w[idx[p + 1] - before[p + 1] + after[p + 1]];
                    s2 += w[idx[p + 2] - before[p + 2] + after[p + 2]];
                    s3 += w[idx[p + 3] - before[p + 3] + after[p + 3]];
                }
                *o = tanhf((s0 + s1) + (s2 + s3));
            }
        }
    }
}

/* Adds g[b], the derivative of the loss with respect to the sum of the weights of board b, to each of its weights. */
void c4_accumulate_gradient(i64 n, const i64 *all, const i64 *act, const i64 *left, const float *g, const i32 *C,
                            const i32 *offset, int P, i64 R, float *grad) {
/* The two players have separate tables, so two threads can work without conflicts. */
#pragma omp parallel for num_threads(2)
    for (int player = 0; player < 2; player++) {
        float *out = grad + player * R;
        for (i64 b = 0; b < n; b++) {
            if ((left[b] & 1) != player || g[b] == 0.0f) continue;
            i32 idx[P];
            indices(all[b] + yellow_stones(all[b], act[b], left[b]), C, offset, P, idx);
            for (int p = 0; p < P; p++) out[idx[p]] += g[b];
        }
    }
}
