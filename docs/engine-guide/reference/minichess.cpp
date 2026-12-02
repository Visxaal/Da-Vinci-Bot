// minichess.cpp: a small, perft-correct reference chess engine for the DaVinci engine guide.
//
// What it has: bitboards, magic-bitboard slider attacks (magics found at startup),
// copy-make move generation with full legality, Zobrist hashing, perft with divide,
// a plain alpha-beta search with quiescence and iterative deepening, and a UCI loop.
// What it deliberately lacks (that's your engine's job): a transposition table, good move
// ordering, pruning, a real evaluation, time management beyond movetime/clock basics.
//
// Build:  clang++ -O2 -std=c++20 -o minichess minichess.cpp
// Debug:  clang++ -O1 -g -std=c++20 -fsanitize=address,undefined -o minichess minichess.cpp
// Perft:  ./minichess perft "<fen>" <depth>      (prints divide, then the total)
// UCI:    ./minichess                              (then: uci, position ..., go movetime 1000)

#include <algorithm>
#include <atomic>
#include <bit>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

using U64 = uint64_t;
using Move = uint16_t;

// ---------------------------------------------------------------------------------------
// Basics: squares are 0..63 with a1 = 0, h1 = 7, a8 = 56, h8 = 63 (square = rank * 8 + file)
// ---------------------------------------------------------------------------------------

enum Color { WHITE = 0, BLACK = 1 };
enum PieceType { PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING };
constexpr int NO_PIECE = -1;  // board[] holds color * 6 + type, or NO_PIECE

constexpr U64 FILE_A = 0x0101010101010101ULL;
constexpr U64 FILE_H = FILE_A << 7;

inline U64 bit(int sq) { return 1ULL << sq; }
inline int lsb(U64 b) { return std::countr_zero(b); }
inline int pop_lsb(U64& b) { int s = lsb(b); b &= b - 1; return s; }
inline int popcount(U64 b) { return std::popcount(b); }
inline int file_of(int sq) { return sq & 7; }
inline int rank_of(int sq) { return sq >> 3; }

std::string square_name(int sq) {
    return std::string{char('a' + file_of(sq)), char('1' + rank_of(sq))};
}

// ---------------------------------------------------------------------------------------
// Moves: 16 bits = from (6) | to (6) << 6 | flag (4) << 12, flags as on the Chess Programming Wiki
// ---------------------------------------------------------------------------------------

enum MoveFlag {
    QUIET = 0, DOUBLE_PUSH = 1, KING_CASTLE = 2, QUEEN_CASTLE = 3, CAPTURE = 4, EP_CAPTURE = 5,
    PROMO_N = 8, PROMO_B = 9, PROMO_R = 10, PROMO_Q = 11,
    PROMO_CAPTURE_N = 12, PROMO_CAPTURE_B = 13, PROMO_CAPTURE_R = 14, PROMO_CAPTURE_Q = 15,
};

inline Move make_move_code(int from, int to, int flag) { return Move(from | (to << 6) | (flag << 12)); }
inline int move_from(Move m) { return m & 63; }
inline int move_to(Move m) { return (m >> 6) & 63; }
inline int move_flag(Move m) { return m >> 12; }
inline bool is_capture(Move m) { return move_flag(m) & 4; }   // 4, 5 and 12-15
inline bool is_promotion(Move m) { return move_flag(m) & 8; } // 8-15
inline int promo_type(Move m) { return KNIGHT + (move_flag(m) & 3); }

std::string move_to_uci(Move m) {
    std::string s = square_name(move_from(m)) + square_name(move_to(m));
    if (is_promotion(m)) s += "nbrq"[move_flag(m) & 3];
    return s;
}

struct MoveList {
    Move moves[256];
    int count = 0;
    void add(Move m) { moves[count++] = m; }
};

// ---------------------------------------------------------------------------------------
// Attack tables
// ---------------------------------------------------------------------------------------

U64 knight_attacks[64], king_attacks[64], pawn_attacks[2][64];

struct Magic {
    U64 mask = 0, magic = 0;
    int shift = 0;
    std::vector<U64> table;
    U64 attacks(U64 occ) const { return table[((occ & mask) * magic) >> shift]; }
};
Magic rook_magics[64], bishop_magics[64];

const int ROOK_DIRS[4][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}};
const int BISHOP_DIRS[4][2] = {{1, 1}, {1, -1}, {-1, 1}, {-1, -1}};

// Slow ray walk; used only to build the magic tables.
U64 slider_attacks_slow(int sq, U64 occ, const int dirs[4][2]) {
    U64 att = 0;
    for (int d = 0; d < 4; d++) {
        int f = file_of(sq) + dirs[d][0], r = rank_of(sq) + dirs[d][1];
        while (f >= 0 && f < 8 && r >= 0 && r < 8) {
            att |= bit(r * 8 + f);
            if (occ & bit(r * 8 + f)) break;
            f += dirs[d][0];
            r += dirs[d][1];
        }
    }
    return att;
}

// Relevant occupancy: the rays without their last square (a piece there can't block anything).
U64 slider_mask(int sq, const int dirs[4][2]) {
    U64 m = 0;
    for (int d = 0; d < 4; d++) {
        int f = file_of(sq) + dirs[d][0], r = rank_of(sq) + dirs[d][1];
        while (true) {
            int nf = f + dirs[d][0], nr = r + dirs[d][1];
            if (f < 0 || f > 7 || r < 0 || r > 7) break;
            if (nf < 0 || nf > 7 || nr < 0 || nr > 7) break;  // (f, r) is the edge: leave it out
            m |= bit(r * 8 + f);
            f = nf;
            r = nr;
        }
    }
    return m;
}

U64 rng_state = 0x9E3779B97F4A7C15ULL;
U64 rng() {  // xorshift64*
    rng_state ^= rng_state >> 12;
    rng_state ^= rng_state << 25;
    rng_state ^= rng_state >> 27;
    return rng_state * 2685821657736338717ULL;
}

void find_magic(int sq, Magic& m, const int dirs[4][2]) {
    m.mask = slider_mask(sq, dirs);
    int bits = popcount(m.mask);
    m.shift = 64 - bits;
    int n = 1 << bits;
    std::vector<U64> occs(n), atts(n), used(n);
    // Carry-Rippler trick: enumerate every subset of the mask.
    U64 sub = 0;
    for (int i = 0; i < n; i++) {
        occs[i] = sub;
        atts[i] = slider_attacks_slow(sq, sub, dirs);
        sub = (sub - m.mask) & m.mask;
    }
    std::vector<int> epoch(n, 0);
    for (int attempt = 1;; attempt++) {
        U64 magic = rng() & rng() & rng();  // sparse candidates work best
        if (popcount((m.mask * magic) & 0xFF00000000000000ULL) < 6) continue;
        bool ok = true;
        for (int i = 0; i < n && ok; i++) {
            int idx = int((occs[i] * magic) >> m.shift);
            if (epoch[idx] != attempt) {
                epoch[idx] = attempt;
                used[idx] = atts[i];
            } else if (used[idx] != atts[i]) {
                ok = false;  // destructive collision
            }
        }
        if (ok) {
            m.magic = magic;
            m.table.assign(n, 0);
            for (int i = 0; i < n; i++) m.table[(occs[i] * magic) >> m.shift] = atts[i];
            return;
        }
    }
}

inline U64 rook_attacks(int sq, U64 occ) { return rook_magics[sq].attacks(occ); }
inline U64 bishop_attacks(int sq, U64 occ) { return bishop_magics[sq].attacks(occ); }
inline U64 queen_attacks(int sq, U64 occ) { return rook_attacks(sq, occ) | bishop_attacks(sq, occ); }

void init_attacks() {
    for (int sq = 0; sq < 64; sq++) {
        U64 b = bit(sq);
        knight_attacks[sq] = ((b << 17) & ~FILE_A) | ((b << 15) & ~FILE_H) |
                             ((b << 10) & ~(FILE_A | (FILE_A << 1))) | ((b << 6) & ~(FILE_H | (FILE_H >> 1))) |
                             ((b >> 17) & ~FILE_H) | ((b >> 15) & ~FILE_A) |
                             ((b >> 10) & ~(FILE_H | (FILE_H >> 1))) | ((b >> 6) & ~(FILE_A | (FILE_A << 1)));
        U64 k = ((b << 1) & ~FILE_A) | ((b >> 1) & ~FILE_H);
        U64 row = b | k;
        king_attacks[sq] = k | (row << 8) | (row >> 8);
        pawn_attacks[WHITE][sq] = ((b << 7) & ~FILE_H) | ((b << 9) & ~FILE_A);
        pawn_attacks[BLACK][sq] = ((b >> 7) & ~FILE_A) | ((b >> 9) & ~FILE_H);
        find_magic(sq, rook_magics[sq], ROOK_DIRS);
        find_magic(sq, bishop_magics[sq], BISHOP_DIRS);
    }
}

// ---------------------------------------------------------------------------------------
// Zobrist keys
// ---------------------------------------------------------------------------------------

struct Zobrist {
    U64 piece[12][64], castle[16], ep_file[8], side;
} Z;

void init_zobrist() {
    for (auto& p : Z.piece) for (auto& k : p) k = rng();
    for (auto& k : Z.castle) k = rng();
    for (auto& k : Z.ep_file) k = rng();
    Z.side = rng();
}

// ---------------------------------------------------------------------------------------
// Position (copy-make: making a move copies the whole struct, so there is no unmake)
// ---------------------------------------------------------------------------------------

enum CastleRight { WK = 1, WQ = 2, BK = 4, BQ = 8 };
int castle_mask[64];  // castling rights that survive a move touching this square

struct Position {
    U64 pieces[2][6] = {};
    U64 occ[2] = {};
    int board[64];
    int side = WHITE, castling = 0, ep = -1, halfmove = 0, fullmove = 1;
    U64 key = 0;

    Position() { std::fill(board, board + 64, NO_PIECE); }
    U64 all() const { return occ[WHITE] | occ[BLACK]; }

    void put(int c, int pt, int sq) {
        pieces[c][pt] |= bit(sq);
        occ[c] |= bit(sq);
        board[sq] = c * 6 + pt;
        key ^= Z.piece[c * 6 + pt][sq];
    }
    void remove(int sq) {
        int pc = board[sq], c = pc / 6, pt = pc % 6;
        pieces[c][pt] &= ~bit(sq);
        occ[c] &= ~bit(sq);
        board[sq] = NO_PIECE;
        key ^= Z.piece[pc][sq];
    }
};

void init_castle_mask() {
    std::fill(castle_mask, castle_mask + 64, 15);
    castle_mask[4] &= ~(WK | WQ);  // e1
    castle_mask[7] &= ~WK;         // h1
    castle_mask[0] &= ~WQ;         // a1
    castle_mask[60] &= ~(BK | BQ); // e8
    castle_mask[63] &= ~BK;        // h8
    castle_mask[56] &= ~BQ;        // a8
}

bool attacked(const Position& p, int sq, int by) {
    U64 occ = p.all();
    if (pawn_attacks[by ^ 1][sq] & p.pieces[by][PAWN]) return true;
    if (knight_attacks[sq] & p.pieces[by][KNIGHT]) return true;
    if (king_attacks[sq] & p.pieces[by][KING]) return true;
    if (bishop_attacks(sq, occ) & (p.pieces[by][BISHOP] | p.pieces[by][QUEEN])) return true;
    if (rook_attacks(sq, occ) & (p.pieces[by][ROOK] | p.pieces[by][QUEEN])) return true;
    return false;
}

bool in_check(const Position& p) { return attacked(p, lsb(p.pieces[p.side][KING]), p.side ^ 1); }

// The en passant square is only recorded when a pawn can actually capture there. Then two
// positions that differ only by an unusable e.p. square get the same hash (repetitions!).
void set_ep_if_capturable(Position& p, int ep_sq) {
    if (pawn_attacks[p.side ^ 1][ep_sq] & p.pieces[p.side][PAWN]) {
        p.ep = ep_sq;
        p.key ^= Z.ep_file[file_of(ep_sq)];
    }
}

Position parse_fen(const std::string& fen) {
    Position p;
    std::istringstream in(fen);
    std::string placement, side, castling, ep;
    in >> placement >> side >> castling >> ep >> p.halfmove >> p.fullmove;
    int sq = 56;
    for (char ch : placement) {
        if (ch == '/') { sq -= 16; continue; }
        if (ch >= '1' && ch <= '8') { sq += ch - '0'; continue; }
        int c = std::isupper(ch) ? WHITE : BLACK;
        int pt = int(std::string("pnbrqk").find(char(std::tolower(ch))));
        p.put(c, pt, sq++);
    }
    p.side = side == "w" ? WHITE : BLACK;
    if (p.side == BLACK) p.key ^= Z.side;
    for (char ch : castling) {
        if (ch == 'K') p.castling |= WK;
        if (ch == 'Q') p.castling |= WQ;
        if (ch == 'k') p.castling |= BK;
        if (ch == 'q') p.castling |= BQ;
    }
    p.key ^= Z.castle[p.castling];
    if (ep != "-") set_ep_if_capturable(p, (ep[1] - '1') * 8 + (ep[0] - 'a'));
    return p;
}

const std::string START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

U64 compute_key(const Position& p) {  // from scratch, to check the incremental key
    U64 k = 0;
    for (int sq = 0; sq < 64; sq++) if (p.board[sq] != NO_PIECE) k ^= Z.piece[p.board[sq]][sq];
    k ^= Z.castle[p.castling];
    if (p.ep != -1) k ^= Z.ep_file[file_of(p.ep)];
    if (p.side == BLACK) k ^= Z.side;
    return k;
}

// ---------------------------------------------------------------------------------------
// Move generation (pseudo-legal; make_move rejects moves that leave the king in check)
// ---------------------------------------------------------------------------------------

void add_pawn_move(MoveList& list, int from, int to, bool capture, int us) {
    bool promo = (us == WHITE) ? rank_of(to) == 7 : rank_of(to) == 0;
    if (promo) {
        int base = capture ? PROMO_CAPTURE_N : PROMO_N;
        for (int i = 3; i >= 0; i--) list.add(make_move_code(from, to, base + i));  // queen first
    } else {
        list.add(make_move_code(from, to, capture ? CAPTURE : QUIET));
    }
}

void generate_moves(const Position& p, MoveList& list) {
    int us = p.side, them = us ^ 1;
    U64 own = p.occ[us], enemy = p.occ[them], occ = p.all();
    int up = us == WHITE ? 8 : -8;
    int start_rank = us == WHITE ? 1 : 6;

    U64 pawns = p.pieces[us][PAWN];
    while (pawns) {
        int from = pop_lsb(pawns), to = from + up;
        if (!(occ & bit(to))) {
            add_pawn_move(list, from, to, false, us);
            if (rank_of(from) == start_rank && !(occ & bit(to + up)))
                list.add(make_move_code(from, to + up, DOUBLE_PUSH));
        }
        U64 caps = pawn_attacks[us][from] & enemy;
        while (caps) add_pawn_move(list, from, pop_lsb(caps), true, us);
    }
    if (p.ep != -1) {
        U64 takers = pawn_attacks[them][p.ep] & p.pieces[us][PAWN];
        while (takers) list.add(make_move_code(pop_lsb(takers), p.ep, EP_CAPTURE));
    }

    for (int pt = KNIGHT; pt <= KING; pt++) {
        U64 bb = p.pieces[us][pt];
        while (bb) {
            int from = pop_lsb(bb);
            U64 att = pt == KNIGHT ? knight_attacks[from]
                    : pt == BISHOP ? bishop_attacks(from, occ)
                    : pt == ROOK   ? rook_attacks(from, occ)
                    : pt == QUEEN  ? queen_attacks(from, occ)
                                   : king_attacks[from];
            att &= ~own;
            while (att) {
                int to = pop_lsb(att);
                list.add(make_move_code(from, to, (enemy & bit(to)) ? CAPTURE : QUIET));
            }
        }
    }

    // Castling: rights present, squares between king and rook empty, and the king's start,
    // transit and destination squares not attacked.
    if (us == WHITE) {
        if ((p.castling & WK) && !(occ & (bit(5) | bit(6))) && !attacked(p, 4, them) &&
            !attacked(p, 5, them) && !attacked(p, 6, them))
            list.add(make_move_code(4, 6, KING_CASTLE));
        if ((p.castling & WQ) && !(occ & (bit(1) | bit(2) | bit(3))) && !attacked(p, 4, them) &&
            !attacked(p, 3, them) && !attacked(p, 2, them))
            list.add(make_move_code(4, 2, QUEEN_CASTLE));
    } else {
        if ((p.castling & BK) && !(occ & (bit(61) | bit(62))) && !attacked(p, 60, them) &&
            !attacked(p, 61, them) && !attacked(p, 62, them))
            list.add(make_move_code(60, 62, KING_CASTLE));
        if ((p.castling & BQ) && !(occ & (bit(57) | bit(58) | bit(59))) && !attacked(p, 60, them) &&
            !attacked(p, 59, them) && !attacked(p, 58, them))
            list.add(make_move_code(60, 58, QUEEN_CASTLE));
    }
}

// Copy-make: builds the position after m in `next`. Returns false if m leaves our king in check.
bool make_move(const Position& p, Move m, Position& next) {
    next = p;
    int from = move_from(m), to = move_to(m), flag = move_flag(m);
    int us = p.side, them = us ^ 1;
    int pt = p.board[from] % 6;

    if (next.ep != -1) next.key ^= Z.ep_file[file_of(next.ep)];
    next.ep = -1;
    next.key ^= Z.castle[next.castling];

    if (flag == EP_CAPTURE) next.remove(to + (us == WHITE ? -8 : 8));
    else if (is_capture(m)) next.remove(to);

    next.remove(from);
    next.put(us, is_promotion(m) ? promo_type(m) : pt, to);

    if (flag == KING_CASTLE) { next.remove(to + 1); next.put(us, ROOK, to - 1); }
    if (flag == QUEEN_CASTLE) { next.remove(to - 2); next.put(us, ROOK, to + 1); }

    next.castling &= castle_mask[from] & castle_mask[to];
    next.key ^= Z.castle[next.castling];

    next.halfmove = (pt == PAWN || is_capture(m)) ? 0 : p.halfmove + 1;
    if (us == BLACK) next.fullmove++;
    next.side = them;
    next.key ^= Z.side;
    if (flag == DOUBLE_PUSH) set_ep_if_capturable(next, (from + to) / 2);

    return !attacked(next, lsb(next.pieces[us][KING]), them);
}

// ---------------------------------------------------------------------------------------
// Perft
// ---------------------------------------------------------------------------------------

U64 perft(const Position& p, int depth) {
    MoveList list;
    generate_moves(p, list);
    U64 nodes = 0;
    Position next;
    for (int i = 0; i < list.count; i++) {
        if (!make_move(p, list.moves[i], next)) continue;
#ifndef NDEBUG
        if (next.key != compute_key(next)) { std::fprintf(stderr, "hash mismatch\n"); std::abort(); }
#endif
        nodes += depth <= 1 ? 1 : perft(next, depth - 1);
    }
    return nodes;
}

U64 perft_divide(const Position& p, int depth) {
    MoveList list;
    generate_moves(p, list);
    U64 total = 0;
    Position next;
    for (int i = 0; i < list.count; i++) {
        if (!make_move(p, list.moves[i], next)) continue;
        U64 n = depth <= 1 ? 1 : perft(next, depth - 1);
        std::printf("%s: %llu\n", move_to_uci(list.moves[i]).c_str(), (unsigned long long)n);
        total += n;
    }
    std::printf("\nNodes searched: %llu\n", (unsigned long long)total);
    return total;
}

// ---------------------------------------------------------------------------------------
// Evaluation: material plus a simple centralization term (a placeholder for yours)
// ---------------------------------------------------------------------------------------

const int PIECE_VALUE[6] = {100, 320, 330, 500, 900, 0};

int center_bonus(int sq) {  // 0 in a corner, 12 on the four center squares
    return 14 - (std::abs(2 * file_of(sq) - 7) + std::abs(2 * rank_of(sq) - 7));
}

int evaluate(const Position& p) {  // from the side to move's point of view
    int score[2] = {0, 0};
    for (int c = 0; c < 2; c++) {
        for (int pt = PAWN; pt <= KING; pt++) {
            U64 bb = p.pieces[c][pt];
            while (bb) {
                int sq = pop_lsb(bb);
                int rel_rank = c == WHITE ? rank_of(sq) : 7 - rank_of(sq);
                int s = PIECE_VALUE[pt];
                if (pt == PAWN) s += rel_rank * 5 + (file_of(sq) >= 2 && file_of(sq) <= 5 ? 5 : 0);
                if (pt == KNIGHT) s += center_bonus(sq) * 3;
                if (pt == BISHOP) s += center_bonus(sq) * 2;
                if (pt == QUEEN) s += center_bonus(sq);
                if (pt == KING) s -= center_bonus(sq) * 2;  // keep the king tucked away
                score[c] += s;
            }
        }
    }
    return score[p.side] - score[p.side ^ 1];
}

// ---------------------------------------------------------------------------------------
// Search: negamax alpha-beta + quiescence + iterative deepening (no TT, no pruning)
// ---------------------------------------------------------------------------------------

constexpr int INF = 32000, MATE = 31000, MAX_PLY = 64;

std::atomic<bool> stop_flag{false};
std::chrono::steady_clock::time_point search_start;
long long time_limit_ms = 0;  // 0 = no limit
U64 nodes_searched = 0;
std::vector<U64> history;     // keys of the game so far plus the current search path
Move pv[MAX_PLY][MAX_PLY];
int pv_len[MAX_PLY];

long long elapsed_ms() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - search_start).count();
}

void check_time() {
    if ((nodes_searched & 2047) == 0 && time_limit_ms > 0 && elapsed_ms() >= time_limit_ms) stop_flag = true;
}

bool is_repetition(const Position& p) {
    int n = int(history.size());  // history.back() is p itself
    for (int i = n - 3; i >= 0 && i >= n - 1 - p.halfmove; i -= 2)
        if (history[i] == p.key) return true;
    return false;
}

int mvv_lva(const Position& p, Move m) {
    int victim = move_flag(m) == EP_CAPTURE ? PAWN : p.board[move_to(m)] % 6;
    int attacker = p.board[move_from(m)] % 6;
    return victim * 10 - attacker;
}

void order_moves(const Position& p, MoveList& list, Move first) {
    int scores[256];
    for (int i = 0; i < list.count; i++) {
        Move m = list.moves[i];
        scores[i] = m == first ? 100000
                  : is_capture(m) ? 10000 + mvv_lva(p, m)
                  : is_promotion(m) ? 9000 : 0;
    }
    for (int i = 1; i < list.count; i++) {  // insertion sort, highest first
        Move m = list.moves[i];
        int s = scores[i], j = i - 1;
        while (j >= 0 && scores[j] < s) { list.moves[j + 1] = list.moves[j]; scores[j + 1] = scores[j]; j--; }
        list.moves[j + 1] = m;
        scores[j + 1] = s;
    }
}

int qsearch(const Position& p, int alpha, int beta, int ply) {
    nodes_searched++;
    check_time();
    if (stop_flag) return 0;
    int stand_pat = evaluate(p);
    if (ply >= MAX_PLY - 1) return stand_pat;
    if (stand_pat >= beta) return stand_pat;
    if (stand_pat > alpha) alpha = stand_pat;

    MoveList list;
    generate_moves(p, list);
    order_moves(p, list, 0);
    Position next;
    for (int i = 0; i < list.count; i++) {
        Move m = list.moves[i];
        if (!is_capture(m) && move_flag(m) != PROMO_Q) continue;
        if (!make_move(p, m, next)) continue;
        int score = -qsearch(next, -beta, -alpha, ply + 1);
        if (stop_flag) return 0;
        if (score >= beta) return score;
        if (score > alpha) alpha = score;
    }
    return alpha;
}

int negamax(const Position& p, int depth, int alpha, int beta, int ply, Move pv_move) {
    pv_len[ply] = 0;
    if (ply > 0 && (p.halfmove >= 100 || is_repetition(p))) return 0;
    bool check = in_check(p);
    if (check) depth++;  // check extension
    if (depth <= 0) return qsearch(p, alpha, beta, ply);
    nodes_searched++;
    check_time();
    if (stop_flag) return 0;
    if (ply >= MAX_PLY - 1) return evaluate(p);

    MoveList list;
    generate_moves(p, list);
    order_moves(p, list, pv_move);
    int best = -INF, legal = 0;
    Position next;
    for (int i = 0; i < list.count; i++) {
        Move m = list.moves[i];
        if (!make_move(p, m, next)) continue;
        legal++;
        history.push_back(next.key);
        int score = -negamax(next, depth - 1, -beta, -alpha, ply + 1, 0);
        history.pop_back();
        if (stop_flag) return 0;
        if (score > best) {
            best = score;
            if (score > alpha) {
                alpha = score;
                pv[ply][0] = m;
                for (int k = 0; k < pv_len[ply + 1]; k++) pv[ply][k + 1] = pv[ply + 1][k];
                pv_len[ply] = pv_len[ply + 1] + 1;
                if (alpha >= beta) break;  // beta cutoff
            }
        }
    }
    if (legal == 0) return check ? -MATE + ply : 0;  // checkmate or stalemate
    return best;
}

void search(Position root, int max_depth) {
    nodes_searched = 0;
    Move best_move = 0;
    for (int depth = 1; depth <= max_depth; depth++) {
        int score = negamax(root, depth, -INF, INF, 0, best_move);
        if (stop_flag && depth > 1) break;  // keep the last completed iteration's move
        if (pv_len[0] > 0) best_move = pv[0][0];
        long long t = elapsed_ms();
        std::string sc = std::abs(score) >= MATE - MAX_PLY
            ? "mate " + std::to_string(score > 0 ? (MATE - score + 1) / 2 : -(MATE + score) / 2)
            : "cp " + std::to_string(score);
        std::cout << "info depth " << depth << " score " << sc << " nodes " << nodes_searched
                  << " nps " << (nodes_searched * 1000 / (t + 1)) << " time " << t << " pv";
        for (int k = 0; k < pv_len[0]; k++) std::cout << " " << move_to_uci(pv[0][k]);
        std::cout << std::endl;
        if (stop_flag) break;
    }
    if (best_move == 0) {  // no completed iteration: play any legal move
        MoveList list;
        generate_moves(root, list);
        Position next;
        for (int i = 0; i < list.count; i++)
            if (make_move(root, list.moves[i], next)) { best_move = list.moves[i]; break; }
    }
    std::cout << "bestmove " << (best_move ? move_to_uci(best_move) : "0000") << std::endl;
}

// ---------------------------------------------------------------------------------------
// UCI
// ---------------------------------------------------------------------------------------

Move parse_uci_move(const Position& p, const std::string& s) {
    MoveList list;
    generate_moves(p, list);
    for (int i = 0; i < list.count; i++)
        if (move_to_uci(list.moves[i]) == s) return list.moves[i];
    return 0;
}

int main(int argc, char** argv) {
    init_attacks();
    init_zobrist();
    init_castle_mask();

    if (argc == 4 && std::string(argv[1]) == "perft") {
        perft_divide(parse_fen(argv[2]), std::atoi(argv[3]));
        return 0;
    }

    Position pos = parse_fen(START_FEN);
    history = {pos.key};
    std::thread worker;
    std::string line;
    while (std::getline(std::cin, line)) {
        std::istringstream in(line);
        std::string cmd;
        in >> cmd;
        if (cmd == "uci") {
            std::cout << "id name minichess\nid author DaVinci guide\nuciok" << std::endl;
        } else if (cmd == "isready") {
            std::cout << "readyok" << std::endl;
        } else if (cmd == "ucinewgame") {
            // nothing to clear: no hash table yet
        } else if (cmd == "position") {
            if (worker.joinable()) { stop_flag = true; worker.join(); }
            std::string token, fen;
            in >> token;
            if (token == "startpos") {
                fen = START_FEN;
                in >> token;  // "moves" or nothing
            } else {      // "fen"
                while (in >> token && token != "moves") fen += token + " ";
            }
            pos = parse_fen(fen);
            history = {pos.key};
            while (in >> token) {
                Position next;
                Move m = parse_uci_move(pos, token);
                if (m == 0 || !make_move(pos, m, next)) break;
                pos = next;
                history.push_back(pos.key);
            }
        } else if (cmd == "go") {
            if (worker.joinable()) { stop_flag = true; worker.join(); }
            long long wtime = -1, btime = -1, winc = 0, binc = 0, movetime = -1;
            int depth = MAX_PLY - 1;
            std::string token;
            while (in >> token) {
                if (token == "wtime") in >> wtime;
                else if (token == "btime") in >> btime;
                else if (token == "winc") in >> winc;
                else if (token == "binc") in >> binc;
                else if (token == "movetime") in >> movetime;
                else if (token == "depth") in >> depth;
                else if (token == "perft") { int d; in >> d; perft_divide(pos, d); depth = -1; }
            }
            if (depth < 0) continue;
            long long left = pos.side == WHITE ? wtime : btime, inc = pos.side == WHITE ? winc : binc;
            time_limit_ms = movetime >= 0 ? std::max(1LL, movetime - 10)
                          : left >= 0 ? std::max(10LL, left / 30 + inc * 3 / 4 - 10)
                          : 0;
            stop_flag = false;
            search_start = std::chrono::steady_clock::now();
            worker = std::thread(search, pos, depth);
        } else if (cmd == "stop") {
            stop_flag = true;
            if (worker.joinable()) worker.join();
        } else if (cmd == "quit") {
            stop_flag = true;
            break;
        }
    }
    if (worker.joinable()) worker.join();
    return 0;
}
