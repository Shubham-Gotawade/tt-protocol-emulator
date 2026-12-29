#!/usr/bin/env python3
"""sim.py — Cycle-Exact Golden Reference Simulator for Micro-P4 Dual Match-Action ASIC."""

from collections import deque


class EngineState:
    def __init__(self, eng_dict):
        self.enable = eng_dict["enable"]
        self.dir_msb = eng_dict["dir_msb"]
        self.tx_src_fifo = eng_dict["tx_src_fifo"]
        self.rx_dst_fifo = eng_dict["rx_dst_fifo"]
        self.od_mode = eng_dict["od_mode"]
        self.init_out = eng_dict["init_out"]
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

    def step(self, ext_pins, tx_valid, tx_data):
        cur_s2, cur_s3 = self.sync2[:], self.sync3[:]
        self.sync3, self.sync2, self.sync1 = self.sync2[:], self.sync1[:], [p & 1 for p in ext_pins]
        if not self.enable:
            self.active = 0
            return False, False, 0

        shift_bit = ((self.shift_reg >> 7) & 1) if self.dir_msb else (self.shift_reg & 1)
        tmr_zero = 1 if self.tmr == 0 else 0
        cnt_zero = 1 if self.cnt == 0 else 0

        matched_word, matched_lvl = None, 0
        for w in self.rules:
            match, mask = w & 0xFFF, (w >> 12) & 0xFFF
            if not ((match >> 11) & 1):
                continue
            psel = (w >> 45) & 3
            plvl = cur_s2[psel]
            prise = 1 if (cur_s2[psel] == 1 and cur_s3[psel] == 0) else 0
            pfall = 1 if (cur_s2[psel] == 0 and cur_s3[psel] == 1) else 0
            ev = (
                (self.state & 0xF) | (tmr_zero << 4) | (cnt_zero << 5)
                | ((tx_valid & 1) << 6) | (shift_bit << 7) | (plvl << 8)
                | (prise << 9) | (pfall << 10) | (1 << 11)
            )
            if (ev & mask) == (match & mask):
                matched_word, matched_lvl = w, plvl
                break

        if matched_word is None:
            self.active = 0
            if self.tmr > 0:
                self.tmr -= 1
            return False, False, 0

        self.active = 1
        self.state = (matched_word >> 24) & 0xF
        out0_op = (matched_word >> 28) & 3
        out1_op = (matched_word >> 30) & 3
        out2_op = (matched_word >> 32) & 3
        oe0_op  = (matched_word >> 34) & 3
        oe1_op  = (matched_word >> 36) & 3
        tmr_op  = (matched_word >> 38) & 3
        cnt_op  = (matched_word >> 40) & 3
        shift_op = (matched_word >> 42) & 7

        if out0_op == 1: self.out[0] = 0
        elif out0_op == 2: self.out[0] = 1
        elif out0_op == 3: self.out[0] = shift_bit

        if out1_op == 1: self.out[1] = 0
        elif out1_op == 2: self.out[1] = 1
        elif out1_op == 3: self.out[1] ^= 1

        if out2_op == 1: self.out[2] = 0
        elif out2_op == 2: self.out[2] = 1
        elif out2_op == 3: self.out[2] ^= 1

        if oe0_op == 1: self.oe[0] = 0
        elif oe0_op == 2: self.oe[0] = 1
        elif oe0_op == 3: self.oe[0] = 0 if shift_bit else 1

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
        if shift_op in (1, 6):
            self.shift_reg = tx_data & 0xFF
            tx_pop = True
        elif shift_op == 2:
            self.shift_reg = ((self.shift_reg << 1) & 0xFF) if self.dir_msb else ((self.shift_reg >> 1) & 0xFF)
        elif shift_op in (3, 4):
            self.shift_reg = (((self.shift_reg << 1) & 0xFE) | matched_lvl) if self.dir_msb else ((self.shift_reg >> 1) | (matched_lvl << 7))
        elif shift_op == 5:
            rx_push, rx_data = True, self.shift_reg & 0xFF
        elif shift_op == 7:
            rx_push, rx_data = True, matched_lvl & 1
        return tx_pop, rx_push, rx_data


class ChipSim:
    def __init__(self, engines):
        self.eng = [EngineState(engines[0]), EngineState(engines[1])]
        self.host_tx = deque(maxlen=4)
        self.host_rx = deque(maxlen=4)
        self.token_fifo = deque(maxlen=4)

    def push_host_tx(self, b: int): self.host_tx.append(b & 0xFF)
    def pop_host_rx(self): return self.host_rx.popleft() if self.host_rx else None

    def tick(self, eng0_pins=(0, 0, 1, 1), eng1_pins=(0, 0, 1, 1)):
        src0 = self.token_fifo if self.eng[0].tx_src_fifo else self.host_tx
        src1 = self.token_fifo if self.eng[1].tx_src_fifo else self.host_tx
        tx_v0, tx_d0 = int(len(src0) > 0), (src0[0] if src0 else 0)
        tx_v1, tx_d1 = int(len(src1) > 0), (src1[0] if src1 else 0)

        pop0, push0, rxd0 = self.eng[0].step(eng0_pins, tx_v0, tx_d0)
        pop1, push1, rxd1 = self.eng[1].step(eng1_pins, tx_v1, tx_d1)

        if pop0 and src0: src0.popleft()
        if pop1 and src1: src1.popleft()
        if push0: (self.token_fifo if self.eng[0].rx_dst_fifo else self.host_rx).append(rxd0)
        if push1: (self.token_fifo if self.eng[1].rx_dst_fifo else self.host_rx).append(rxd1)
