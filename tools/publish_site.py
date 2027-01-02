#!/usr/bin/env python3
"""
Syncs artifacts/private_kit/site_v2/ to frozen silicon (v2.0-rulewire-silicon,
commit 978421e, GDS Run #53096002401, 42/42 RTL & GLS, 10/10 unbounded formal,
external clock-drift DPLL stress) and publishes it into docs/ for GitHub Pages.
Zero changes to src/ or src/config.json.
"""

import json
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SITE_SRC = REPO / "artifacts/private_kit/site_v2"
DOCS_DIR = REPO / "docs"


def replace_exact(text: str, old: str, new: str, label: str) -> str:
    if old not in text:
        raise RuntimeError(f"Pattern not found while patching {label}: {old[:80]!r}")
    return text.replace(old, new, 1)


def main():
    assert SITE_SRC.is_dir(), f"Missing {SITE_SRC}"
    die_webp = DOCS_DIR / "assets/die_8x4.webp"
    assert die_webp.exists(), f"Missing {die_webp} — compress gds_render.png first!"
    assert die_webp.stat().st_size < 400_000, f"{die_webp} exceeds 400 KB!"

    # 1. Write exact frozen ppa.json (Run #53096002401 + 42/42 RTL & GLS + 10/10 unbounded formal)
    ppa = {
        "commit": "978421e (v2.0-rulewire-silicon · Run #53096002401)",
        "shuttle": "ttihp27a",
        "pdk": "IHP SG13CMOS5L (130nm)",
        "tiles": "8x4",
        "top_module": "tt_um_shubham_gotawade_proto",
        "target_mhz": 60.0,
        "clock_period_ns": 16.667,
        "utilization_pct": 62.96,
        "stdcells": 43989,
        "area_um2": 760702,
        "power_mw_typ": 29.78,
        "antenna_diodes": 99,
        "drc_magic": 0,
        "lvs_errors": 0,
        "antenna_errors": 0,
        "precheck": "10 / 10 PASS",
        "corners": [
            {"name": "Slow (SS)",    "pvt": "1.08 V, 125 \u00b0C", "fmax_mhz": 71.70,  "setup_ns": 2.72,  "hold_ns": 0.597},
            {"name": "Typical (TT)", "pvt": "1.20 V, 25 \u00b0C",  "fmax_mhz": 112.79, "setup_ns": 7.80,  "hold_ns": 0.281},
            {"name": "Fast (FF)",    "pvt": "1.32 V, -40 \u00b0C", "fmax_mhz": 146.96, "setup_ns": 9.86,  "hold_ns": 0.105}
        ],
        "verification": {
            "cocotb": "42 / 42",
            "gls": "42 / 42",
            "protocols": "18 families (37 configs)",
            "formal": "10 / 10 UNBOUNDED PROVE",
            "mutation": "26 / 26 (100%)",
            "fuzz_cycles": "237,500",
            "fuzz_seeds": "100 / 100",
            "sigrok": "16 / 16",
            "drift_gls": "3 / 3 (+/-1.5% USB, +/-1.2% CAN, +1000 ppm 10BASE-T)",
            "hazards": "6 / 6 caught"
        }
    }
    (SITE_SRC / "data/ppa.json").write_text(json.dumps(ppa, indent=2) + "\n")

    # 2. Patch index.html cleanly from site_v2 -> docs/index.html
    html = (SITE_SRC / "index.html").read_text()

    replacements_html = [
        (
            "Every 16.67 ns clock edge, 64 rules evaluate wire state, hardware DPLLs, programmable CRCs, and 1-cycle byte matchers simultaneously.",
            "Every 16.67 ns clock edge, 64 parallel rules evaluate wire state, hardware DPLLs, programmable CRCs, and 1-cycle byte matchers—with formally proved hitless 126 B per-engine partial reconfiguration (<code>reconfig_guard</code>) and zero SRAM macros."
        ),
        (
            'id="plate-corners">66.8 / 105.0 / 155.3 MHz</span>',
            'id="plate-corners">71.7 / 112.8 / 147.0 MHz</span>'
        ),
        (
            'id="kpi-slow">66.82 MHz</div>',
            'id="kpi-slow">71.70 MHz</div>'
        ),
        (
            'id="kpi-slow-sub">1.08 V / 125 °C (+1.701 ns setup)</div>',
            'id="kpi-slow-sub">1.08 V / 125 °C (+2.72 ns setup)</div>'
        ),
        (
            '<div class="spec-num">37 protocols</div>\n          <div class="spec-lbl">524-Byte Bitstreams</div>',
            '<div class="spec-num">18 families</div>\n          <div class="spec-lbl">37 Public .dsl Configs</div>'
        ),
        (
            'id="kpi-cells">44,608 cells · 63.39% util</div>',
            'id="kpi-cells">43,989 cells · 62.96% util · 10/10 Precheck</div>'
        ),
        (
            "lifting slow-corner Fmax to 66.82 MHz.",
            "lifting slow-corner Fmax to 71.70 MHz (+2.72 ns setup margin)."
        ),
        (
            '<span class="chip">+1.701 ns SS setup</span>',
            '<span class="chip">+2.72 ns SS setup</span>'
        ),
        (
            "while <code>pin_oe_mask</code> blocks illegal drives and latches sticky <code>oe_fault</code>.</p>\n            <div class=\"step-chips\"><span class=\"chip\">od_mode interlock</span><span class=\"chip\">sticky oe_fault</span><span class=\"chip\">6/6 p4c hazards</span></div>",
            "while <code>pin_oe_mask</code> blocks illegal drives and latches sticky <code>oe_fault</code>. During live 126 B / 134 B partial swaps (<code>cmd 0x09</code>, ~67.2 µs @ 15 MHz SPI for policy hot-patching &amp; phase transitions), <code>reconfig_guard</code> isolates only the target slice (Hi-Z <code>uio_oe=2'b00</code>, glitch-free <code>uo</code> hold) while peer engines and FIFOs stay live.</p>\n            <div class=\"step-chips\"><span class=\"chip\">reconfig_guard</span><span class=\"chip\">od_mode interlock</span><span class=\"chip\">sticky oe_fault</span><span class=\"chip\">6/6 p4c hazards</span></div>"
        ),
        (
            "SS 66.82 MHz (+1.701 ns slack)",
            "SS 71.70 MHz (+2.72 ns slack)"
        ),
        (
            "Beyond 36 Cocotb tests, every RTL VCD from 16 distinct protocols was fed into the third-party <code>sigrok-cli</code> protocol decoder suite with zero glue scripts.",
            "All 42 Cocotb suites pass identically on RTL and on the routed 6.3 MB post-PnR gate-level netlist—including external clock-drift DPLL stress (±1.5% USB LS, ±1.2% CAN + jitter, +1,000 ppm external 10BASE-T)—alongside 16 independent <code>sigrok-cli</code> VCD decodes. Every test is public and reproducible from <code>git clone</code>."
        ),
        (
            '<div class="pillar-val">36 / 36</div>\n          <div class="pillar-name">Cocotb + GLS</div>\n          <div class="pillar-sub">37 protocols compiled to 524 B</div>',
            '<div class="pillar-val">42 / 42</div>\n          <div class="pillar-name">RTL &amp; Post-PnR GLS</div>\n          <div class="pillar-sub">Incl. ±1.5% / +1,000 ppm DPLL drift</div>'
        ),
        (
            '<div class="pillar-val">8 / 8</div>\n          <div class="pillar-name">SymbiYosys PROVE</div>\n          <div class="pillar-sub">Unbounded k-induction + COVER</div>',
            '<div class="pillar-val">10 / 10</div>\n          <div class="pillar-name">Unbounded Formal</div>\n          <div class="pillar-sub">Yices2 + ABC PDR PROVE &amp; COVER</div>'
        ),
        (
            '<div class="pillar-val">24 / 24</div>\n          <div class="pillar-name">Mutation Kill</div>\n          <div class="pillar-sub">100.0% fault detection score</div>',
            '<div class="pillar-val">26 / 26</div>\n          <div class="pillar-name">Mutation Kill</div>\n          <div class="pillar-sub">100.0% incl. reconfig_guard</div>'
        ),
        (
            "Awaiting Final GDS Render (#53087858036)",
            "Signed-Off GDS Render (Run #53096002401)"
        ),
        (
            "IHP 130nm CMOS5L · 8×4 tiles · 765,896 µm² · 44,608 cells",
            "IHP 130nm CMOS5L · 8×4 tiles · 760,702 µm² · 43,989 cells"
        ),
        (
            'id="die-commit-meta">Baseline a6628ad</span>',
            'id="die-commit-meta">v2.0-rulewire-silicon (978421e · Run #53096002401)</span>'
        ),
        (
            'id="ppa-area">765,896 µm² (63.39% utilization)</td><td id="ppa-cells">44,608 cells</td>',
            'id="ppa-area">760,702 µm² (62.96% utilization)</td><td id="ppa-cells">43,989 cells</td>'
        ),
        (
            'id="ppa-power">29.90 mW</td>',
            'id="ppa-power">29.78 mW</td>'
        ),
        (
            'id="ppa-signoff" style="color:var(--forest);font-weight:600;">0 / 0 / 0</td>',
            'id="ppa-signoff" style="color:var(--forest);font-weight:600;">0 / 0 / 0 · 10/10 Precheck</td>'
        ),
        (
            '<tr><td>Compiler Static Guard</td><td colspan="3">Pad-aware DSL verifier (<code>tools/p4c.py</code>)</td><td>6 / 6 hazards</td></tr>',
            '<tr><td>External DPLL Drift (GLS)</td><td colspan="3">USB ±1.5%, CAN ±1.2% + jitter, 10BASE-T +1,000 ppm</td><td style="color:var(--forest);font-weight:600;">3 / 3 PASS</td></tr>\n              <tr><td>Compiler Static Guard</td><td colspan="3">Pad-aware DSL verifier + 16.667 ns cert (<code>p4c</code>/<code>cert</code>)</td><td>37 / 37 OK</td></tr>'
        ),
        (
            '<div class="kicker">IEEE Manuscript</div>\n            <h3>5-Page Silicon &amp; Architecture Paper</h3>\n            <p>Full IEEEtran write-up covering the 4×16 match-action ISA, depth-4 priority-tree timing closure, 75%-blanked Manchester DPLL, formal safety invariants, and 3-corner SG13CMOS5L signoff.</p>\n          </div>\n          <a class="btn btn-ghost" href="https://github.com/Shubham-Gotawade/tt-protocol-emulator" target="_blank" rel="noopener">View Manuscript &amp; Figures ↗</a>',
            '<div class="kicker">Technical Report</div>\n            <h3>5-Page Architecture &amp; Silicon Brief</h3>\n            <p>Full technical report detailing the 4×16 match-action ISA, depth-4 priority-tree timing closure (71.70 MHz slow), hitless 126 B partial reconfiguration (<code>reconfig_guard</code>), external clock-drift DPLL stress, and 3-corner SG13CMOS5L signoff.</p>\n          </div>\n          <a class="btn btn-ghost" href="assets/rulewire_paper.pdf" target="_blank" rel="noopener">Read Technical Report (PDF) ↗</a>'
        ),
        (
            "<h3>Lint, Formal, Mutation &amp; 36-Test Suite</h3>\n            <p>Zero proprietary dependencies. Every bitstream compiles to an exact 524-byte image verified against Verilator, Icarus, SymbiYosys, and sigrok-cli.</p>\n          </div>\n          <pre class=\"code-snippet\">make lint\nmake formal\npython3 tools/p4c.py --selftest\npython3 tools/mutate.py</pre>",
            "<h3>3-Second Judge Replay &amp; 42-Test Suite</h3>\n            <p>Every claimed metric reproduces directly from <code>git clone</code>. Run Track A in &lt;3 s with Python stdlib only, or Track B inside Tiny Tapeout&#39;s <code>eda</code> container.</p>\n          </div>\n          <pre class=\"code-snippet\">make judge-replay   # &lt;3s, 37/37 .dsl + cert\nmake formal         # 10/10 unbounded PROVE\nmake test-all       # 42/42 RTL incl. drift\nmake gls-all        # 42/42 Post-PnR GLS</pre>"
        ),
    ]
    for old, new in replacements_html:
        html = replace_exact(html, old, new, "index.html")

    # 3. Patch site.js cleanly (frozen 71.70 MHz, real src/project.v path, reconfig_guard details)
    js = (SITE_SRC / "site.js").read_text()
    replacements_js = [
        (
            'file: "src/ma_engine.v",\n      desc: "524-byte (4,192-bit) synchronous shift-register plane holding all 64 rules and codec modes. Zero latches; deterministic reset."',
            'file: "src/project.v",\n      desc: "Partitioned 524-byte (4,192-bit) synchronous DFF shift plane supporting full load (target 0) and live 126 B / 134 B per-engine partial swaps via SPI cmd 0x09."'
        ),
        (
            'desc: "Replaces a linear 16-rule chain with a balanced 4×4 selector, achieving 66.82 MHz worst-corner Fmax (+1.701 ns setup margin at 1.08 V, 125 °C)."',
            'desc: "Replaces a linear 16-rule chain with a balanced 4×4 selector, achieving 71.70 MHz worst-corner Fmax (+2.72 ns setup margin at 1.08 V, 125 °C)."'
        ),
        (
            'file: "src/tt_um_shubham_gotawade_proto.v",\n      desc: "Zero-latency inter-engine signaling bus used to coordinate full-duplex loopback, firewall drop alerts, and hardware auto_trig_flag0 capture."',
            'file: "src/project.v",\n      desc: "Zero-latency inter-engine signaling bus used to coordinate full-duplex loopback, firewall drop alerts, and hardware auto_trig_flag0 capture."'
        ),
        (
            'name: "Unconditional Hardware Pad Safety Interlock",\n      file: "src/tt_um_shubham_gotawade_proto.v",\n      desc: "od_mode hard-locks bidir_out=2\'b00 to eliminate push-pull bus fights; pin_oe_mask gates illegal OE writes and latches sticky oe_fault."',
            'name: "reconfig_guard & Hardware Pad Safety Interlock",\n      file: "src/project.v",\n      desc: "od_mode hard-locks bidir_out=2\'b00; pin_oe_mask latches sticky oe_fault; reconfig_guard isolates live 126 B partial swaps (Hi-Z uio_oe=2\'b00 + $stable glitch-free uo hold)."'
        ),
        (
            'file: "src/tt_um_shubham_gotawade_proto.v",\n      desc: "Captures pins, OE, telemetry, or {e1_st, e1_r, e0_st, e0_r} per cycle, armed by hardware wire breakpoints auto_trig_oe and auto_trig_flag0."',
            'file: "src/pin_trace.v",\n      desc: "Captures pins, OE, telemetry, or {e1_st, e1_r, e0_st, e0_r} per cycle, armed by hardware wire breakpoints auto_trig_oe and auto_trig_flag0."'
        ),
    ]
    for old, new in replacements_js:
        js = replace_exact(js, old, new, "site.js")

    # Save patched copies back to site_v2 AND publish to docs/
    (SITE_SRC / "index.html").write_text(html)
    (SITE_SRC / "site.js").write_text(js)

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / "data").mkdir(parents=True, exist_ok=True)

    (DOCS_DIR / "index.html").write_text(html)
    (DOCS_DIR / "assets/site.js").write_text(js)
    shutil.copy2(SITE_SRC / "site.css", DOCS_DIR / "assets/site.css")
    (DOCS_DIR / ".nojekyll").write_text("")

    for jf in ("ppa.json", "sigrok_manifest.json", "traces.json"):
        shutil.copy2(SITE_SRC / "data" / jf, DOCS_DIR / "data" / jf)

    # Verify zero stale strings in published docs website
    stale_re = re.compile(r"a6628ad|66\.82|105\.04|155\.31|44,608|63\.39|29\.90|36 / 36|8 / 8|24 / 24|53087858036|52961557830|tt_um_shubham_gotawade_proto\.v")
    for fn in ("index.html", "assets/site.js", "data/ppa.json"):
        hits = stale_re.findall((DOCS_DIR / fn).read_text())
        if hits:
            raise RuntimeError(f"Stale tokens left in docs/{fn}: {hits}")

    print("PUBLISHED EDITORIAL WEBSITE -> docs/")
    for fn in ("index.html", "assets/site.css", "assets/site.js", ".nojekyll", "data/ppa.json", "data/sigrok_manifest.json", "data/traces.json", "assets/die_8x4.webp"):
        p = DOCS_DIR / fn
        print(f"  docs/{fn:<28} {p.stat().st_size:>8,} B")


if __name__ == "__main__":
    main()
