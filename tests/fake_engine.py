"""A tiny scripted UCI engine that stands in for Patricia in the wrapper tests.

Behaviour is set by environment variables (inherited from the test through davinci.py):
    FAKE_LOG   file to append every command received to
    FAKE_MODE  normal | crash (exit on go) | illegal (bestmove is illegal) | hang (never answers go)

On `go`, it reports MultiPV lines for the first N legal moves in UCI-string order, with
scores 100, 90, 80, ... centipawns, preceded by one bogus lowerbound line that must be
ignored, then plays the first of them.
"""

import os
import sys

import chess

log = open(os.environ["FAKE_LOG"], "a") if os.environ.get("FAKE_LOG") else None
mode = os.environ.get("FAKE_MODE", "normal")


def out(line):
    print(line, flush=True)


def parse_position(tokens):
    if tokens[1] == "startpos":
        board, rest = chess.Board(), tokens[2:]
    else:
        end = tokens.index("moves") if "moves" in tokens else len(tokens)
        board, rest = chess.Board(" ".join(tokens[2:end])), tokens[end:]
    for uci in rest[1:]:
        board.push_uci(uci)
    return board


board = chess.Board()
multipv = 1
pending = None  # best move of a running `go infinite`

for raw in sys.stdin:
    line = raw.strip()
    if log:
        log.write(line + "\n")
        log.flush()
    tokens = line.split()
    if not tokens:
        continue
    cmd = tokens[0]
    if cmd == "uci":
        out("id name Fake")
        out("option name Hash type spin default 16 min 1 max 1024")
        out("option name Threads type spin default 1 min 1 max 64")
        out("option name MultiPV type spin default 1 min 1 max 255")
        out("option name Skill_Level type spin default 21 min 1 max 21")
        out("option name Move_Overhead type spin default 50 min 0 max 5000")
        out("option name SyzygyPath type string default <empty>")
        out("uciok")
    elif cmd == "isready":
        out("readyok")
    elif cmd == "setoption" and line.lower().startswith("setoption name multipv value"):
        multipv = int(tokens[-1])
    elif cmd == "position":
        board = parse_position(tokens)
    elif cmd == "go":
        if mode == "crash":
            sys.exit(1)
        if mode == "hang":
            continue
        moves = sorted(board.legal_moves, key=lambda m: m.uci())[:multipv]
        out(f"info multipv 1 depth 5 score cp 999 lowerbound pv {moves[-1].uci()}")
        for i, move in enumerate(moves):
            out(f"info multipv {i + 1} depth 6 score cp {100 - 10 * i} nodes 100 pv {move.uci()}")
        if "infinite" in tokens:
            pending = moves[0].uci()
            continue
        out("bestmove " + ("e2e5" if mode == "illegal" else moves[0].uci()))
    elif cmd == "stop" and pending:
        out(f"bestmove {pending}")
        pending = None
    elif cmd == "quit":
        break
