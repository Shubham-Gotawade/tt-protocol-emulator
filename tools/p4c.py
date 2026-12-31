#!/usr/bin/env python3
"""p4c.py — Rulewire Protocol DSL Compiler & Pad-Aware Static Safety Verifier."""

import argparse
import json
import re
from pathlib import Path

NUM_ENGINES = 4
MAX_RULES, MAX_STATES = 16, 16
BITSTREAM_BYTES = 524  # 4*126 + 2*8 + 4

EVENT_BITS = {
    "tmr_zero": 4, "cnt_zero": 5, "tx_valid": 6, "shift_bit": 7,
    "pin_lvl": 8, "pin_rise": 9, "pin_fall": 10, "valid": 11,
    "flag_in": 12, "codec_ev": 13, "byte_eq": 14,
}
CODEC_EV_ALIASES = {"stuff_hit": 0, "crc_done": 1, "crc_zero": 2, "dpll_tick": 3}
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
RX_MODE_MAP = {"off": 0, "tx": 0, "nrz": 1, "nrzi": 2, "manchester": 3}
TMR_SRC_MAP = {"clk": 0, "sys": 0, "0": 0, "dpll": 1, "nco": 1, "codec": 1, "1": 1}
TRACE_SRC_MAP = {
    "0": 0, "pins": 0, "ext": 0,
    "1": 1, "oe": 1, "true": 1,
    "2": 2, "profiler": 2, "rules": 2,
    "3": 3, "telemetry": 3, "status": 3,
}
FIFO_SEL_MAP = {"0": 0, "host": 0, "1": 1, "tok0": 1, "token": 1, "2": 2, "tok1": 2}


class CompileError(Exception):
    pass


def empty_codec():
    return {
        "enable": 0, "crc_poly": 0, "crc_wsel": 4, "crc_lsb": 1,
        "crc_init_ones": 0, "crc_xor_out": 0, "stuff_mode": 0,
        "line_mode": 0, "init_nrzi": 0,
        "rx_mode": 0, "rx_pin_sel": 0, "rate_cfg": 0,
    }


def empty_engine():
    return {
        "enable": 0, "dir_msb": 0, "tx_src_fifo": 0, "rx_dst_fifo": 0,
        "od_mode": 0, "pp_bidir": 0, "init_out": 0, "flag_sel": 0,
        "codec_ev_sel": 0, "tmr_src": 0, "allow_oe_fault": 0,
        "match_val": 0, "match_mask": 0,
        "tmr_a": 0, "tmr_b": 0, "tmr_c": 0,
        "default_pin": 0, "states": {}, "rules": [],
        "codec": empty_codec(),
    }


def default_chip():
    return {
        "pin_oe_mask": 0xFF,
        "trace_src": 0,
        "auto_trig_oe": 0,
        "auto_trig_flag0": 0,
    }


def parse_bool(v: str) -> int:
    return 1 if v.lower() in ("1", "true", "yes", "on") else 0


def parse_dsl(text: str, filename: str = "<input>"):
    engines = [empty_engine() for _ in range(NUM_ENGINES)]
    chip = default_chip()
    cur_eng, cur_state = 0, None
    raw_rules = [[] for _ in range(NUM_ENGINES)]
    dpll_period_set = [None, None]
    dpll_sample_set = [None, None]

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
                if v.lower() not in TRACE_SRC_MAP:
                    raise CompileError(f"{filename}:{lineno}: invalid trace_src '{v}'")
                chip["trace_src"] = TRACE_SRC_MAP[v.lower()]
            elif k in ("auto_trig_oe", "auto_trig_flag0"):
                chip[k] = parse_bool(v)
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
            elif k == "tmr_src":
                if v.lower() not in TMR_SRC_MAP:
                    raise CompileError(f"{filename}:{lineno}: invalid tmr_src '{v}'")
                eng["tmr_src"] = TMR_SRC_MAP[v.lower()]
            elif k in ("match_val", "match_mask"):
                val = int(v, 0)
                if not (0 <= val <= 0xFF):
                    raise CompileError(f"{filename}:{lineno}: {k} must be 0..255")
                eng[k] = val
                if k == "match_val" and eng["match_mask"] == 0:
                    eng["match_mask"] = 0xFF
            elif k in ("codec", "crc_poly", "crc_width", "crc_lsb", "crc_init_ones",
                       "crc_xor_out", "stuff_mode", "line_mode", "init_nrzi",
                       "rx_mode", "rx_pin", "dpll_period", "dpll_sample", "nco_inc"):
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
                elif k == "rx_mode":
                    if v.lower() not in RX_MODE_MAP:
                        raise CompileError(f"{filename}:{lineno}: unknown rx_mode '{v}'")
                    cc["rx_mode"] = RX_MODE_MAP[v.lower()]
                elif k == "rx_pin":
                    if v.upper() not in PIN_SEL_MAP:
                        raise CompileError(f"{filename}:{lineno}: unknown rx_pin '{v}'")
                    cc["rx_pin_sel"] = PIN_SEL_MAP[v.upper()]
                elif k == "dpll_period":
                    val = int(v, 0)
                    if not (2 <= val <= 255):
                        raise CompileError(f"{filename}:{lineno}: dpll_period must be 2..255")
                    dpll_period_set[cur_eng] = val
                elif k == "dpll_sample":
                    val = int(v, 0)
                    if not (1 <= val <= 255):
                        raise CompileError(f"{filename}:{lineno}: dpll_sample must be 1..255")
                    dpll_sample_set[cur_eng] = val
                elif k == "nco_inc":
                    val = int(v, 0)
                    if not (0 <= val <= 65535):
                        raise CompileError(f"{filename}:{lineno}: nco_inc must be 0..65535")
                    cc["rate_cfg"] = val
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

    # Finalize DPLL rate_cfg packing for engines 0 & 1
    for idx in (0, 1):
        cc = engines[idx]["codec"]
        if cc["rx_mode"] != 0:
            per = dpll_period_set[idx] if dpll_period_set[idx] is not None else 40
            if dpll_sample_set[idx] is not None:
                smp = dpll_sample_set[idx]
            else:
                smp = max(1, (3 * per) // 4) if cc["rx_mode"] == 3 else max(1, per // 2)
            cc["rate_cfg"] = ((smp & 0xFF) << 8) | (per & 0xFF)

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

            # 58-bit Rule Word: [14:0]=match, [29:15]=mask, [57:30]=28b action
            word = (
                (match & 0x7FFF)
                | ((mask & 0x7FFF) << 15)
                | ((next_state & 0xF) << 30)
                | ((out0_op & 3) << 34)
                | ((out1_op & 3) << 36)
                | ((out2_op & 3) << 38)
                | ((oe0_op & 3) << 40)
                | ((oe1_op & 3) << 42)
                | ((tmr_op & 3) << 44)
                | ((cnt_op & 3) << 46)
                | ((shift_op & 7) << 48)
                | ((pin_sel & 3) << 51)
                | ((wire_op & 3) << 53)
                | ((flag_op & 3) << 55)
                | ((stuff_inject & 1) << 57)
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

        # 3. Rule shadowing detection (15-bit match/mask)
        rules = eng["rules"]
        for i in range(len(rules)):
            for j in range(i + 1, len(rules)):
                mi, ki = rules[i]["match"], rules[i]["mask"]
                mj, kj = rules[j]["match"], rules[j]["mask"]
                if (ki & ~kj) == 0 and ((mi ^ mj) & ki) == 0:
                    errors.append(f"{filename}:{rules[j]['lineno']}: [SHADOWED] engine {idx} rule #{j} hidden by rule #{i}")

        # 4. Pad-aware timing margin check (in sys_clk mode; tmr_src=1 counts codec bit ticks)
        if eng["tmr_src"] == 0:
            tmr_vals = {1: ("tmr_a", eng["tmr_a"]), 2: ("tmr_b", eng["tmr_b"]), 3: ("tmr_c", eng["tmr_c"])}
            for r in eng["rules"]:
                if r["tmr_op"] in tmr_vals:
                    tname, tval = tmr_vals[r["tmr_op"]]
                    if tval < 2:
                        errors.append(
                            f"{filename}:{r['lineno']}: [PAD-TIMING] {tname}={tval} < 2 cycles "
                            f"(min recommended for {pad_delay_ns:.0f}ns pad+mux={min_pad_cycles} cyc)"
                        )

        # 5. DPLL / NCO lane & timing certificate
        cc = eng["codec"]
        if eng["tmr_src"] == 1 and idx not in (0, 1):
            errors.append(f"{filename}: [CODEC-LANE] engine {idx} cannot use tmr_src=dpll/nco (only engines 0..1)")
        if cc["enable"] and cc["rx_mode"] != 0:
            per = cc["rate_cfg"] & 0xFF
            smp = (cc["rate_cfg"] >> 8) & 0xFF
            if per < 4 or smp >= per:
                errors.append(
                    f"{filename}: [PAD-TIMING] engine {idx} invalid DPLL window period={per}, sample={smp} "
                    f"(require period >= 4 cycles & sample < period)"
                )

    if errors and strict:
        raise CompileError("\n".join(errors))
    return errors


def pack_bitstream(engines, chip=None) -> bytes:
    if chip is None:
        chip = default_chip()
    out = bytearray()
    for eng in engines:
        # Pack 16 x 58-bit rules = 928 bits = 116 bytes LSB-first
        rules_bits = 0
        for i in range(MAX_RULES):
            word = eng["rules"][i]["word"] if i < len(eng["rules"]) else 0
            rules_bits |= (word & ((1 << 58) - 1)) << (i * 58)
        out.extend(rules_bits.to_bytes(116, "little"))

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
            | ((eng["tmr_src"] & 1) << 7)
        )
        for v in (eng["tmr_a"], eng["tmr_b"], eng["tmr_c"]):
            out.extend(v.to_bytes(2, "little"))
        out.append(cfg0)
        out.append(cfg1)
        out.append(eng["match_val"] & 0xFF)
        out.append(eng["match_mask"] & 0xFF)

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
            | ((cc["rx_mode"] & 3) << 4)
            | ((cc["rx_pin_sel"] & 3) << 6)
        )
        out.append(b4)
        out.append(b5)
        out.extend((cc["rate_cfg"] & 0xFFFF).to_bytes(2, "little"))

    g1 = (
        (chip["trace_src"] & 3)
        | ((chip.get("auto_trig_oe", 0) & 1) << 2)
        | ((chip.get("auto_trig_flag0", 0) & 1) << 3)
    )
    out.append(chip["pin_oe_mask"] & 0xFF)
    out.append(g1)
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
    lines = [
        f"Rulewire Pad-Aware Timing & Resource Certificate @ {clock_hz/1e6:.1f} MHz "
        f"(pin_oe_mask=0x{chip['pin_oe_mask']:02x}, trace_src={chip['trace_src']})"
    ]
    for idx, eng in enumerate(engines):
        if not eng["enable"]:
            continue
        tmrs = ", ".join(
            f"{n}={eng[n]} ({(eng[n]+1)*1e9/clock_hz:.1f} ns)"
            for n in ("tmr_a", "tmr_b", "tmr_c") if eng[n] > 0
        ) or "none"
        cc = eng["codec"]
        if cc["enable"]:
            if cc["rx_mode"]:
                per, smp = cc["rate_cfg"] & 0xFF, (cc["rate_cfg"] >> 8) & 0xFF
                cc_str = f"codec=RX(mode={cc['rx_mode']},per={per},smp={smp},stuff={cc['stuff_mode']},poly=0x{cc['crc_poly']:x})"
            elif cc["rate_cfg"]:
                baud = clock_hz * cc["rate_cfg"] / 65536.0
                cc_str = f"codec=NCO({baud:.1f} Hz,inc={cc['rate_cfg']},poly=0x{cc['crc_poly']:x})"
            else:
                cc_str = f"codec=TX(line={cc['line_mode']},stuff={cc['stuff_mode']},poly=0x{cc['crc_poly']:x})"
        else:
            cc_str = "codec=OFF"
        bm = f", match=0x{eng['match_val']:02x}/0x{eng['match_mask']:02x}" if eng["match_mask"] else ""
        lines.append(
            f"  ENG{idx}: {len(eng['rules']):2d}/16 rules, {len(eng['states']):2d}/16 states, "
            f"od={eng['od_mode']}, pp={eng['pp_bidir']}, tmr_src={eng['tmr_src']}{bm}, {cc_str}, timers=[{tmrs}]"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Rulewire Protocol DSL Compiler & Pad-Aware Static Verifier")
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
