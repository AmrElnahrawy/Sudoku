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
- log     : list of event dicts (see "Trace events" below).

Bit tricks you will need (all on plain Python ints)
---------------------------------------------------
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
"""

ALL = 0b111111111  # 511: all nine values possible

DIFFICULTY_CLUES = {"easy": 38, "medium": 30, "hard": 25}  # clues left on the board


# ---------------------------------------------------------------------------
# Small helpers (internal)
# ---------------------------------------------------------------------------

def idx(r, c):
    """Return the flat index of cell (r, c)."""
    # TODO: return r * 9 + c.
    pass


def cell_of(i):
    """Return [r, c] for flat index i (a list, ready for JSON events)."""
    # TODO: divmod(i, 9) as a list.
    pass


def mask_to_values(mask):
    """Return the sorted list of values contained in a bitmask.
    Example: 0b100010010 -> [2, 5, 9]."""
    # TODO:
    # - Loop v from 1 to 9 and keep v when bit (v - 1) is set.
    # - Used ONLY when writing log events and building the final grid;
    #   the search itself should never need this.
    pass


# ---------------------------------------------------------------------------
# Setup helpers
# ---------------------------------------------------------------------------

def build_peers():
    """Return PEERS: a list of 81 tuples, each holding the 20 peer indices."""
    # TODO:
    # - For every cell, collect the other cells in the same row, same column,
    #   and same 3x3 box (use index = r * 9 + c).
    # - Remove the cell itself. Each tuple must have exactly 20 entries.
    # - Compute this ONCE at module level (PEERS = build_peers()) and reuse it
    #   everywhere; never rebuild it per call.
    pass


def init_domains(board):
    """Return the flat list of 81 bitmasks built from the board."""
    # TODO:
    # - Given cell (value != 0)  -> mask with only that value's bit set.
    # - Empty cell (value == 0)  -> ALL (511).
    # - This is the "initial domain reduction" step from the spec.
    # - Do NOT prune by peers here; that is AC-3's job (so the log can show it).
    pass


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def find_conflicts(board):
    """Return a list of [r, c] cells that duplicate a non-zero value with a peer."""
    # TODO:
    # - For every non-empty cell, check whether any peer holds the same value.
    # - If so, include BOTH cells of the clash (no duplicates in the result list).
    # - Empty cells (0) never conflict.
    # - Works on the plain board (not on domains). Used for the per-entry
    #   highlighting AND as the first validation step.
    # - Return plain lists [r, c], not tuples or indices.
    pass


# ---------------------------------------------------------------------------
# Arc consistency
# ---------------------------------------------------------------------------

def revise(domains, xi, xj, log):
    """Remove values from domains[xi] that have no support in domains[xj].
    xi and xj are flat indices. Return True if domains[xi] changed."""
    # TODO:
    # - The constraint is "xi != xj". A value v in xi has support unless
    #   domains[xj] is EXACTLY the single bit of v.
    # - So: if domains[xj] is a singleton and that bit is set in domains[xi],
    #   clear it from domains[xi] (one AND with the inverted bit). Nothing else
    #   can ever be removed by this arc.
    # - When removing, append a "revise" event to log: xi/xj converted with
    #   cell_of, the removed value (domains[xj].bit_length()), and the NEW
    #   domain of xi via mask_to_values.
    # - Return whether anything was removed.
    pass


def ac3(domains, log, queue=None):
    """Enforce arc consistency in place on the list `domains`.
    Return False if any domain becomes empty (mask 0), True otherwise."""
    # TODO:
    # - If queue is None, start with ALL arcs (xi, xj) for every cell xi and every
    #   peer xj in PEERS[xi] (81 * 20 = 1,620 ordered pairs). Use collections.deque.
    # - Pop (xi, xj); if revise(domains, xi, xj, log) removed something:
    #     * if domains[xi] == 0 -> return False
    #     * otherwise re-enqueue (xk, xi) for every xk in PEERS[xi] except xj.
    # - Return True when the queue is empty.
    # - The optional `queue` parameter lets the search re-run AC-3 after a guess,
    #   seeded only with the arcs (xk, guessed_cell) for its peers, which is much
    #   faster than all 1,620 arcs.
    pass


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
    Must NOT modify the input board."""
    # TODO:
    # 1. Build domains with init_domains, run ac3. If it returns False ->
    #    solved False, solution None.
    # 2. A cell is "decided" when its mask is a singleton. Log an "assign" event
    #    for each newly decided cell (value = mask.bit_length()).
    #    Spec's loop: AC-3 already propagates singletons through the queue, so
    #    one run reaches the fixed point; the "assign" events are for display.
    # 3. If every mask is a singleton -> solved. If any mask is 0 -> fail.
    # 4. Otherwise AC-3 has stalled: pick the undecided cell with the FEWEST
    #    candidates (MRV, using bit_count). For each of its values in a FIXED
    #    ascending order (reproducible runs):
    #       - copy domains with domains[:], set that cell's mask to the single
    #         bit, log a "guess" event, run ac3 with a queue seeded from that cell,
    #       - recurse; on failure log a "backtrack" event and try the next value.
    # 5. Count assignments / backtracks / removals in `stats`.
    # 6. Build the final 9x9 grid from the singleton masks (bit_length).
    pass


def count_solutions(board, limit=2):
    """Return the number of solutions, stopping once `limit` is reached
    (so the result is 0, 1, ..., limit)."""
    # TODO:
    # - Same search as solve(), but do NOT stop at the first solution:
    #   keep a counter and abort the whole search when it reaches `limit`.
    # - No logging: pass a throwaway list to ac3, or add a flag that skips
    #   building events (building events is wasted work here).
    # - Must work on an empty board (returns `limit` quickly) and on unsolvable
    #   boards (returns 0).
    # - Does not modify the input board.
    pass


def validate(board):
    """Return {"conflicts": [[r, c], ...], "status": one of
    "conflict" | "unsolvable" | "unique" | "multiple"}."""
    # TODO:
    # 1. conflicts = find_conflicts(board). If non-empty -> status "conflict".
    # 2. Otherwise build domains + run ac3 with a throwaway log.
    #    If it returns False -> status "unsolvable" (quick reject).
    # 3. Otherwise n = count_solutions(board, limit=2):
    #       0 -> "unsolvable", 1 -> "unique", 2 -> "multiple".
    # 4. "conflicts" is always present (empty list when there are none).
    # - Remember: passing AC-3 does NOT prove solvability; step 3 is required.
    pass


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------

def generate_full_grid():
    """Return a complete valid 9x9 grid (list of lists)."""
    # TODO:
    # - Randomized backtracking: fill cells in order; for each cell try the
    #   values 1..9 in SHUFFLED order, skipping those already used.
    # - Bitmask tip: keep 27 "used digits" masks (9 rows, 9 columns, 9 boxes).
    #   Candidates for a cell = ALL & ~(row_used | col_used | box_used).
    #   Place = OR the bit into the three masks; undo = AND with the inverted bit.
    # - Backtrack when a cell has no candidates.
    # - (Tip: seeding the first row with a random permutation speeds it up.)
    pass


def generate(difficulty="medium", unique=True):
    """Return a puzzle board for difficulty in {"easy", "medium", "hard"}."""
    # TODO:
    # - Start from generate_full_grid().
    # - Visit all 81 cells in random order and try blanking each one, until the
    #   number of remaining clues reaches DIFFICULTY_CLUES[difficulty]
    #   (or no more cells can be removed).
    # - If unique is True: after blanking a cell, run count_solutions(board, 2);
    #   if it is not exactly 1, put the value back.
    # - Removing cells from a valid full grid always keeps the puzzle solvable.
    # - Raise ValueError for an unknown difficulty.
    pass


# ---------------------------------------------------------------------------
# Benchmark (for the report table)
# ---------------------------------------------------------------------------

def benchmark(board):
    """Time three strategies on the same board. Return:
        {
          "ac3_only":      {"time_ms": float, "solved": bool, "assignments": int, "backtracks": int},
          "backtrack_only":{"time_ms": float, "solved": bool, "assignments": int, "backtracks": int},
          "ac3_plus_bt":   {"time_ms": float, "solved": bool, "assignments": int, "backtracks": int},
        }
    """
    # TODO:
    # - ac3_only: init domains, run ac3, NO guessing. "solved" is True only if
    #   every mask ends up a singleton (often False on hard puzzles).
    # - backtrack_only: plain recursive backtracking WITHOUT AC-3 (a separate
    #   simple solver). Use the same bitmask representation for the used-digit
    #   masks so the timings compare ALGORITHMS, not data structures.
    #   Count assignments and backtracks.
    # - ac3_plus_bt: your solve() from above (use the stats from its result).
    # - Time with time.perf_counter(); report milliseconds.
    # - Each strategy must start from a fresh copy of the board.
    pass
