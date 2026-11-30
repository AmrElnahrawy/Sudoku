"""
server.py - thin Flask connector between index.html and logic.py.

Run:   pip install flask
       python server.py
Open:  http://127.0.0.1:5000

The server is stateless: every request carries the full board.
All Sudoku rules live in logic.py; nothing here knows how to solve anything.
"""

import os
import time

from flask import Flask, jsonify, request, send_from_directory

import logic

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=None)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class BadRequest(Exception):
    """Raised for malformed client input; turned into a 400 JSON response."""


def parse_board(payload):
    """Validate the shape of payload['board'] and return a clean 9x9 int list.

    Accepts only a 9x9 list of ints in 0..9 (0 = empty). Booleans, floats,
    strings, and ragged rows are rejected, so logic.py can trust its input.
    """
    if not isinstance(payload, dict) or "board" not in payload:
        raise BadRequest("Request body must be JSON with a 'board' field.")

    raw = payload["board"]
    if not isinstance(raw, list) or len(raw) != 9:
        raise BadRequest("'board' must be a list of 9 rows.")

    board = []
    for r, row in enumerate(raw):
        if not isinstance(row, list) or len(row) != 9:
            raise BadRequest(f"Row {r} must be a list of 9 values.")
        clean = []
        for c, v in enumerate(row):
            # bool is a subclass of int in Python, so exclude it explicitly
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 9:
                raise BadRequest(f"Cell ({r}, {c}) must be an integer from 0 to 9.")
            clean.append(v)
        board.append(clean)
    return board


def get_json():
    payload = request.get_json(silent=True)
    if payload is None:
        raise BadRequest("Request body must be valid JSON.")
    return payload


@app.errorhandler(BadRequest)
def handle_bad_request(err):
    return jsonify({"error": str(err)}), 400


@app.errorhandler(Exception)
def handle_unexpected(err):
    # Keeps the frontend from receiving an HTML traceback page.
    # NotImplementedError / TypeError here usually means a logic.py stub
    # is still empty (returns None).
    app.logger.exception("Unhandled error")
    return jsonify({"error": f"{type(err).__name__}: {err}"}), 500


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@app.get("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

@app.post("/api/generate")
def api_generate():
    """Body: {"difficulty": "easy" | "medium" | "hard", "unique": true}
    Returns: {"board": 9x9, "difficulty": str, "clues": int}"""
    payload = get_json()
    difficulty = payload.get("difficulty", "medium")
    unique = payload.get("unique", True)

    if difficulty not in logic.DIFFICULTY_CLUES:
        raise BadRequest(
            "difficulty must be one of: " + ", ".join(logic.DIFFICULTY_CLUES)
        )
    if not isinstance(unique, bool):
        raise BadRequest("'unique' must be true or false.")

    board = logic.generate(difficulty, unique=unique)
    clues = sum(1 for row in board for v in row if v != 0)
    return jsonify({"board": board, "difficulty": difficulty, "clues": clues})


@app.post("/api/validate")
def api_validate():
    """Body: {"board": 9x9}
    Returns: {"conflicts": [[r, c], ...],
              "status": "conflict" | "unsolvable" | "unique" | "multiple"}"""
    board = parse_board(get_json())
    result = logic.validate(board)
    return jsonify(
        {"conflicts": result["conflicts"], "status": result["status"]}
    )


@app.post("/api/solve")
def api_solve():
    """Body: {"board": 9x9}
    Returns: {"status": "conflict" | "unsolvable" | "unique" | "multiple",
              "conflicts": [[r, c], ...],
              "solved": bool,
              "solution": 9x9 | null,
              "log": [trace events],
              "stats": {...},
              "elapsed_ms": float}

    If the board has direct conflicts, or validation says it is unsolvable,
    the solver is skipped and solved is false.
    """
    board = parse_board(get_json())

    check = logic.validate(board)
    status = check["status"]
    response = {
        "status": status,
        "conflicts": check["conflicts"],
        "solved": False,
        "solution": None,
        "log": [],
        "stats": {},
        "elapsed_ms": 0.0,
    }

    if status in ("conflict", "unsolvable"):
        return jsonify(response)

    start = time.perf_counter()
    result = logic.solve(board)
    response["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 3)

    response["solved"] = bool(result["solved"])
    response["solution"] = result["solution"]
    response["log"] = result["log"]
    response["stats"] = result["stats"]
    return jsonify(response)


@app.post("/api/benchmark")
def api_benchmark():
    """Body: {"board": 9x9}
    Returns: {"ac3_only": {...}, "backtrack_only": {...}, "ac3_plus_bt": {...}}
    Refuses boards with direct conflicts, since timings would be meaningless."""
    board = parse_board(get_json())

    conflicts = logic.find_conflicts(board)
    if conflicts:
        return jsonify({"error": "Board has conflicts.", "conflicts": conflicts}), 400

    return jsonify(logic.benchmark(board))


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
