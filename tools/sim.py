#!/usr/bin/env python3
"""sim.py — Cycle-Exact Golden Reference Simulator for Micro-P4 v1.0 Quad ASIC."""

from collections import deque

WSEL_TO_BITS = {0: 5, 1: 8, 2: 15, 3: 16, 4: 32}


class WireCodecSim:
    def __init__(self, cc_dict):
        self.enable = cc_dict["enable"]
        self.crc_poly = cc_dict["crc_poly"] & 0xFFFFFFFF
        self.crc_wsel = cc_dict["crc_wsel"]
        self.width = WSEL_TO_BITS.get(self.crc_wsel, 32)
        self.mask = (1 << self.width) - 1
        self.crc_lsb = cc_dict["crc_lsb"]
        self.crc_init_ones = cc_dict["crc_init_ones"]
        self.crc_xor_out = cc_dict["crc_xor_out"]
        self.stuff_mode = cc_dict["stuff_mode"]
        self.line_mode = cc_dict["line_mode"]
        self.init_nrzi = cc_dict["init_nrzi"]
        self.reset()

    def reset(self):
        self.crc_reg = self.mask if self.crc_init_ones else 0
        self.crc_rem = self.width
        self.run_cnt = 0
        self.last_bit = 0
        self.has_bit = 0
        self.nrzi_state = self.init_nrzi

    @property
    def crc_out_bit(self):
        b = (self.crc_reg & 1) if self.crc_lsb else ((self.crc_reg >> (self.width - 1)) & 1)
        return b ^ self.crc_xor_out

    @property
    def crc_zero(self):
        return 1 if (self.crc_reg & self.mask) == 0 else 0

    @property
    def crc_done(self):
        return 1 if self.crc_rem == 0 else 0

    @property
    def stuff_hit(self):
        if self.stuff_mode == 1: return 1 if self.run_cnt >= 6 else 0
        if self.stuff_mode in (2, 3): return 1 if self.run_cnt >= 5 else 0
        return 0

    @property
    def stuff_val(self):
        return (1 - self.last_bit) if self.stuff_mode == 2 else 0

    def wire_out(self, raw_out):
        if not self.enable or self.line_mode == 0:
            return list(raw_out)
        r0, r1, r2 = raw_out
        if self.line_mode == 1:
            if r2: return [0, 0, 1]
            return [self.nrzi_state, 1 - self.nrzi_state, 0]
        if self.line_mode == 2:
            if r2: return [0, 0, 1]
            m = r0 ^ (1 - r1)
            return [m, 1 - m, 0]
        return [self.nrzi_state, r1, r2]

    def step(self, crc_step, crc_shift_out, crc_reset, bit_in, stuff_strobe, stuff_bit_in):
        if crc_reset:
            self.reset()
            return
        if crc_step:
            if self.crc_lsb:
                fb = (self.crc_reg & 1) ^ (bit_in & 1)
                self.crc_reg = ((self.crc_reg >> 1) ^ (self.crc_poly if fb else 0)) & self.mask
            else:
                fb = ((self.crc_reg >> (self.width - 1)) & 1) ^ (bit_in & 1)
                self.crc_reg = (((self.crc_reg << 1) ^ (self.crc_poly if fb else 0)) & self.mask)
        elif crc_shift_out:
            self.crc_reg = (self.crc_reg >> 1) if self.crc_lsb else ((self.crc_reg << 1) & self.mask)
            if self.crc_rem > 0:
                self.crc_rem -= 1
        if stuff_strobe:
            if stuff_bit_in == 0:
                self.nrzi_state ^= 1
            if self.stuff_mode in (1, 3):
                self.run_cnt = min(7, self.run_cnt + 1) if stuff_bit_in else 0
            elif self.stuff_mode == 2:
                if self.has_bit and (stuff_bit_in == self.last_bit):
                    self.run_cnt = min(7, self.run_cnt + 1)
                else:
                    self.run_cnt = 1
                self.last_bit = stuff_bit_in
                self.has_bit = 1


class EngineState:
    def __init__(self, eng_dict):
        self.enable = eng_dict["enable"]
        self.dir_msb = eng_dict["dir_msb"]
        self.tx_src_fifo = eng_dict["tx_src_fifo"]
        self.rx_dst_fifo = eng_dict["rx_dst_fifo"]
        self.od_mode = eng_dict["od_mode"]
        self.pp_bidir = eng_dict.get("pp_bidir", 0)
        self.init_out = eng_dict["init_out"]
        self.flag_sel = eng_dict.get("flag_sel", 0)
        self.codec_ev_sel = eng_dict.get("codec_ev_sel", 0)
        self.tmr_a = eng_dict["tmr_a"]
        self.tmr_b = eng_dict["tmr_b"]
        self.tmr_c = eng_dict["tmr_c"]
        self.rules = [r["word"] for r in eng_dict["rules"]] + [0] * (16 - len(eng_dict["rules"]))
        self.reset_runtime()

    def reset_runtime(self):
        self.state = self.tmr = self.cnt = self.shift_reg = self.active = 0
        self.out = [(self.init_out >> i) & 1 for i in range(3)]
        self.oe = [0, 0]
        self.sync1 = [0, 0, 0, 0]
        self.sync2 = [0, 0, 0, 0]
        self.sync3 = [0, 0, 0, 0]

    def step(self, ext_pins, tx_valid, tx_data, shared_flags=0, codec=None):
        cur_s2, cur_s3 = self.sync2[:], self.sync3[:]
        self.sync3, self.sync2, self.sync1 = self.sync2[:], self.sync1[:], [p & 1 for p in ext_pins]
        if not self.enable:
            self.active = 0
            return {"tx_pop": False, "rx_push": False, "rx_data": 0,
                    "flag_set": False, "flag_clr": False, "trace_trig": False,
                    "wc": (False, False, False, 0, False, 0)}

        shift_bit = ((self.shift_reg >> 7) & 1) if self.dir_msb else (self.shift_reg & 1)
        tmr_zero = 1 if self.tmr == 0 else 0
        cnt_zero = 1 if self.cnt == 0 else 0
        flag_in = (shared_flags >> self.flag_sel) & 1
        if codec is None:
            codec_ev, crc_out_bit, stuff_val = 0, 0, 0
        else:
            crc_out_bit, stuff_val = codec.crc_out_bit, codec.stuff_val
            if self.codec_ev_sel == 1: codec_ev = codec.crc_done
            elif self.codec_ev_sel == 2: codec_ev = codec.crc_zero
            else: codec_ev = codec.stuff_hit

        matched_word, matched_lvl = None, 0
        for w in self.rules:
            match, mask = w & 0x3FFF, (w >> 14) & 0x3FFF
            if not ((match >> 11) & 1):
                continue
            psel = (w >> 49) & 3
            plvl = cur_s2[psel]
            prise = 1 if (cur_s2[psel] == 1 and cur_s3[psel] == 0) else 0
            pfall = 1 if (cur_s2[psel] == 0 and cur_s3[psel] == 1) else 0
            ev = (
                (self.state & 0xF) | (tmr_zero << 4) | (cnt_zero << 5)
                | ((tx_valid & 1) << 6) | (shift_bit << 7) | (plvl << 8)
                | (prise << 9) | (pfall << 10) | (1 << 11)
                | (flag_in << 12) | (codec_ev << 13)
            )
            if (ev & mask) == (match & mask):
                matched_word, matched_lvl = w, plvl
                break

        if matched_word is None:
            self.active = 0
            if self.tmr > 0:
                self.tmr -= 1
            return {"tx_pop": False, "rx_push": False, "rx_data": 0,
                    "flag_set": False, "flag_clr": False, "trace_trig": False,
                    "wc": (False, False, False, 0, False, 0)}

        self.active = 1
        self.state   = (matched_word >> 28) & 0xF
        out0_op      = (matched_word >> 32) & 3
        out1_op      = (matched_word >> 34) & 3
        out2_op      = (matched_word >> 36) & 3
        oe0_op       = (matched_word >> 38) & 3
        oe1_op       = (matched_word >> 40) & 3
        tmr_op       = (matched_word >> 42) & 3
        cnt_op       = (matched_word >> 44) & 3
        shift_op     = (matched_word >> 46) & 7
        wire_op      = (matched_word >> 51) & 3
        flag_op      = (matched_word >> 53) & 3
        stuff_inject = (matched_word >> 55) & 1

        tx_first_bit = ((tx_data >> 7) & 1) if self.dir_msb else (tx_data & 1)
        eff_shift_bit = tx_first_bit if shift_op in (1, 6) else shift_bit

        if stuff_inject:
            self.out[0] = stuff_val
        elif wire_op == 2 and out0_op == 0:
            self.out[0] = crc_out_bit
        else:
            if out0_op == 1: self.out[0] = 0
            elif out0_op == 2: self.out[0] = 1
            elif out0_op == 3: self.out[0] = eff_shift_bit

        if out1_op == 1: self.out[1] = 0
        elif out1_op == 2: self.out[1] = 1
        elif out1_op == 3: self.out[1] ^= 1

        if out2_op == 1: self.out[2] = 0
        elif out2_op == 2: self.out[2] = 1
        elif out2_op == 3: self.out[2] ^= 1

        if oe0_op == 1: self.oe[0] = 0
        elif oe0_op == 2: self.oe[0] = 1
        elif oe0_op == 3: self.oe[0] = 0 if eff_shift_bit else 1

        if oe1_op == 1: self.oe[1] = 0
        elif oe1_op == 2: self.oe[1] = 1
        elif oe1_op == 3: self.oe[1] ^= 1

        if tmr_op == 0:
            if self.tmr > 0: self.tmr -= 1
        elif tmr_op == 1: self.tmr = self.tmr_a
        elif tmr_op == 2: self.tmr = self.tmr_b
        elif tmr_op == 3: self.tmr = self.tmr_c

        if cnt_op == 1: self.cnt = 8
        elif cnt_op == 2 and self.cnt > 0: self.cnt -= 1
        elif cnt_op == 3: self.cnt = 7

        tx_pop = rx_push = False
        rx_data = 0
        if shift_op == 1:
            self.shift_reg = tx_data & 0xFF
            tx_pop = True
        elif shift_op == 6:
            self.shift_reg = ((tx_data << 1) & 0xFF) if self.dir_msb else ((tx_data >> 1) & 0xFF)
            tx_pop = True
        elif shift_op == 2:
            self.shift_reg = ((self.shift_reg << 1) & 0xFF) if self.dir_msb else ((self.shift_reg >> 1) & 0xFF)
        elif shift_op in (3, 4):
            self.shift_reg = (((self.shift_reg << 1) & 0xFE) | matched_lvl) if self.dir_msb else ((self.shift_reg >> 1) | (matched_lvl << 7))
        elif shift_op == 5:
            rx_push, rx_data = True, self.shift_reg & 0xFF
        elif shift_op == 7:
            rx_push, rx_data = True, matched_lvl & 1

        wc_step = (not stuff_inject) and (wire_op == 1)
        wc_shout = (not stuff_inject) and (wire_op == 2)
        wc_rst = (wire_op == 3)
        wc_sstrb = bool(stuff_inject) or (wire_op in (1, 2))
        wc_sbit = stuff_val if stuff_inject else (crc_out_bit if wire_op == 2 else eff_shift_bit)
        return {
            "tx_pop": tx_pop, "rx_push": rx_push, "rx_data": rx_data,
            "flag_set": (flag_op == 1), "flag_clr": (flag_op == 2), "trace_trig": (flag_op == 3),
            "wc": (wc_step, wc_shout, wc_rst, eff_shift_bit, wc_sstrb, wc_sbit),
        }


class ChipSim:
    def __init__(self, engines, chip=None):
        self.eng = [EngineState(e) for e in engines]
        self.wc = [WireCodecSim(engines[0]["codec"]), WireCodecSim(engines[1]["codec"])]
        self.pin_oe_mask = chip["pin_oe_mask"] if chip else 0xFF
        self.host_tx = deque(maxlen=8)
        self.host_rx = deque(maxlen=8)
        self.tok0 = deque(maxlen=8)
        self.tok1 = deque(maxlen=8)
        self.shared_flags = 0
        self.oe_fault = 0

    def push_host_tx(self, b: int): self.host_tx.append(b & 0xFF)
    def pop_host_rx(self): return self.host_rx.popleft() if self.host_rx else None

    def wire_out(self, idx):
        if idx in (0, 1):
            return self.wc[idx].wire_out(self.eng[idx].out)
        return list(self.eng[idx].out)

    def _get_src(self, sel):
        return self.tok0 if sel == 1 else (self.tok1 if sel == 2 else self.host_tx)

    def _get_dst(self, sel):
        return self.tok0 if sel == 1 else (self.tok1 if sel == 2 else self.host_rx)

    def tick(self, eng0_pins=(0, 0, 1, 1), eng1_pins=(0, 0, 1, 1),
             eng2_pins=(0, 0, 1, 1), eng3_pins=(0, 0, 1, 1)):
        pins_all = [eng0_pins, eng1_pins, eng2_pins, eng3_pins]
        tx_snaps = []
        for i in range(4):
            src = self._get_src(self.eng[i].tx_src_fifo)
            tx_snaps.append((int(len(src) > 0), src[0] if src else 0))

        cur_flags = self.shared_flags
        res = []
        for i in range(4):
            cc = self.wc[i] if i in (0, 1) else None
            r = self.eng[i].step(pins_all[i], tx_snaps[i][0], tx_snaps[i][1], cur_flags, cc)
            res.append(r)

        for i in (0, 1):
            self.wc[i].step(*res[i]["wc"])

        for i in range(4):
            if res[i]["flag_set"]: self.shared_flags |= (1 << i)
            elif res[i]["flag_clr"]: self.shared_flags &= ~(1 << i)

        # Pop at most once per FIFO per cycle
        popped = set()
        for i in range(4):
            if res[i]["tx_pop"]:
                sel = self.eng[i].tx_src_fifo
                key = sel if sel in (1, 2) else 0
                if key not in popped:
                    src = self._get_src(sel)
                    if src: src.popleft()
                    popped.add(key)

        pushed = set()
        for i in range(4):
            if res[i]["rx_push"]:
                sel = self.eng[i].rx_dst_fifo
                key = sel if sel in (1, 2) else 0
                if key not in pushed:
                    self._get_dst(sel).append(res[i]["rx_data"])
                    pushed.add(key)

        raw_oe = 0
        for i in range(4):
            e = self.eng[i]
            if e.enable and (e.od_mode or e.pp_bidir):
                raw_oe |= ((e.oe[0] & 1) << (2 * i)) | ((e.oe[1] & 1) << (2 * i + 1))
        if raw_oe & (~self.pin_oe_mask & 0xFF):
            self.oe_fault = 1
