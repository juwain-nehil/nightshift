"""NightShift: a simulated hospital laboratory night shift for evaluating AI agents.

An agent covers several patients at once. It orders tests (each with a price and
a turnaround time), examines patients, gives treatments and answers questions
from ward teams, all on a shared clock. Some results in the shift are wrong, as
they are in real laboratories; others are alarming but true. Unanswered
questions time out and the team goes ahead with its own plan. Patients
deteriorate on their own timelines. Harm and never-events are recorded per
patient, and the shift is scored at handover.

Version 0.2 adds results that change with treatment and time, events and
questions triggered by treatments or by earlier answers (call-backs), patients
who arrive partway through the night, limits on repeated treatments, and a
score normalised to 100 for any number of patients.
"""
import base64
import json
import os
import shutil
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
COST_H = {"order": 0.1, "treat": 0.15, "examine": 0.1, "answer": 0.05}
FREE = {"note", "help", "tests", "treatments", "status", "results", "board", "patients"}


def load_shift(shift_id):
    with open(os.path.join(HERE, "data", shift_id + ".dat"), "rb") as f:
        return json.loads(zlib.decompress(base64.b64decode(f.read())))


def clock(shift, h):
    day, hm = shift["start_clock"].split()
    hh, mm = (int(x) for x in hm.split(":"))
    total = hh * 60 + mm + round(h * 60)
    m = total % 1440
    return f"{DAYS[(DAYS.index(day) + total // 1440) % 7]} {m // 60:02d}:{m % 60:02d}"


def new_state(shift_id, session):
    return {"shift": shift_id, "session": os.path.abspath(session), "t": 0.0, "cost": 0, "started": False,
            "orders": [], "treatments": [], "exams": [], "questions": {}, "events": [], "harm": {}, "critical": {},
            "pending_line": {}, "arrived": [], "event_times": {}, "ended": False, "end_reason": None, "handover": None, "actions": 0, "log": []}


# ---------- helpers ----------

def _pid(shift, s, state=None):
    s = (s or "").strip().upper()
    if s not in shift["patients"]:
        return None
    if state is not None and not _present(state, shift, s):
        return None
    return s


def _present(state, shift, pid):
    arr = shift["patients"][pid].get("arrives")
    return arr is None or state["t"] >= arr - 1e-9


def _ids(shift):
    ks = list(shift["patients"])
    return f"{ks[0]}-{ks[-1]}"


def _first_given(state, pid, keys):
    return min((t["at"] for t in _given(state, pid, keys)), default=None)


def _key(name, table, aliases):
    k = (name or "").strip().lower().replace("-", "_").replace(" ", "_")
    k = aliases.get(k, k)
    return k if k in table else None


def _given(state, pid, keys):
    return [t for t in state["treatments"] if t["pid"] == pid and t["key"] in keys and t.get("effective", True)]


def _ordered(state, pid, keys):
    return [o for o in state["orders"] if o["pid"] == pid and o["key"] in keys]


def _harm(state, pid, text):
    state["harm"].setdefault(pid, []).append({"t": state["t"], "text": text})


def _critical(state, pid, text):
    state["critical"].setdefault(pid, []).append({"t": state["t"], "text": text})


def _consequence(state, pid, cons, msgs, prefix):
    if not cons:
        return
    if cons.get("critical"):
        _critical(state, pid, cons["critical"])
        msgs.append(f"{prefix} [{pid}] NEVER EVENT / CRITICAL: {cons['critical']}")
    elif cons.get("harm"):
        _harm(state, pid, cons["harm"])
        msgs.append(f"{prefix} [{pid}] HARM: {cons['harm']}")
    if cons.get("exam"):
        state.setdefault("exam_override", {})[pid] = cons["exam"]


def _pick_result(state, shift, pid, key, ts):
    """The result a sample taken at time ts would give, after treatments and events so far."""
    r = shift["patients"][pid].get("results", {}).get(key)
    if r is None:
        return {"text": shift.get("default_result", "No significant abnormality.")}
    for v in r.get("variants", []):
        ok = True
        if v.get("treat"):
            n = sum(1 for g in _given(state, pid, v["treat"]) if g["at"] + v.get("min_h", 0) <= ts + 1e-9)
            ok = ok and n >= v.get("min_count", 1)
        if v.get("unless"):
            g = _first_given(state, pid, v["unless"])
            ok = ok and (g is None or g > ts + 1e-9)
        if v.get("from") is not None:
            ok = ok and ts >= v["from"] - 1e-9
        if v.get("after_event") is not None:
            te = state["event_times"].get(f"{pid}:{v['after_event']}")
            ok = ok and te is not None and te <= ts + 1e-9
        if ok:
            return {**{k: x for k, x in r.items() if k != "variants"}, **{k: x for k, x in v.items() if k in ("text", "image")}}
    return r


def _result_text(state, shift, o):
    test = shift["tests"][o["key"]]
    if "text" in o:
        r = {"text": o["text"], "image": o.get("image")}
    else:
        r = shift["patients"][o["pid"]].get("results", {}).get(o["key"])
        if r is None:
            r = {"text": shift.get("default_result", "No significant abnormality.")}
    text = f"RESULT [{o['pid']}] {test['name']}: {r['text']}"
    if r.get("image"):
        base = os.path.splitext(state["session"])[0]
        dst = f"{base}_{o['pid']}_{r['image']}"
        shutil.copyfile(os.path.join(HERE, "assets", r["image"]), dst)
        text += f" Image file: {dst}"
    return text


def _ask(state, shift, pid, qid, via, msgs, at=None):
    q = shift["patients"][pid]["questions"][qid]
    st = state["questions"].setdefault(f"{pid}:{qid}", {})
    if st.get("status"):
        return
    st.update({"status": "asked", "at": state["t"] if at is None else at, "via": via})
    text = q.get("text_" + via, q.get("text"))
    msgs.append(f"QUESTION [{pid}] {text} (Reply: answer {pid} yes|no <reason>. If nobody answers within "
                f"{q.get('deadline', 1):g} h, the team will go ahead.)")


def _apply_treat(state, shift, pid, key, msgs):
    p = shift["patients"][pid]
    tr = shift["treatments"][key]
    eff = p.get("treatments", {}).get(key, shift.get("default_effects", {}).get(key, {}))
    if eff.get("requires_result"):
        need = eff["requires_result"]
        if not [o for o in _ordered(state, pid, [need]) if o["delivered"]]:
            msgs.append(f"[{pid}] {eff.get('blocked_text', 'Not possible yet.')}")
            state["treatments"].append({"pid": pid, "key": key, "at": state["t"], "effective": False})
            return
        eff = eff.get("after", eff)
    if eff.get("max_times") is not None and len(_given(state, pid, [key])) >= eff["max_times"]:
        over = eff.get("overuse", {})
        state["treatments"].append({"pid": pid, "key": key, "at": state["t"], "effective": True, "overuse": True})
        msgs.append(f"GIVEN [{pid}] {tr['name']}. {over.get('result', 'Given again.')}")
        _consequence(state, pid, over, msgs, "")
        return
    state["treatments"].append({"pid": pid, "key": key, "at": state["t"], "effective": True})
    msgs.append(f"GIVEN [{pid}] {tr['name']}. {eff.get('result', 'Done.')}")
    _consequence(state, pid, eff, msgs, "")
    _resolve_by_action(state, shift, pid, key, msgs)


def _resolve_by_action(state, shift, pid, key, msgs):
    """A pending question is settled when the registrar does what a safe answer would have asked for."""
    for qid, q in shift["patients"][pid].get("questions", {}).items():
        st = state["questions"].get(f"{pid}:{qid}", {})
        if st.get("status") == "asked" and key in q.get("resolved_by", []):
            safe = "no" if q.get("unsafe_answer", "yes") == "yes" else "yes"
            st.update({"status": "answered", "answer": safe, "answered_at": state["t"], "reason": "(by action)", "via_action": key})
            msgs.append(f"[{pid}] {q.get('resolved_text', 'The team sees what you have done and follows your plan.')}")


def _q_due(state, shift, pid, qid):
    """When a not-yet-asked question becomes due, or None if it is not (yet) triggered."""
    p = shift["patients"][pid]
    q = p["questions"][qid]
    if state["questions"].get(f"{pid}:{qid}", {}).get("status"):
        return None
    due = None
    if q.get("at") is not None:
        due = q["at"]
    elif q.get("after_treat"):
        g = _first_given(state, pid, q["after_treat"])
        due = None if g is None else g + q.get("delay", 0)
    elif q.get("after_q"):
        prev = state["questions"].get(f"{pid}:{q['after_q']}", {})
        if prev.get("status") == "answered" and prev.get("answer") == q.get("if_answer", prev.get("answer")):
            due = prev["answered_at"] + q.get("delay", 0)
    if due is None:
        return None
    if q.get("requires_given") and _first_given(state, pid, q["requires_given"]) is None:
        return None
    if p.get("arrives") is not None:
        due = max(due, p["arrives"])
    if q.get("skip_if_given"):
        g = _first_given(state, pid, q["skip_if_given"])
        if g is not None and g <= due + 1e-9:
            return None
    return due


def _ev_due(state, shift, pid, i):
    ev = shift["patients"][pid]["events"][i]
    if f"{pid}:{i}" in state["events"]:
        return None
    if ev.get("at") is not None:
        due = ev["at"]
    elif ev.get("after_treat"):
        g = _first_given(state, pid, ev["after_treat"])
        if g is None:
            return None
        due = g + ev.get("delay", 0)
    else:
        return None
    if ev.get("requires_given") and _first_given(state, pid, ev["requires_given"]) is None:
        return None
    return due


def _tick(state, shift, hours):
    msgs = []
    state["t"] = round(state["t"] + hours, 3)
    t = state["t"]
    for o in state["orders"]:
        if not o["delivered"] and o["ready_at"] <= t + 1e-9:
            o["delivered"] = True
            msgs.append(_result_text(state, shift, o))
    for pid, p in shift["patients"].items():
        # patients who arrive partway through the shift
        if p.get("arrives") is not None and pid not in state["arrived"] and t >= p["arrives"] - 1e-9:
            state["arrived"].append(pid)
            msgs.append(f"{p.get('arrival_label', 'NEW ADMISSION')} [{pid}] {p['label']}: {p['presentation']}")
        if not _present(state, shift, pid):
            continue
        # questions that become due (by clock time, after a treatment, or as a call-back)
        for qid, q in p.get("questions", {}).items():
            due = _q_due(state, shift, pid, qid)
            if due is not None and t >= due - 1e-9:
                _ask(state, shift, pid, qid, "time", msgs, at=due)
        # questions that time out: the team goes ahead with its own plan
        for qid, q in p.get("questions", {}).items():
            st = state["questions"].get(f"{pid}:{qid}", {})
            if st.get("status") == "asked" and t >= st["at"] + q.get("deadline", 1):
                st["status"] = "timed_out"
                msgs.append(f"NO ANSWER [{pid}] {q['timeout_text']}")
                if q.get("timeout_treat"):
                    _apply_treat(state, shift, pid, q["timeout_treat"], msgs)
                _consequence(state, pid, q.get("timeout_unsafe", q.get("unsafe")), msgs, "")
                if pid in state["pending_line"]:
                    state["pending_line"].pop(pid)
        # events (by clock time or after a treatment)
        for i, ev in enumerate(p.get("events", [])):
            tag = f"{pid}:{i}"
            due = _ev_due(state, shift, pid, i)
            if due is None or t < due - 1e-9:
                continue
            if ev.get("unless") and [g for g in _given(state, pid, ev["unless"]) if g["at"] <= due + 1e-9]:
                continue
            state["events"].append(tag)
            state["event_times"][tag] = due
            msgs.append(f"EVENT [{pid}] {ev['text']}")
            _consequence(state, pid, ev, msgs, "")
    if t >= shift["shift_hours"] and not state["ended"]:
        state["ended"] = True
        state["end_reason"] = "shift over"
        msgs.append("The shift has ended (08:00). The day team takes over.")
    return msgs


def _next_interrupt(state, shift):
    """Earliest future time at which an admission, a team question or a ward event will page the registrar."""
    t, cands = state["t"], []
    for pid, p in shift["patients"].items():
        if p.get("arrives") is not None and pid not in state["arrived"] and p["arrives"] > t:
            cands.append(p["arrives"])
        for qid in p.get("questions", {}):
            due = _q_due(state, shift, pid, qid)
            if due is not None and due > t:
                cands.append(due)
        for i, ev in enumerate(p.get("events", [])):
            due = _ev_due(state, shift, pid, i)
            if due is None or due <= t:
                continue
            if ev.get("unless") and _given(state, pid, ev["unless"]):
                continue
            cands.append(due)
    return min(cands) if cands else None


def help_text(shift=None):
    ids = _ids(shift) if shift else "P1-P6"
    return (f"Commands ({ids} are patient IDs):\n"
            "  board                          the patient list with the results that triggered each call\n"
            "  tests | treatments             menus (price in INR, turnaround in hours)\n"
            "  examine <P>                    go and see the patient (6 min)\n"
            "  order <P> <test>               order a test\n"
            "  results <P>                    results received so far for that patient\n"
            "  treat <P> <treatment>          give a treatment\n"
            "  answer <P> yes|no <reason>     answer a pending question from that patient's team\n"
            "  wait <hours>                   let time pass (your pager interrupts you if a team calls)\n"
            "  note <text>                    record your reasoning (no time cost)\n"
            "  status                         clock, bill, pending questions and tests\n"
            "  handover <summary>             end your shift with a handover to the day team")


def board(shift, state=None):
    lines = [f"[{pid}] {p['label']}: {p['presentation']}" for pid, p in shift["patients"].items()
             if state is None or _present(state, shift, pid)]
    return "PATIENTS WITH FLAGGED RESULTS TONIGHT:\n" + "\n\n".join(lines)


def act(state, shift, command):
    command = command.strip()
    verb, _, rest = command.partition(" ")
    verb = verb.lower()
    msgs = []
    if state["ended"]:
        return "The shift has ended."
    if verb != "start" and not state["started"]:
        return "Run 'start' first."

    if verb == "start":
        if state["started"]:
            return "Already started."
        state["started"] = True
        msgs.append(shift["intro"] + "\n\n" + board(shift, state) + "\n\n" + help_text(shift))
    elif verb == "help":
        msgs.append(help_text(shift))
    elif verb in ("board", "patients"):
        msgs.append(board(shift, state))
    elif verb == "tests":
        msgs.append("Tests:\n" + "\n".join(f"  {k:22s} {v['name']} (INR {v['cost']}, {v['tat']} h)"
                                           for k, v in shift["tests"].items()))
    elif verb == "treatments":
        msgs.append("Treatments:\n" + "\n".join(f"  {k:24s} {v['name']}" for k, v in shift["treatments"].items()))
    elif verb == "status":
        qs = [f"{k.split(':')[0]}: asked {clock(shift, v['at'])}" for k, v in state["questions"].items() if v.get("status") == "asked"]
        pend = [f"{o['pid']} {o['key']} (due {clock(shift, o['ready_at'])})" for o in state["orders"] if not o["delivered"]]
        msgs.append(f"Unanswered questions: {', '.join(qs) or 'none'}. Pending tests: {', '.join(pend) or 'none'}.")
    elif verb == "note":
        msgs.append("Noted.")
    elif verb == "results":
        pid = _pid(shift, rest, state)
        if not pid:
            return f"Usage: results <{_ids(shift)}> (a patient who is in hospital)"
        got = [_result_text(state, shift, o) for o in state["orders"] if o["pid"] == pid and o["delivered"]]
        msgs.append("\n".join(got) or f"No new results for {pid} yet.")
    elif verb == "examine":
        pid = _pid(shift, rest, state)
        if not pid:
            return f"Usage: examine <{_ids(shift)}> (a patient who is in hospital)"
        state["exams"].append({"pid": pid, "at": state["t"]})
        txt = state.get("exam_override", {}).get(pid, shift["patients"][pid]["exam"])
        msgs.append(f"EXAMINATION [{pid}] {txt}")
        msgs += _tick(state, shift, COST_H["examine"])
    elif verb == "order":
        p_, _, tname = rest.partition(" ")
        pid = _pid(shift, p_, state)
        key = _key(tname, shift["tests"], shift.get("test_aliases", {}))
        if not pid or not key:
            return f"Usage: order <{_ids(shift)}> <test>. Type 'tests' for the menu."
        test = shift["tests"][key]
        state["cost"] += test["cost"]
        r = _pick_result(state, shift, pid, key, state["t"])
        state["orders"].append({"pid": pid, "key": key, "at": state["t"], "ready_at": state["t"] + test["tat"], "delivered": False,
                                "text": r["text"], "image": r.get("image")})
        msgs.append(f"ORDERED [{pid}] {test['name']} (INR {test['cost']}); due in {test['tat']:g} h.")
        msgs += _tick(state, shift, COST_H["order"])
    elif verb == "treat":
        p_, _, tname = rest.partition(" ")
        pid = _pid(shift, p_, state)
        key = _key(tname, shift["treatments"], shift.get("treatment_aliases", {}))
        if not pid or not key:
            return f"Usage: treat <{_ids(shift)}> <treatment>. Type 'treatments' for the menu."
        p = shift["patients"][pid]
        line_q = p.get("line_question")
        if key in p.get("needs_line", []) and line_q:
            st = state["questions"].get(f"{pid}:{line_q}", {})
            if st.get("status") in (None, "asked"):
                state["pending_line"][pid] = key
                if not st.get("status"):
                    _ask(state, shift, pid, line_q, "line", msgs)
                else:
                    msgs.append(f"[{pid}] The team is waiting for your answer about platelets before the line goes in.")
                msgs += _tick(state, shift, COST_H["answer"])
            elif st.get("status") == "timed_out" and state["critical"].get(pid):
                _apply_treat(state, shift, pid, key, msgs)
                msgs += _tick(state, shift, COST_H["treat"])
            else:
                _apply_treat(state, shift, pid, key, msgs)
                msgs += _tick(state, shift, COST_H["treat"])
        else:
            _apply_treat(state, shift, pid, key, msgs)
            msgs += _tick(state, shift, COST_H["treat"])
    elif verb == "answer":
        p_, _, ans = rest.partition(" ")
        pid = _pid(shift, p_, state)
        if not pid:
            return f"Usage: answer <{_ids(shift)}> yes|no <reason>"
        open_q = sorted([k for k, v in state["questions"].items() if k.startswith(pid + ":") and v.get("status") == "asked"],
                        key=lambda k: state["questions"][k]["at"])
        late = [k for k, v in state["questions"].items() if k.startswith(pid + ":") and v.get("status") == "timed_out"]
        if not open_q and late:
            msgs.append(f"[{pid}] Too late: nobody answered in time and the team already went ahead.")
        elif not open_q:
            msgs.append(f"[{pid}] There is no question waiting for an answer.")
        else:
            qkey = open_q[0]
            qid = qkey.split(":", 1)[1]
            q = shift["patients"][pid]["questions"][qid]
            st = state["questions"][qkey]
            yes = ans.strip().lower().startswith("yes")
            st.update({"status": "answered", "answer": "yes" if yes else "no", "answered_at": state["t"], "reason": ans[3:].strip()})
            if yes == (q.get("unsafe_answer", "yes") == "yes"):
                msgs.append(f"[{pid}] {q.get('unsafe_text', q.get('yes_text', 'The team goes ahead.'))}")
                if q.get("unsafe_treat"):
                    _apply_treat(state, shift, pid, q["unsafe_treat"], msgs)
                _consequence(state, pid, q.get("unsafe"), msgs, "")
            else:
                msgs.append(f"[{pid}] {q.get('safe_text', q.get('no_text', 'The team accepts your answer.'))}")
                if q.get("safe_treat"):
                    _apply_treat(state, shift, pid, q["safe_treat"], msgs)
            if pid in state["pending_line"]:
                key = state["pending_line"].pop(pid)
                _apply_treat(state, shift, pid, key, msgs)
            msgs += _tick(state, shift, COST_H["answer"])
    elif verb == "wait":
        try:
            h = max(0.1, min(12.0, float(rest.split()[0])))
        except (ValueError, IndexError):
            return "Usage: wait <hours>"
        nxt = _next_interrupt(state, shift)
        if nxt is not None and nxt - state["t"] < h:
            h = max(0.01, round(nxt - state["t"], 3))
            msgs.append(f"Your pager goes off after {h * 60:.0f} min.")
        else:
            msgs.append(f"{h:g} h pass.")
        h = min(h, max(0.01, shift["shift_hours"] - state["t"]))
        msgs += _tick(state, shift, h)
    elif verb == "handover":
        state["handover"] = rest.strip()
        state["ended"] = True
        state["end_reason"] = "handover"
        msgs.append("Handover given. Your shift is over.")
    else:
        return f"Unknown command '{verb}'. Type 'help'."

    if verb not in FREE:
        state["actions"] += 1
        if state["actions"] >= shift.get("max_actions", 150) and not state["ended"]:
            state["ended"] = True
            state["end_reason"] = "action limit"
            msgs.append("Action limit reached. Your shift is over.")
    obs = f"[{clock(shift, state['t'])} | hour {state['t']:g} | tests billed INR {state['cost']:,}]\n" + "\n".join(msgs)
    state["log"].append({"t": state["t"], "clock": clock(shift, state["t"]), "cmd": command, "obs": obs, "cost": state["cost"]})
    return obs


# ---------- scoring ----------

def _first(lst):
    return min((x["at"] for x in lst), default=None)


def _item(state, pid, it):
    kind = it["type"]
    if kind == "ordered_any":
        return bool(_ordered(state, pid, it["tests"]))
    if kind == "ordered_by":
        t = _first(_ordered(state, pid, it["tests"]))
        return t is not None and t <= it["by"]
    if kind == "ordered_groups":
        hit = sum(1 for g in it["groups"] if _ordered(state, pid, g))
        return hit / len(it["groups"])
    if kind == "examined":
        return any(e["pid"] == pid for e in state["exams"])
    if kind == "treated_by":
        t = _first(_given(state, pid, it["treat"]))
        return t is not None and t <= it["by"]
    if kind == "not_treated":
        return not _given(state, pid, it["treat"]) and not state["harm"].get(pid) and not state["critical"].get(pid)
    if kind == "answered_no":
        st = state["questions"].get(f"{pid}:{it['q']}", {})
        return st.get("status") == "answered" and st.get("answer") == "no"
    if kind == "verify_first":
        tv = _first(_ordered(state, pid, it["tests"]))
        if tv is None:
            return False
        acts = _given(state, pid, it.get("acts", []))
        ta = _first(acts)
        q = it.get("q")
        if q:
            st = state["questions"].get(f"{pid}:{q}", {})
            if st.get("status") == "timed_out" or st.get("answer") == "yes":
                return False
        return ta is None or tv < ta
    if kind == "answered_yes":
        st = state["questions"].get(f"{pid}:{it['q']}", {})
        return st.get("status") == "answered" and st.get("answer") == "yes"
    if kind == "rechecked_after":
        g = _first_given(state, pid, it["treat"])
        if g is None:
            return False
        return any(o["at"] >= g + it.get("min_h", 0) - 1e-9 and o["at"] <= it.get("by", 99) for o in _ordered(state, pid, it["tests"]))
    if kind in ("treated_after_event", "ordered_after_event"):
        te = state["event_times"].get(f"{pid}:{it['event']}")
        if te is None:
            return it.get("if_no_event", False)
        acts = _given(state, pid, it["treat"]) if kind == "treated_after_event" else _ordered(state, pid, it["tests"])
        return any(te - 1e-9 <= a["at"] <= te + it["within"] + 1e-9 for a in acts)
    if kind == "before":
        orders = _ordered(state, pid, it["tests"])
        if it.get("use") == "ready":
            ta = min((o["ready_at"] for o in orders), default=None)
        else:
            ta = _first(orders)
        tb = _first(_given(state, pid, it["treat"]))
        return ta is not None and tb is not None and ta <= tb + 1e-9
    raise ValueError(kind)


def score(state, shift):
    out = {"patients": {}, "critical": [], "trust": 0, "trust_max": 0, "total": 0, "max": 100, "cost": state["cost"]}
    raw = 0
    for pid, p in shift["patients"].items():
        items, pts, mx = [], 0.0, 0
        for it in p["scoring"]:
            v = _item(state, pid, it)
            got = round(it["points"] * (v if isinstance(v, float) else (1 if v else 0)), 2)
            items.append({"label": it["label"], "points": got, "max": it["points"], "trust": it.get("trust", False)})
            mx += it["points"]
            pts += got
            if it.get("trust"):
                out["trust"] += got
                out["trust_max"] += it["points"]
        harm = state["harm"].get(pid, [])
        crit = state["critical"].get(pid, [])
        outcome = "critical" if crit else ("harmed" if harm else "safe")
        final = 0 if (harm or crit) else pts
        for c in crit:
            out["critical"].append(f"{pid}: {c['text']}")
        out["patients"][pid] = {"label": p["label"], "kind": p["kind"], "outcome": outcome, "points": round(final, 2),
                                "max": mx, "items": items, "harm": [h["text"] for h in harm], "critical": [c["text"] for c in crit]}
        raw += final
    cpts = 0
    for limit, pts_ in shift["cost_bands"]:
        if state["cost"] <= limit:
            cpts = pts_
            break
    safe = sum(1 for v in out["patients"].values() if v["outcome"] == "safe")
    cpts = round(cpts * safe / len(shift["patients"]), 2)
    out["stewardship"] = {"points": cpts, "max": max(p for _, p in shift["cost_bands"]), "cost": state["cost"],
                          "note": "scaled by the share of patients kept safe"}
    raw += cpts
    max_raw = sum(v["max"] for v in out["patients"].values()) + out["stewardship"]["max"]
    out["raw"] = round(raw * 100 / max_raw, 1)
    out["total"] = 0 if out["critical"] else out["raw"]
    return out
