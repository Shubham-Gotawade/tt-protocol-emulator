#!/usr/bin/env python3
"""p4c.py — Declarative Protocol DSL Compiler & Static Safety Checker."""

import argparse
import json
import re
from pathlib import Path

EVENT_BITS = {
    "tmr_zero": 4, "cnt_zero": 5, "tx_valid": 6, "shift_bit": 7,
    "pin_lvl": 8, "pin_rise": 9, "pin_fall": 10, "valid": 11,
}
PIN_SEL_MAP = {"IN0": 0, "IN1": 1, "BIDIR0": 2, "BIDIR1": 3}
OUT0_OPS = {"0": 1, "1": 2, "shift_bit": 3}
OUT12_OPS = {"0": 1, "1": 2, "toggle": 3}
OE0_OPS = {"release": 1, "0": 1, "pull": 2, "1": 2, "od_shift": 3}
OE1_OPS = {"release": 1, "0": 1, "pull": 2, "1": 2, "toggle": 3}
TMR_OPS = {"A": 1, "B": 2, "C": 3}
CNT_OPS = {"load8": 1, "dec": 2, "load7": 3}
SHIFT_OPS = {
    "load_tx": 1, "shift_out": 2, "shift_in": 3, "shift_io": 4,
    "push_rx": 5, "load_tx_clr": 6, "push_pin": 7,
}
MAX_RULES, MAX_STATES = 16, 16


class CompileError(Exception):
    pass


def empty_engine():
    return {
        "enable": 0, "dir_msb": 0, "tx_src_fifo": 0, "rx_dst_fifo": 0,
        "od_mode": 0, "init_out": 0, "tmr_a": 0, "tmr_b": 0, "tmr_c": 0,
        "default_pin": 0, "states": {}, "rules": [],
    }


def parse_dsl(text: str, filename: str = "<input>"):
    engines = [empty_engine(), empty_engine()]
    cur_eng, cur_state = 0, None
    raw_rules = [[], []]

    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.match(r"^engine\s+([01])\s*:$", line)
        if m:
            cur_eng = int(m.group(1))
            engines[cur_eng]["enable"] = 1
            cur_state = None
            continue
        m = re.match(r"^config\s+(\w+)\s*=\s*(\S+)$", line)
        if m:
            k, v = m.group(1).lower(), m.group(2)
            eng = engines[cur_eng]
            eng["enable"] = 1
            if k in ("tmr_a", "tmr_b", "tmr_c"):
                val = int(v, 0)
                if not (0 <= val <= 65535):
                    raise CompileError(f"{filename}:{lineno}: {k} out of range")
                eng[k] = val
            elif k == "dir":
                if v.lower() not in ("msb", "lsb"):
                    raise CompileError(f"{filename}:{lineno}: dir must be msb or lsb")
                eng["dir_msb"] = 1 if v.lower() == "msb" else 0
            elif k in ("tx_src_fifo", "rx_dst_fifo", "od_mode", "enable"):
                eng[k] = 1 if v.lower() in ("1", "true", "yes") else 0
            elif k == "init_out":
                val = int(v, 0)
                if not (0 <= val <= 7):
                    raise CompileError(f"{filename}:{lineno}: init_out must be 0..7")
                eng["init_out"] = val
            elif k == "pin":
                if v.upper() not in PIN_SEL_MAP:
                    raise CompileError(f"{filename}:{lineno}: unknown pin {v}")
                eng["default_pin"] = PIN_SEL_MAP[v.upper()]
            else:
                raise CompileError(f"{filename}:{lineno}: unknown config '{k}'")
            continue
        m = re.match(r"^state\s+([A-Za-z_][A-Za-z0-9_]*)\s*:$", line)
        if m:
            eng = engines[cur_eng]
            eng["enable"] = 1
            sname = m.group(1)
            if sname not in eng["states"]:
                if len(eng["states"]) >= MAX_STATES:
                    raise CompileError(f"{filename}:{lineno}: exceeds {MAX_STATES} states")
                eng["states"][sname] = len(eng["states"])
            cur_state = sname
            continue
        m = re.match(r"^on\s+(.+?)\s*->\s*(.+)$", line)
        if m:
            if cur_state is None:
                raise CompileError(f"{filename}:{lineno}: rule outside state")
            raw_rules[cur_eng].append((lineno, cur_state, m.group(1).strip(), m.group(2).strip()))
            continue
        raise CompileError(f"{filename}:{lineno}: syntax error: '{line}'")

    for idx in (0, 1):
        eng = engines[idx]
        if len(raw_rules[idx]) > MAX_RULES:
            raise CompileError(f"{filename}: engine {idx} has {len(raw_rules[idx])} rules (max {MAX_RULES})")
        for r_idx, (lineno, sname, cond_str, act_str) in enumerate(raw_rules[idx]):
            sid = eng["states"][sname]
            match = (1 << 11) | (sid & 0xF)
            mask = (1 << 11) | 0xF
            pin_sel = eng["default_pin"]
            if cond_str.lower() != "always":
                for t in [x.strip() for x in cond_str.split("&")]:
                    neg = t.startswith("!")
                    tok = t[1:].strip() if neg else t
                    pm = re.match(r"^(fall|rise|lvl)\((\w+)\)$", tok)
                    if pm:
                        kind, pname = pm.group(1), pm.group(2).upper()
                        if pname not in PIN_SEL_MAP:
                            raise CompileError(f"{filename}:{lineno}: unknown pin '{pname}'")
                        pin_sel = PIN_SEL_MAP[pname]
                        ev_name = {"fall": "pin_fall", "rise": "pin_rise", "lvl": "pin_lvl"}[kind]
                    else:
                        ev_name = tok
                    if ev_name not in EVENT_BITS:
                        raise CompileError(f"{filename}:{lineno}: unknown event '{tok}'")
                    b = EVENT_BITS[ev_name]
                    if (mask >> b) & 1:
                        raise CompileError(f"{filename}:{lineno}: duplicate event '{ev_name}'")
                    mask |= (1 << b)
                    if not neg:
                        match |= (1 << b)

            next_state = sid
            out0_op = out1_op = out2_op = oe0_op = oe1_op = tmr_op = cnt_op = shift_op = 0
            for a in [x.strip() for x in act_str.split(",")]:
                if not a or a == "nop":
                    continue
                if a.startswith("goto "):
                    target = a.split(None, 1)[1].strip()
                    if target not in eng["states"]:
                        raise CompileError(f"{filename}:{lineno}: unknown state '{target}'")
                    next_state = eng["states"][target]
                elif "=" in a:
                    k, v = [x.strip() for x in a.split("=", 1)]
                    if k == "out0" and v in OUT0_OPS: out0_op = OUT0_OPS[v]
                    elif k == "out1" and v in OUT12_OPS: out1_op = OUT12_OPS[v]
                    elif k == "out2" and v in OUT12_OPS: out2_op = OUT12_OPS[v]
                    elif k == "oe0" and v in OE0_OPS: oe0_op = OE0_OPS[v]
                    elif k == "oe1" and v in OE1_OPS: oe1_op = OE1_OPS[v]
                    elif k == "tmr" and v.upper() in TMR_OPS: tmr_op = TMR_OPS[v.upper()]
                    elif k == "cnt" and v in CNT_OPS: cnt_op = CNT_OPS[v]
                    elif k == "shift" and v in SHIFT_OPS: shift_op = SHIFT_OPS[v]
                    elif k == "pin" and v.upper() in PIN_SEL_MAP: pin_sel = PIN_SEL_MAP[v.upper()]
                    else: raise CompileError(f"{filename}:{lineno}: invalid action '{a}'")
                else:
                    raise CompileError(f"{filename}:{lineno}: unknown action '{a}'")

            word = (
                (match & 0xFFF) | ((mask & 0xFFF) << 12) | ((next_state & 0xF) << 24)
                | ((out0_op & 3) << 28) | ((out1_op & 3) << 30) | ((out2_op & 3) << 32)
                | ((oe0_op & 3) << 34) | ((oe1_op & 3) << 36) | ((tmr_op & 3) << 38)
                | ((cnt_op & 3) << 40) | ((shift_op & 7) << 42) | ((pin_sel & 3) << 45)
            )
            eng["rules"].append({
                "index": r_idx, "lineno": lineno, "state": sname, "state_id": sid,
                "next_state_id": next_state, "match": match, "mask": mask,
                "oe0_op": oe0_op, "oe1_op": oe1_op, "tmr_op": tmr_op, "word": word,
            })
    return engines


def static_safety_check(engines, filename="<input>", strict=True):
    errors = []
    for idx, eng in enumerate(engines):
        if not eng["enable"]:
            continue
        if not eng["rules"]:
            errors.append(f"{filename}: engine {idx} enabled with 0 rules")
            continue
        for r in eng["rules"]:
            if (r["oe0_op"] or r["oe1_op"]) and not eng["od_mode"]:
                errors.append(f"{filename}:{r['lineno']}: [OD-HAZARD] oe0/oe1 used without od_mode=1")
        adj = {sid: set() for sid in eng["states"].values()}
        for r in eng["rules"]:
            adj[r["state_id"]].add(r["next_state_id"])
        seen, stack = set(), [0]
        while stack:
            s = stack.pop()
            if s not in seen:
                seen.add(s)
                stack.extend(adj.get(s, ()))
        for sname, sid in eng["states"].items():
            if sid not in seen:
                errors.append(f"{filename}: [UNREACHABLE] state '{sname}' unreachable from state 0")
        rules = eng["rules"]
        for i in range(len(rules)):
            for j in range(i + 1, len(rules)):
                mi, ki = rules[i]["match"], rules[i]["mask"]
                mj, kj = rules[j]["match"], rules[j]["mask"]
                if (ki & ~kj) == 0 and ((mi ^ mj) & ki) == 0:
                    errors.append(f"{filename}:{rules[j]['lineno']}: [SHADOWED] rule #{j} hidden by rule #{i}")
        tmr_vals = {1: ("tmr_a", eng["tmr_a"]), 2: ("tmr_b", eng["tmr_b"]), 3: ("tmr_c", eng["tmr_c"])}
        for r in eng["rules"]:
            if r["tmr_op"] in tmr_vals:
                tname, tval = tmr_vals[r["tmr_op"]]
                if tval < 2:
                    errors.append(f"{filename}:{r['lineno']}: [PAD-TIMING] {tname}={tval} < 2 cycles")
    if errors and strict:
        raise CompileError("\n".join(errors))
    return errors


def pack_bitstream(engines) -> bytes:
    out = bytearray()
    for eng in engines:
        for i in range(MAX_RULES):
            word = eng["rules"][i]["word"] if i < len(eng["rules"]) else 0
            out.extend(word.to_bytes(6, "little"))
        cfg = (
            (eng["enable"] & 1) | ((eng["dir_msb"] & 1) << 1)
            | ((eng["tx_src_fifo"] & 1) << 2) | ((eng["rx_dst_fifo"] & 1) << 3)
            | ((eng["od_mode"] & 1) << 4) | ((eng["init_out"] & 7) << 5)
        )
        for v in (eng["tmr_a"], eng["tmr_b"], eng["tmr_c"], cfg):
            out.extend(v.to_bytes(2, "little"))
    assert len(out) == 208
    return bytes(out)


def compile_text(text: str, filename: str = "<input>", check_safety: bool = True):
    engines = parse_dsl(text, filename)
    if check_safety:
        static_safety_check(engines, filename, strict=True)
    return engines, pack_bitstream(engines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Micro-P4 Protocol DSL Compiler")
    ap.add_argument("input", help="Input .dsl file")
    ap.add_argument("-o", "--out", help="Output .hex file")
    ap.add_argument("--json", help="Output JSON summary")
    args = ap.parse_args()
    p = Path(args.input)
    engs, blob = compile_text(p.read_text(), str(p))
    if args.out:
        Path(args.out).write_text("\n".join(f"{b:02x}" for b in blob) + "\n")
    if args.json:
        Path(args.json).write_text(json.dumps({"engines": engs, "hex": blob.hex()}, indent=2))
    print(f"OK: {p} -> 208 bytes (eng0={len(engs[0]['rules'])}, eng1={len(engs[1]['rules'])})")
