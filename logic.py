"""
logic.py - Sudoku CSP engine (AC-3 + backtracking / MAC), BITMASK version.

No web code here. server.py imports these functions and calls them, so the
public signatures and return shapes below are a CONTRACT: keep them as written.
Everything marked "internal" can change freely.

Conventions
-----------
- board   : 9x9 list of lists of ints, 0 = empty cell.  (API format, JSON-ready)
- index   : internal cell id i = r * 9 + c, in 0..80.
- domains : INTERNAL. A flat list of 81 ints. domains[i] is a 9-bit bitmask:
            bit (v - 1) is set  <=>  value v is still possible for cell i.
              given cell with value 5  -> 1 << 4  = 16
              empty cell, all possible -> 0b111111111 = 511 (ALL)
              no candidates left       -> 0   (dead end: board is inconsistent)
- PEERS   : INTERNAL. PEERS[i] = tuple of the 20 indices sharing a row, column,
            or box with cell i.
- log     : list of event dicts (see "Trace events" below), or None to skip logging.

Bit tricks used (all on plain Python ints)
------------------------------------------
  value v -> bit            :  1 << (v - 1)
  has value v?              :  mask & (1 << (v - 1))
  remove value v            :  mask & ~(1 << (v - 1))
  number of candidates      :  mask.bit_count()          (Python 3.10+)
  is singleton?             :  mask != 0 and (mask & (mask - 1)) == 0
  singleton mask -> value   :  mask.bit_length()         (bit 4 -> 5)
  copy all domains          :  domains[:]                (81 ints, cheap)

Trace events (the frontend replays these, one dict per step)
-------------------------------------------------------------
  {"type": "revise",    "xi": [r, c], "xj": [r, c], "removed": v, "domain": [sorted values left in Xi]}
  {"type": "assign",    "cell": [r, c], "value": v}          # singleton domain written to the grid
  {"type": "guess",     "cell": [r, c], "value": v}          # search branch started (AC-3 stalled)
  {"type": "backtrack", "cell": [r, c], "value": v}          # that guess failed and was undone
Cells are lists [r, c] (not tuples, not indices) in events so they serialize
to JSON cleanly. Domains in events are sorted lists of values, NOT masks.

Replay note: after a "backtrack" event the frontend must restore every domain
and cell to what they were just before the matching "guess" event (keep a
stack of snapshots: push on "guess", pop on "backtrack").

Stats (returned by solve / benchmark)
-------------------------------------
  assignments  : times a value was committed to a cell, either by a guess or
                 because AC-3 reduced a cell to a single value. Work done in
                 failed branches is counted too.
  backtracks   : guesses that failed and were undone.
  ac3_removals : values removed from domains by AC-3 (solve only).
"""

import random
import time
from collections import deque

ALL = 0b111111111  # 511: all nine values possible

DIFFICULTY_CLUES = {"easy": 38, "medium": 30, "hard": 25}  # target clues left on the board

# The plain backtracking benchmark has no pruning and can take minutes on a
# nasty puzzle. It gives up after this many value placements so the server
# never hangs; benchmark() then reports solved=False and gave_up=True.
BACKTRACK_NODE_LIMIT = 2_000_000


# ---------------------------------------------------------------------------
# Small helpers (internal)
# ---------------------------------------------------------------------------

def idx(r, c):
    """Return the flat index of cell (r, c)."""
    return r * 9 + c


def cell_of(i):
    """Return [r, c] for flat index i (a list, ready for JSON events)."""
    r, c = divmod(i, 9)
    return [r, c]


def mask_to_values(mask):
    """Return the sorted list of values contained in a bitmask.
    Example: 0b100010010 -> [2, 5, 9]."""
    return [v for v in range(1, 10) if mask & (1 << (v - 1))]


def _is_single(mask):
    """True when exactly one bit is set."""
    return mask != 0 and (mask & (mask - 1)) == 0


def _grid_from_domains(domains):
    """Build the 9x9 grid from a list of SINGLETON masks (bit_length = value)."""
    return [[domains[r * 9 + c].bit_length() for c in range(9)] for r in range(9)]


# ---------------------------------------------------------------------------
# Setup helpers
# ---------------------------------------------------------------------------

def build_peers():
    """Return PEERS: a list of 81 tuples, each holding the 20 peer indices."""
    peers = []
    for i in range(81):
        r, c = divmod(i, 9)
        s = set()
        for k in range(9):
            s.add(r * 9 + k)  # same row
            s.add(k * 9 + c)  # same column
        br, bc = r // 3 * 3, c // 3 * 3
        for dr in range(3):
            for dc in range(3):
                s.add((br + dr) * 9 + bc + dc)  # same 3x3 box
        s.discard(i)
        peers.append(tuple(sorted(s)))
    return peers


PEERS = build_peers()


def init_domains(board):
    """Return the flat list of 81 bitmasks built from the board."""
    domains = []
    for r in range(9):
        for c in range(9):
            v = board[r][c]
            domains.append((1 << (v - 1)) if v else ALL)
    return domains


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def find_conflicts(board):
    """Return a list of [r, c] cells that duplicate a non-zero value with a peer."""
    flat = [v for row in board for v in row]
    bad = set()
    for i in range(81):
        v = flat[i]
        if v == 0:
            continue
        for j in PEERS[i]:
            if flat[j] == v:
                bad.add(i)
                bad.add(j)
    return [cell_of(i) for i in sorted(bad)]


# ---------------------------------------------------------------------------
# Arc consistency
# ---------------------------------------------------------------------------

def revise(domains, xi, xj, log):
    """Remove values from domains[xi] that have no support in domains[xj].
    xi and xj are flat indices. Return True if domains[xi] changed."""
    mj = domains[xj]
    # Constraint is xi != xj. A value v in xi lacks support only when xj's domain
    # is exactly {v}. Anything else leaves xj a different value to pick.
    if _is_single(mj) and domains[xi] & mj:
        domains[xi] &= ~mj
        if log is not None:
            log.append({
                "type": "revise",
                "xi": cell_of(xi),
                "xj": cell_of(xj),
                "removed": mj.bit_length(),
                "domain": mask_to_values(domains[xi]),
            })
        return True
    return False


def ac3(domains, log, queue=None, stats=None):
    """Enforce arc consistency in place on the list `domains`.
    Return False if any domain becomes empty (mask 0), True otherwise.

    `queue` (optional): starting arcs. Default is all 1,620 arcs.
    `stats` (optional): dict whose "ac3_removals" counter is incremented."""
    if queue is None:
        queue = deque((xi, xj) for xi in range(81) for xj in PEERS[xi])
    while queue:
        xi, xj = queue.popleft()
        if revise(domains, xi, xj, log):
            if stats is not None:
                stats["ac3_removals"] += 1
            if domains[xi] == 0:
                return False
            for xk in PEERS[xi]:
                if xk != xj:
                    queue.append((xk, xi))
    return True


# ---------------------------------------------------------------------------
# Search core (internal): MAC = maintain arc consistency while backtracking
# ---------------------------------------------------------------------------

def _record_assigns(before, after, log, stats, skip=None):
    """Count (and log) cells that went from several candidates to exactly one
    between the `before` and `after` domain lists. `skip` is the guessed cell,
    which already has its own "guess" event."""
    for i in range(81):
        if i == skip:
            continue
        if before[i].bit_count() > 1 and after[i].bit_count() == 1:
            stats["assignments"] += 1
            if log is not None:
                log.append({
                    "type": "assign",
                    "cell": cell_of(i),
                    "value": after[i].bit_length(),
                })


def _dfs(domains, log, stats, on_solution):
    """Search from arc-consistent `domains`. Never mutates `domains`.
    `on_solution(domains)` is called with the all-singleton domains of every
    solution found; if it returns True the whole search stops and _dfs returns
    True. Returns False when the search space is exhausted."""
    # MRV: the undecided cell with the fewest candidates.
    best, best_n = -1, 10
    for i in range(81):
        n = domains[i].bit_count()
        if 1 < n < best_n:
            best, best_n = i, n
            if n == 2:
                break
    if best == -1:
        # Every cell is a singleton and the board is arc-consistent, so no two
        # peers share a value: this is a complete valid grid.
        return on_solution(domains)

    mask = domains[best]
    for v in range(1, 10):
        bit = 1 << (v - 1)
        if not mask & bit:
            continue
        child = domains[:]
        child[best] = bit
        stats["assignments"] += 1
        if log is not None:
            log.append({"type": "guess", "cell": cell_of(best), "value": v})
        # Only the arcs pointing into the guessed cell can be affected.
        queue = deque((xk, best) for xk in PEERS[best])
        if ac3(child, log, queue, stats):
            _record_assigns(domains, child, log, stats, skip=best)
            if _dfs(child, log, stats, on_solution):
                return True
        stats["backtracks"] += 1
        if log is not None:
            log.append({"type": "backtrack", "cell": cell_of(best), "value": v})
    return False


def _solve_core(board, log):
    """Shared by solve() and benchmark(). Return (solved, solution, stats)."""
    stats = {"assignments": 0, "backtracks": 0, "ac3_removals": 0}
    domains = init_domains(board)
    before = domains[:]
    if not ac3(domains, log, None, stats):
        return False, None, stats
    _record_assigns(before, domains, log, stats)

    found = []

    def on_solution(d):
        found.append(d[:])
        return True

    if _dfs(domains, log, stats, on_solution):
        return True, _grid_from_domains(found[0]), stats
    return False, None, stats


def _count_from_domains(domains, limit):
    """Count solutions from arc-consistent domains, stopping at `limit`."""
    if limit <= 0:
        return 0
    count = [0]

    def on_solution(d):
        count[0] += 1
        return count[0] >= limit

    _dfs(domains, None, {"assignments": 0, "backtracks": 0, "ac3_removals": 0}, on_solution)
    return count[0]


# ---------------------------------------------------------------------------
# Solving (hybrid MAC: AC-3 + backtracking)
# ---------------------------------------------------------------------------

def solve(board):
    """Solve the board. Return a dict:
        {
          "solved":   bool,
          "solution": 9x9 board or None,
          "log":      list of trace events,
          "stats":    {"assignments": int, "backtracks": int, "ac3_removals": int}
        }
    Does NOT modify the input board. If the board is unsolvable, "log" still
    holds the events up to the point of failure."""
    log = []
    solved, solution, stats = _solve_core(board, log)
    return {"solved": solved, "solution": solution, "log": log, "stats": stats}


def count_solutions(board, limit=2):
    """Return the number of solutions, stopping once `limit` is reached
    (so the result is 0, 1, ..., limit)."""
    domains = init_domains(board)
    if not ac3(domains, None, None, None):
        return 0
    return _count_from_domains(domains, limit)


def validate(board):
    """Return {"conflicts": [[r, c], ...], "status": one of
    "conflict" | "unsolvable" | "unique" | "multiple"}."""
    conflicts = find_conflicts(board)
    if conflicts:
        return {"conflicts": conflicts, "status": "conflict"}

    domains = init_domains(board)
    if not ac3(domains, None, None, None):
        return {"conflicts": [], "status": "unsolvable"}

    # Passing AC-3 does NOT prove solvability, so search for real.
    n = _count_from_domains(domains, 2)
    status = {0: "unsolvable", 1: "unique"}.get(n, "multiple")
    return {"conflicts": [], "status": status}


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------

def generate_full_grid():
    """Return a complete valid 9x9 grid (list of lists)."""
    rows = [0] * 9
    cols = [0] * 9
    boxes = [0] * 9
    grid = [[0] * 9 for _ in range(9)]

    # Seeding the first row with a random permutation removes a lot of dead ends.
    first = list(range(1, 10))
    random.shuffle(first)
    for c, v in enumerate(first):
        bit = 1 << (v - 1)
        grid[0][c] = v
        rows[0] |= bit
        cols[c] |= bit
        boxes[c // 3] |= bit

    def fill(pos):
        if pos == 81:
            return True
        r, c = divmod(pos, 9)
        b = r // 3 * 3 + c // 3
        avail = ALL & ~(rows[r] | cols[c] | boxes[b])
        vals = mask_to_values(avail)
        random.shuffle(vals)
        for v in vals:
            bit = 1 << (v - 1)
            grid[r][c] = v
            rows[r] |= bit
            cols[c] |= bit
            boxes[b] |= bit
            if fill(pos + 1):
                return True
            grid[r][c] = 0
            rows[r] &= ~bit
            cols[c] &= ~bit
            boxes[b] &= ~bit
        return False

    fill(9)  # row 0 is already placed
    return grid


def generate(difficulty="medium", unique=True):
    """Return a puzzle board for difficulty in {"easy", "medium", "hard"}.

    Blanks cells of a random full grid, one at a time in random order, until the
    target clue count is reached. With unique=True a blanking is undone when it
    would leave more than one solution, so very low targets ("hard") can end a
    few clues above the target when no more cells can be removed safely."""
    if difficulty not in DIFFICULTY_CLUES:
        raise ValueError(
            "difficulty must be one of: " + ", ".join(DIFFICULTY_CLUES)
        )
    target = DIFFICULTY_CLUES[difficulty]
    board = generate_full_grid()

    order = list(range(81))
    random.shuffle(order)
    clues = 81
    for i in order:
        if clues <= target:
            break
        r, c = divmod(i, 9)
        saved = board[r][c]
        board[r][c] = 0
        if unique and count_solutions(board, 2) != 1:
            board[r][c] = saved  # removing it made the puzzle ambiguous
        else:
            clues -= 1
    return board


# ---------------------------------------------------------------------------
# Benchmark (for the report table)
# ---------------------------------------------------------------------------

class _GiveUp(Exception):
    """Raised inside the plain backtracking benchmark when the node limit is hit."""


def _plain_backtrack(board):
    """Plain backtracking: first empty cell in row-major order, values ascending,
    no AC-3 and no MRV. Return (solved, stats, gave_up)."""
    rows = [0] * 9
    cols = [0] * 9
    boxes = [0] * 9
    empties = []
    stats = {"assignments": 0, "backtracks": 0}

    for r in range(9):
        for c in range(9):
            v = board[r][c]
            if v == 0:
                empties.append((r, c))
                continue
            bit = 1 << (v - 1)
            b = r // 3 * 3 + c // 3
            if (rows[r] | cols[c] | boxes[b]) & bit:
                return False, stats, False  # direct conflict among the givens
            rows[r] |= bit
            cols[c] |= bit
            boxes[b] |= bit

    def rec(k):
        if k == len(empties):
            return True
        r, c = empties[k]
        b = r // 3 * 3 + c // 3
        avail = ALL & ~(rows[r] | cols[c] | boxes[b])
        while avail:
            bit = avail & -avail  # lowest candidate first
            avail ^= bit
            stats["assignments"] += 1
            if stats["assignments"] > BACKTRACK_NODE_LIMIT:
                raise _GiveUp
            rows[r] |= bit
            cols[c] |= bit
            boxes[b] |= bit
            if rec(k + 1):
                return True
            rows[r] &= ~bit
            cols[c] &= ~bit
            boxes[b] &= ~bit
            stats["backtracks"] += 1
        return False

    try:
        return rec(0), stats, False
    except _GiveUp:
        return False, stats, True


def benchmark(board):
    """Time three strategies on the same board. Return:
        {
          "ac3_only":      {"time_ms": float, "solved": bool, "assignments": int, "backtracks": int},
          "backtrack_only":{"time_ms": float, "solved": bool, "assignments": int, "backtracks": int,
                            "gave_up": bool},
          "ac3_plus_bt":   {"time_ms": float, "solved": bool, "assignments": int, "backtracks": int},
        }
    "gave_up" is True when plain backtracking hit BACKTRACK_NODE_LIMIT.
    Note: ac3_plus_bt also uses the MRV cell order, plain backtracking does not."""
    # --- AC-3 only: propagate, never guess ---
    start = time.perf_counter()
    stats = {"assignments": 0, "backtracks": 0, "ac3_removals": 0}
    domains = init_domains(board)
    before = domains[:]
    ok = ac3(domains, None, None, stats)
    if ok:
        _record_assigns(before, domains, None, stats)
    solved = ok and all(_is_single(m) for m in domains)
    t_ac3 = (time.perf_counter() - start) * 1000
    ac3_row = {
        "time_ms": round(t_ac3, 3),
        "solved": solved,
        "assignments": stats["assignments"],
        "backtracks": 0,
    }

    # --- Plain backtracking: no AC-3 ---
    start = time.perf_counter()
    bt_solved, bt_stats, gave_up = _plain_backtrack(board)
    t_bt = (time.perf_counter() - start) * 1000
    bt_row = {
        "time_ms": round(t_bt, 3),
        "solved": bt_solved,
        "assignments": bt_stats["assignments"],
        "backtracks": bt_stats["backtracks"],
        "gave_up": gave_up,
    }

    # --- AC-3 + backtracking (MAC), logging off so only the algorithm is timed ---
    start = time.perf_counter()
    mac_solved, _, mac_stats = _solve_core(board, None)
    t_mac = (time.perf_counter() - start) * 1000
    mac_row = {
        "time_ms": round(t_mac, 3),
        "solved": mac_solved,
        "assignments": mac_stats["assignments"],
        "backtracks": mac_stats["backtracks"],
    }

    return {"ac3_only": ac3_row, "backtrack_only": bt_row, "ac3_plus_bt": mac_row}
