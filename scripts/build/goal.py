#!/usr/bin/env python3
"""Persistent goal contract with a binary judge (Codex/Claude /goal parity).

A goal is an objective plus measurable gates (shell commands that must exit
0). The agent works turns; after each turn it runs ``judge`` which executes
every gate and records PASS/FAIL with evidence. State lives in SQLite next to
this script, so a goal survives closed terminals and ``pause``/``resume``.

Usage:
    python scripts/goal.py set "objective..." --gate "cmd 1" [--gate "cmd 2"...]
    python scripts/goal.py status
    python scripts/goal.py judge [--turn-note "what changed"]
    python scripts/goal.py pause | resume | clear
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path


DB_PATH = Path(__file__).resolve().parent / "goal.sqlite3"
MAX_OBJECTIVE_CHARS = 4000


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB_PATH)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS goal ("
        "id INTEGER PRIMARY KEY CHECK (id = 1), objective TEXT NOT NULL, "
        "gates TEXT NOT NULL, state TEXT NOT NULL, created_at REAL NOT NULL, "
        "updated_at REAL NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS turns ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, "
        "verdict TEXT NOT NULL, note TEXT NOT NULL, evidence TEXT NOT NULL)"
    )
    return connection


def _load(connection: sqlite3.Connection) -> dict | None:
    row = connection.execute(
        "SELECT objective, gates, state, created_at, updated_at FROM goal WHERE id = 1"
    ).fetchone()
    if row is None:
        return None
    return {
        "objective": row[0],
        "gates": json.loads(row[1]),
        "state": row[2],
        "created_at": row[3],
        "updated_at": row[4],
    }


def cmd_set(objective: str, gates: list[str]) -> int:
    if not objective.strip():
        print("Refusing empty objective.", file=sys.stderr)
        return 2
    if len(objective) > MAX_OBJECTIVE_CHARS:
        print(f"Objective exceeds {MAX_OBJECTIVE_CHARS} characters.", file=sys.stderr)
        return 2
    if not gates:
        print("A goal needs at least one measurable gate.", file=sys.stderr)
        return 2
    now = time.time()
    connection = _connect()
    connection.execute("DELETE FROM turns")
    connection.execute(
        "INSERT OR REPLACE INTO goal (id, objective, gates, state, created_at, updated_at)"
        " VALUES (1, ?, ?, 'active', ?, ?)",
        (objective, json.dumps(gates), now, now),
    )
    connection.commit()
    connection.close()
    print(f"GOAL SET ({len(gates)} gates). State: active.")
    return 0


def cmd_status() -> int:
    connection = _connect()
    goal = _load(connection)
    if goal is None:
        print("No active goal. Use: python scripts/goal.py set \"objective\" --gate \"cmd\"")
        connection.close()
        return 1
    turns = connection.execute(
        "SELECT COUNT(*), SUM(verdict = 'PASS') FROM turns"
    ).fetchone()
    last = connection.execute(
        "SELECT at, verdict, note FROM turns ORDER BY id DESC LIMIT 1"
    ).fetchone()
    connection.close()
    elapsed = time.time() - goal["created_at"]
    print(f"Objective: {goal['objective']}")
    print(f"State: {goal['state']} | Turns: {turns[0]} "
          f"(pass: {turns[1] or 0}) | Elapsed: {elapsed:.0f}s")
    print("Gates:")
    for gate in goal["gates"]:
        print(f"  - {gate}")
    if last is not None:
        print(f"Last turn: {last[1]} ({time.strftime('%H:%M:%S', time.localtime(last[0]))}) {last[2]}")
    return 0 if goal["state"] == "active" else 1


def _run_gate(gate: str) -> tuple[bool, str]:
    try:
        completed = subprocess.run(
            gate, shell=True, capture_output=True, text=True, timeout=600,
            cwd=Path(__file__).resolve().parent.parent,
        )
    except subprocess.TimeoutExpired:
        return False, "TIMEOUT after 600s"
    tail = (completed.stdout + completed.stderr).strip().splitlines()[-5:]
    evidence = "\n".join(tail) if tail else "(no output)"
    return completed.returncode == 0, f"exit={completed.returncode}\n{evidence}"


def cmd_judge(note: str) -> int:
    connection = _connect()
    goal = _load(connection)
    if goal is None:
        print("No active goal to judge.", file=sys.stderr)
        connection.close()
        return 2
    if goal["state"] != "active":
        print(f"Goal is {goal['state']}; resume it first.", file=sys.stderr)
        connection.close()
        return 2
    results: list[str] = []
    failed = False
    for gate in goal["gates"]:
        passed, evidence = _run_gate(gate)
        results.append(f"{'PASS' if passed else 'FAIL'} :: {gate}\n{evidence}")
        if not passed:
            failed = True
    verdict = "FAIL" if failed else "PASS"
    connection.execute(
        "INSERT INTO turns (at, verdict, note, evidence) VALUES (?, ?, ?, ?)",
        (time.time(), verdict, note, "\n---\n".join(results)),
    )
    if verdict == "PASS":
        connection.execute(
            "UPDATE goal SET state = 'done', updated_at = ? WHERE id = 1", (time.time(),)
        )
    else:
        connection.execute("UPDATE goal SET updated_at = ? WHERE id = 1", (time.time(),))
    connection.commit()
    connection.close()
    print(f"JUDGE: {verdict}")
    for entry in results:
        print(entry)
        print("---")
    if verdict == "PASS":
        print("Goal complete and demonstrated.")
    else:
        print("Goal NOT met. Start the next turn immediately: fix, then judge again.")
    return 0 if verdict == "PASS" else 1


def _set_state(state: str) -> int:
    connection = _connect()
    if _load(connection) is None:
        print("No goal stored.", file=sys.stderr)
        connection.close()
        return 2
    connection.execute("UPDATE goal SET state = ?, updated_at = ? WHERE id = 1", (state, time.time()))
    connection.commit()
    connection.close()
    print(f"Goal {state}.")
    return 0


def cmd_clear() -> int:
    connection = _connect()
    connection.execute("DELETE FROM turns")
    connection.execute("DELETE FROM goal WHERE id = 1")
    connection.commit()
    connection.close()
    print("Goal cleared.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    setter = sub.add_parser("set", help="Define the objective and its gates")
    setter.add_argument("objective")
    setter.add_argument("--gate", action="append", default=[], dest="gates")
    judger = sub.add_parser("judge", help="Run every gate, record PASS/FAIL")
    judger.add_argument("--turn-note", default="")
    sub.add_parser("status", help="Show state, turns, elapsed, last verdict")
    sub.add_parser("pause", help="Suspend the loop without losing state")
    sub.add_parser("resume", help="Reactivate a paused goal")
    sub.add_parser("clear", aliases=["stop", "cancel"],
                   help="Drop the goal and its history (aliases: stop, cancel)")
    args = parser.parse_args(argv)
    if args.command == "set":
        return cmd_set(args.objective, args.gates)
    if args.command == "status":
        return cmd_status()
    if args.command == "judge":
        return cmd_judge(args.turn_note)
    if args.command in ("pause", "resume"):
        return _set_state("paused" if args.command == "pause" else "active")
    if args.command in ("clear", "stop", "cancel"):
        return cmd_clear()
    parser.error(f"unknown command {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
