#!/usr/bin/env python3
"""p4c.py — Micro-P4 v1.0 Quad Protocol DSL Compiler & Pad-Aware Static Safety Verifier."""

import argparse
import json
import re
from pathlib import Path

NUM_ENGINES = 4
MAX_RULES, MAX_STATES = 16, 16
BITSTREAM_BYTES = 496  # 4*120 + 2*6 + 4

EVENT_BITS = {
    "tmr_zero": 4, "cnt_zero": 5, "tx_valid": 6, "shift_bit": 7,
    "pin_lvl": 8, "pin_rise": 9, "pin_fall": 10, "valid": 11,
    "flag_in": 12, "codec_ev": 13,
}
CODEC_EV_ALIASES = {"stuff_hit": 0, "crc_done": 1, "crc_zero": 2}
PIN_SEL_MAP = {"IN0": 0, "IN1": 1, "BIDIR0": 2, "BIDIR1": 3}
OUT0_OPS = {"0": 1, "1": 2, "shift_bit": 3}
OUT12_OPS = {"0": 1, "1": 2, "toggle": 3}
OE0_OPS = {"release": 1, "0": 1, "pull": 2, "1": 2, "od_shift": 3}
OE1_OPS = {"release": 1, "0": 1, "pull": 2, "1": 2, "toggle": 3}
TMR_OPS = {"A": 1, "B": 2, "C": 3}
CNT_OPS = {"load8": 1, "dec": 2, "load7": 3}
SHIFT_OPS = {
    "load_tx": 1, "shift_out": 2, "shift_in": 3, "shift_io": 4,
    "push_rx": 5, "load_tx_clr": 6, "load_tx_shift": 6, "push_pin": 7,
}
WIRE_OPS = {"nop": 0, "crc_step": 1, "crc_out": 2, "crc_reset": 3}
FLAG_OPS = {"nop": 0, "set": 1, "clr": 2, "trig_trace": 3}
CRC_WIDTH_MAP = {5: 0, 8: 1, 15: 2, 16: 3, 32: 4}
STUFF_MODE_MAP = {"off": 0, "usb": 1, "can": 2, "hdlc": 3}
LINE_MODE_MAP = {"bypass": 0, "nrzi_diff": 1, "manchester": 2, "nrzi_se": 3}
FIFO_SEL_MAP = {"0": 0, "host": 0, "1": 1, "tok0": 1, "token": 1, "2": 2, "tok1": 2}


class CompileError(Exception):
    pass


def empty_codec():
    return {
        "enable": 0, "crc_poly": 0, "crc_wsel": 4, "crc_lsb": 1,
        "crc_init_ones": 0, "crc_xor_out": 0, "stuff_mode": 0,
        "line_mode": 0, "init_nrzi": 0,
    }


def empty_engine():
    return {
        "enable": 0, "dir_msb": 0, "tx_src_fifo": 0, "rx_dst_fifo": 0,
        "od_mode": 0, "pp_bidir": 0, "init_out": 0, "flag_sel": 0,
        "codec_ev_sel": 0, "allow_oe_fault": 0,
        "tmr_a": 0, "tmr_b": 0, "tmr_c": 0,
        "default_pin": 0, "states": {}, "rules": [],
        "codec": empty_codec(),
    }


def default_chip():
    return {"pin_oe_mask": 0xFF, "trace_src": 0}


def parse_bool(v: str) -> int:
    return 1 if v.lower() in ("1", "true", "yes", "on") else 0


def parse_dsl(text: str, filename: str = "<input>"):
    engines = [empty_engine() for _ in range(NUM_ENGINES)]
    chip = default_chip()
    cur_eng, cur_state = 0, None
    raw_rules = [[] for _ in range(NUM_ENGINES)]

    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.match(r"^chip\s+(\w+)\s*=\s*(\S+)$", line)
        if m:
            k, v = m.group(1).lower(), m.group(2)
            if k == "pin_oe_mask":
                val = int(v, 0)
                if not (0 <= val <= 0xFF):
                    raise CompileError(f"{filename}:{lineno}: pin_oe_mask out of range")
                chip["pin_oe_mask"] = val
            elif k == "trace_src":
                chip["trace_src"] = 1 if v.lower() in ("1", "oe", "true") else 0
            else:
                raise CompileError(f"{filename}:{lineno}: unknown chip option '{k}'")
            continue

        m = re.match(r"^engine\s+([0-3])\s*:$", line)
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
            elif k in ("tx_src_fifo", "rx_dst_fifo"):
                if v.lower() not in FIFO_SEL_MAP:
                    raise CompileError(f"{filename}:{lineno}: invalid FIFO '{v}'")
                eng[k] = FIFO_SEL_MAP[v.lower()]
            elif k in ("od_mode", "pp_bidir", "enable", "allow_oe_fault"):
                eng[k] = parse_bool(v)
            elif k == "init_out":
                val = int(v, 0)
                if not (0 <= val <= 7):
                    raise CompileError(f"{filename}:{lineno}: init_out must be 0..7")
                eng["init_out"] = val
            elif k == "pin":
                if v.upper() not in PIN_SEL_MAP:
                    raise CompileError(f"{filename}:{lineno}: unknown pin {v}")
                eng["default_pin"] = PIN_SEL_MAP[v.upper()]
            elif k == "flag_sel":
                val = int(v, 0)
                if not (0 <= val <= 3):
                    raise CompileError(f"{filename}:{lineno}: flag_sel must be 0..3")
                eng["flag_sel"] = val
            elif k == "codec_ev":
                if v.lower() not in CODEC_EV_ALIASES:
                    raise CompileError(f"{filename}:{lineno}: unknown codec_ev '{v}'")
                eng["codec_ev_sel"] = CODEC_EV_ALIASES[v.lower()]
            elif k in ("codec", "crc_poly", "crc_width", "crc_lsb", "crc_init_ones",
                       "crc_xor_out", "stuff_mode", "line_mode", "init_nrzi"):
                if cur_eng not in (0, 1):
                    raise CompileError(f"{filename}:{lineno}: [CODEC-LANE] '{k}' only supported on engine 0 or 1")
                cc = eng["codec"]
                cc["enable"] = 1
                if k == "codec":
                    cc["enable"] = parse_bool(v)
                elif k == "crc_poly":
                    cc["crc_poly"] = int(v, 0) & 0xFFFFFFFF
                elif k == "crc_width":
                    w = int(v, 0)
                    if w not in CRC_WIDTH_MAP:
                        raise CompileError(f"{filename}:{lineno}: crc_width must be 5,8,15,16,32")
                    cc["crc_wsel"] = CRC_WIDTH_MAP[w]
                elif k in ("crc_lsb", "crc_init_ones", "crc_xor_out", "init_nrzi"):
                    cc[k] = parse_bool(v)
                elif k == "stuff_mode":
                    if v.lower() not in STUFF_MODE_MAP:
                        raise CompileError(f"{filename}:{lineno}: unknown stuff_mode '{v}'")
                    cc["stuff_mode"] = STUFF_MODE_MAP[v.lower()]
                elif k == "line_mode":
                    if v.lower() not in LINE_MODE_MAP:
                        raise CompileError(f"{filename}:{lineno}: unknown line_mode '{v}'")
                    cc["line_mode"] = LINE_MODE_MAP[v.lower()]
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

    for idx in range(NUM_ENGINES):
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
                    elif tok in CODEC_EV_ALIASES:
                        if eng["codec_ev_sel"] != CODEC_EV_ALIASES[tok]:
                            raise CompileError(
                                f"{filename}:{lineno}: event '{tok}' requires 'config codec_ev = {tok}'"
                            )
                        ev_name = "codec_ev"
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
            wire_op = flag_op = stuff_inject = 0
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
                    elif k == "wire" and v in WIRE_OPS: wire_op = WIRE_OPS[v]
                    elif k == "flag" and v in FLAG_OPS: flag_op = FLAG_OPS[v]
                    elif k == "stuff": stuff_inject = parse_bool(v)
                    else: raise CompileError(f"{filename}:{lineno}: invalid action '{a}'")
                else:
                    raise CompileError(f"{filename}:{lineno}: unknown action '{a}'")

            if (wire_op or stuff_inject) and idx not in (0, 1):
                raise CompileError(f"{filename}:{lineno}: [CODEC-LANE] wire/stuff actions only valid on engine 0 or 1")

            word = (
                (match & 0x3FFF)
                | ((mask & 0x3FFF) << 14)
                | ((next_state & 0xF) << 28)
                | ((out0_op & 3) << 32)
                | ((out1_op & 3) << 34)
                | ((out2_op & 3) << 36)
                | ((oe0_op & 3) << 38)
                | ((oe1_op & 3) << 40)
                | ((tmr_op & 3) << 42)
                | ((cnt_op & 3) << 44)
                | ((shift_op & 7) << 46)
                | ((pin_sel & 3) << 49)
                | ((wire_op & 3) << 51)
                | ((flag_op & 3) << 53)
                | ((stuff_inject & 1) << 55)
            )
            eng["rules"].append({
                "index": r_idx, "lineno": lineno, "state": sname, "state_id": sid,
                "next_state_id": next_state, "match": match, "mask": mask,
                "oe0_op": oe0_op, "oe1_op": oe1_op, "tmr_op": tmr_op,
                "wire_op": wire_op, "flag_op": flag_op, "stuff_inject": stuff_inject,
                "word": word,
            })

    return engines, chip


def static_safety_check(engines, chip=None, filename="<input>", strict=True,
                        clock_hz=60_000_000, pad_delay_ns=10.0):
    if chip is None:
        chip = default_chip()
    errors = []
    oe_mask = chip["pin_oe_mask"]
    min_pad_cycles = max(2, int((pad_delay_ns * 1e-9) * clock_hz + 0.999) + 1)

    for idx, eng in enumerate(engines):
        if not eng["enable"]:
            continue
        if not eng["rules"]:
            errors.append(f"{filename}: engine {idx} enabled with 0 rules")
            continue

        # 1. Open-drain / push-pull electrical safety
        for r in eng["rules"]:
            if (r["oe0_op"] or r["oe1_op"]) and not (eng["od_mode"] or eng["pp_bidir"]):
                errors.append(f"{filename}:{r['lineno']}: [OD-HAZARD] oe0/oe1 used without od_mode=1 or pp_bidir=1")
            if not eng["allow_oe_fault"]:
                if r["oe0_op"] in (2, 3) and not ((oe_mask >> (2 * idx)) & 1):
                    errors.append(f"{filename}:{r['lineno']}: [OE-MASK] engine {idx} oe0 blocked by pin_oe_mask=0x{oe_mask:02x}")
                if r["oe1_op"] in (2, 3) and not ((oe_mask >> (2 * idx + 1)) & 1):
                    errors.append(f"{filename}:{r['lineno']}: [OE-MASK] engine {idx} oe1 blocked by pin_oe_mask=0x{oe_mask:02x}")

        # 2. State reachability from state 0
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
                errors.append(f"{filename}: [UNREACHABLE] engine {idx} state '{sname}' unreachable from state 0")

        # 3. Rule shadowing detection (14-bit match/mask)
        rules = eng["rules"]
        for i in range(len(rules)):
            for j in range(i + 1, len(rules)):
                mi, ki = rules[i]["match"], rules[i]["mask"]
                mj, kj = rules[j]["match"], rules[j]["mask"]
                if (ki & ~kj) == 0 and ((mi ^ mj) & ki) == 0:
                    errors.append(f"{filename}:{rules[j]['lineno']}: [SHADOWED] engine {idx} rule #{j} hidden by rule #{i}")

        # 4. Pad-aware timing margin check
        tmr_vals = {1: ("tmr_a", eng["tmr_a"]), 2: ("tmr_b", eng["tmr_b"]), 3: ("tmr_c", eng["tmr_c"])}
        for r in eng["rules"]:
            if r["tmr_op"] in tmr_vals:
                tname, tval = tmr_vals[r["tmr_op"]]
                if tval < 2:
                    errors.append(
                        f"{filename}:{r['lineno']}: [PAD-TIMING] {tname}={tval} < 2 cycles "
                        f"(min recommended for {pad_delay_ns:.0f}ns pad+mux={min_pad_cycles} cyc)"
                    )

    if errors and strict:
        raise CompileError("\n".join(errors))
    return errors


def pack_bitstream(engines, chip=None) -> bytes:
    if chip is None:
        chip = default_chip()
    out = bytearray()
    for eng in engines:
        for i in range(MAX_RULES):
            word = eng["rules"][i]["word"] if i < len(eng["rules"]) else 0
            out.extend(word.to_bytes(7, "little"))
        cfg0 = (
            (eng["enable"] & 1)
            | ((eng["dir_msb"] & 1) << 1)
            | ((eng["tx_src_fifo"] & 3) << 2)
            | ((eng["rx_dst_fifo"] & 3) << 4)
            | ((eng["od_mode"] & 1) << 6)
            | ((eng["pp_bidir"] & 1) << 7)
        )
        cfg1 = (
            (eng["init_out"] & 7)
            | ((eng["flag_sel"] & 3) << 3)
            | ((eng["codec_ev_sel"] & 3) << 5)
        )
        for v in (eng["tmr_a"], eng["tmr_b"], eng["tmr_c"]):
            out.extend(v.to_bytes(2, "little"))
        out.append(cfg0)
        out.append(cfg1)

    for idx in (0, 1):
        cc = engines[idx]["codec"]
        out.extend((cc["crc_poly"] & 0xFFFFFFFF).to_bytes(4, "little"))
        b4 = (
            (cc["crc_wsel"] & 7)
            | ((cc["crc_lsb"] & 1) << 3)
            | ((cc["crc_init_ones"] & 1) << 4)
            | ((cc["crc_xor_out"] & 1) << 5)
            | ((cc["stuff_mode"] & 3) << 6)
        )
        b5 = (
            (cc["line_mode"] & 3)
            | ((cc["init_nrzi"] & 1) << 2)
            | ((cc["enable"] & 1) << 3)
        )
        out.append(b4)
        out.append(b5)

    out.append(chip["pin_oe_mask"] & 0xFF)
    out.append(chip["trace_src"] & 1)
    out.extend(b"\x00\x00")
    assert len(out) == BITSTREAM_BYTES, f"Expected {BITSTREAM_BYTES} bytes, got {len(out)}"
    return bytes(out)


def compile_text(text: str, filename: str = "<input>", check_safety: bool = True,
                 return_chip: bool = False):
    engines, chip = parse_dsl(text, filename)
    if check_safety:
        static_safety_check(engines, chip, filename, strict=True)
    blob = pack_bitstream(engines, chip)
    if return_chip:
        return engines, chip, blob
    return engines, blob


def format_report(engines, chip, clock_hz=60_000_000):
    lines = [f"Micro-P4 v1.0 Timing & Resource Report @ {clock_hz/1e6:.1f} MHz (pin_oe_mask=0x{chip['pin_oe_mask']:02x})"]
    for idx, eng in enumerate(engines):
        if not eng["enable"]:
            continue
        tmrs = ", ".join(
            f"{n}={eng[n]} ({(eng[n]+1)*1e9/clock_hz:.1f} ns)"
            for n in ("tmr_a", "tmr_b", "tmr_c") if eng[n] > 0
        ) or "none"
        cc = eng["codec"]
        cc_str = f"codec=ON(line={cc['line_mode']},stuff={cc['stuff_mode']},poly=0x{cc['crc_poly']:x})" if cc["enable"] else "codec=OFF"
        lines.append(
            f"  ENG{idx}: {len(eng['rules']):2d}/16 rules, {len(eng['states']):2d}/16 states, "
            f"od={eng['od_mode']}, pp={eng['pp_bidir']}, {cc_str}, timers=[{tmrs}]"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Micro-P4 v1.0 Quad Protocol DSL Compiler")
    ap.add_argument("input", help="Input .dsl file")
    ap.add_argument("-o", "--out", help="Output .hex file")
    ap.add_argument("--json", help="Output JSON summary")
    ap.add_argument("--report", action="store_true", help="Print pad-aware timing & resource report")
    ap.add_argument("--clock-hz", type=int, default=60_000_000)
    args = ap.parse_args()
    p = Path(args.input)
    engs, chip, blob = compile_text(p.read_text(), str(p), return_chip=True)
    if args.out:
        Path(args.out).write_text("\n".join(f"{b:02x}" for b in blob) + "\n")
    if args.json:
        Path(args.json).write_text(json.dumps({"chip": chip, "engines": engs, "hex": blob.hex()}, indent=2))
    counts = ", ".join(f"eng{i}={len(engs[i]['rules'])}" for i in range(NUM_ENGINES))
    print(f"OK: {p} -> {len(blob)} bytes ({counts})")
    if args.report:
        print(format_report(engs, chip, args.clock_hz))
