// Tests the SEE function from chapter 11 against minichess. Build:
//   clang++ -O1 -std=c++20 -o see_test see_test.cpp && ./see_test
#define main minichess_main
#include "minichess.cpp"
#undef main

U64 attackers_to(const Position& p, int sq, U64 occ) {
    return (pawn_attacks[BLACK][sq] & p.pieces[WHITE][PAWN])
         | (pawn_attacks[WHITE][sq] & p.pieces[BLACK][PAWN])
         | (knight_attacks[sq] & (p.pieces[WHITE][KNIGHT] | p.pieces[BLACK][KNIGHT]))
         | (king_attacks[sq]   & (p.pieces[WHITE][KING]   | p.pieces[BLACK][KING]))
         | (bishop_attacks(sq, occ) & (p.pieces[0][BISHOP] | p.pieces[1][BISHOP] | p.pieces[0][QUEEN] | p.pieces[1][QUEEN]))
         | (rook_attacks(sq, occ)   & (p.pieces[0][ROOK]   | p.pieces[1][ROOK]   | p.pieces[0][QUEEN] | p.pieces[1][QUEEN]));
}

// ---- the function exactly as printed in chapter 11 ----
const int SEE_VALUE[6] = {100, 300, 300, 500, 900, 20000};

int see(const Position& p, Move m) {
    int from = move_from(m), to = move_to(m);
    int gain[32], d = 0;
    U64 occ = p.occ[WHITE] | p.occ[BLACK];
    U64 bishops = p.pieces[0][BISHOP] | p.pieces[1][BISHOP] | p.pieces[0][QUEEN] | p.pieces[1][QUEEN];
    U64 rooks   = p.pieces[0][ROOK]   | p.pieces[1][ROOK]   | p.pieces[0][QUEEN] | p.pieces[1][QUEEN];
    U64 attackers = attackers_to(p, to, occ);
    int side = p.side;
    int victim = move_flag(m) == EP_CAPTURE ? PAWN : (p.board[to] == NO_PIECE ? -1 : p.board[to] % 6);
    gain[0] = victim < 0 ? 0 : SEE_VALUE[victim];
    int piece = p.board[from] % 6;
    U64 from_bb = 1ULL << from;
    while (true) {
        d++;
        gain[d] = SEE_VALUE[piece] - gain[d - 1];
        if (std::max(-gain[d - 1], gain[d]) < 0) break;
        attackers &= ~from_bb;
        occ &= ~from_bb;
        attackers |= (bishop_attacks(to, occ) & bishops) | (rook_attacks(to, occ) & rooks);
        attackers &= occ;
        side ^= 1;
        U64 ours = attackers & p.occ[side];
        if (!ours) break;
        for (piece = PAWN; piece <= KING; piece++) {
            U64 bb = ours & p.pieces[side][piece];
            if (bb) { from_bb = bb & -bb; break; }
        }
    }
    while (--d) gain[d - 1] = -std::max(-gain[d - 1], gain[d]);
    return gain[0];
}
// --------------------------------------------------------

int main() {
    init_attacks(); init_zobrist(); init_castle_mask();
    struct Case { const char* fen; const char* move; int expected; } cases[] = {
        {"4k3/8/8/3p4/8/8/8/3RK3 w - - 0 1", "d1d5", 100},
        {"4k3/8/2p5/3p4/8/8/8/3RK3 w - - 0 1", "d1d5", -400},
        {"4k3/8/2p5/3p4/4P3/8/8/4K3 w - - 0 1", "e4d5", 0},
        {"4k3/3r4/8/3p4/8/8/3R4/3RK3 w - - 0 1", "d2d5", 100},
        {"4k3/8/8/3n4/8/4P3/8/3QK3 w - - 0 1", "d1d5", 300},
        {"4k3/8/2p5/3n4/8/4P3/8/3QK3 w - - 0 1", "d1d5", -600},
    };
    int failures = 0;
    for (auto& c : cases) {
        Position p = parse_fen(c.fen);
        Move m = parse_uci_move(p, c.move);
        int got = m ? see(p, m) : 99999;
        std::printf("%-45s %s  SEE %5d  expected %5d  %s\n", c.fen, c.move, got, c.expected, got == c.expected ? "ok" : "FAIL");
        failures += got != c.expected;
    }
    return failures;
}
