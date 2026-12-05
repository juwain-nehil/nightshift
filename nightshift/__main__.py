"""Command-line entry point: python3 -m nightshift --session runs/x.json <command ...>"""
import argparse
import json
import os
import sys

from .engine import act, load_shift, new_state, score


def main(argv=None):
    p = argparse.ArgumentParser(prog="nightshift")
    p.add_argument("--session", required=True)
    p.add_argument("--shift", default="shift_001")
    p.add_argument("command", nargs=argparse.REMAINDER)
    a = p.parse_args(argv)
    cmd = " ".join(a.command).strip()
    state = json.load(open(a.session)) if os.path.exists(a.session) else new_state(a.shift, a.session)
    shift = load_shift(state["shift"])
    if cmd == "report":
        print(json.dumps(score(state, shift), indent=2) if state["ended"] else "The shift is still running.")
        return
    print(act(state, shift, cmd or "help"))
    with open(a.session, "w") as f:
        json.dump(state, f, indent=1)


if __name__ == "__main__":
    sys.exit(main())
