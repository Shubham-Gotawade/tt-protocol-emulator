(() => {
  "use strict";

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // ------------------------------------------------------------
  // ACT II: Sticky Silicon Scrollytelling + Clickable Schematic
  // ------------------------------------------------------------
  const STEP_CONFIG = [
    {
      label: "01 / Match-Action Fabric",
      copper: ["cfg_chain", "ma_fabric"],
      cyan: [],
      forest: [],
      edgesCopper: ["e-cfg-ma"],
      edgesCyan: [],
      defaultNode: "ma_fabric"
    },
    {
      label: "02 / 60 MHz Timing Closure",
      copper: ["ma_fabric", "prio_tree"],
      cyan: [],
      forest: [],
      edgesCopper: ["e-ma-prio"],
      edgesCyan: [],
      defaultNode: "prio_tree"
    },
    {
      label: "03 / Bidirectional Wire Codecs",
      copper: ["prio_tree"],
      cyan: ["codec0", "codec1"],
      forest: [],
      edgesCopper: [],
      edgesCyan: ["e-prio-c0", "e-prio-c1"],
      defaultNode: "codec0"
    },
    {
      label: "04 / Byte Matcher, FIFOs & Flags",
      copper: ["ma_fabric", "byte_match", "shared_flags"],
      cyan: ["fifos"],
      forest: [],
      edgesCopper: ["e-bm-ma", "e-flags-ma"],
      edgesCyan: ["e-fifo-ma"],
      defaultNode: "byte_match"
    },
    {
      label: "05 / Breakpoints & Rule Profiler",
      copper: ["shared_flags", "pin_trace"],
      cyan: ["pad_safety"],
      forest: [],
      edgesCopper: ["e-ma-trace", "e-pad-trace"],
      edgesCyan: [],
      defaultNode: "pin_trace"
    },
    {
      label: "06 / Hardware & Static Pad Safety",
      copper: [],
      cyan: ["codec0", "codec1"],
      forest: ["pad_safety"],
      edgesCopper: [],
      edgesCyan: ["e-c0-pad", "e-c1-pad"],
      defaultNode: "pad_safety"
    }
  ];

  const NODE_INFO = {
    cfg_chain: {
      name: "Serial Configuration Chain (cfg_chain)",
      file: "src/project.v",
      desc: "Partitioned 524-byte (4,192-bit) synchronous DFF shift plane supporting full load (target 0) and live 126 B / 134 B per-engine partial swaps via SPI cmd 0x09."
    },
    ma_fabric: {
      name: "4×16 Match-Action Fabric",
      file: "src/ma_engine.v",
      desc: "Four parallel engines evaluate 16×58-bit rules each cycle with zero program counter. Pre-registers tmr_zero_r and cnt_zero_r to break critical paths."
    },
    prio_tree: {
      name: "Depth-4 4×4 Hierarchical One-Hot Priority Tree",
      file: "src/ma_engine.v",
      desc: "Replaces a linear 16-rule chain with a balanced 4×4 selector, achieving 71.70 MHz worst-corner Fmax (+2.72 ns setup margin at 1.08 V, 125 °C)."
    },
    byte_match: {
      name: "1-Cycle Masked Byte Matcher (byte_eq)",
      file: "src/ma_engine.v",
      desc: "Compares received bytes against match_val & match_mask in one 16.67 ns clock—triggering 10BASE-T SFD 0xD5, I2C 0x52, or Wire Firewall drop 0xDE."
    },
    fifos: {
      name: "HOST_TX/RX (16 B) & TOK0/TOK1 (8 B) FIFOs",
      file: "src/sync_fifo.v",
      desc: "Synchronous queues decouple host bursts (921.6k UART) and cross-engine handoff (CAN RX -> CRC-15 verify -> in-bit HW ACK)."
    },
    shared_flags: {
      name: "4-Bit Cross-Engine shared_flags",
      file: "src/project.v",
      desc: "Zero-latency inter-engine signaling bus used to coordinate full-duplex loopback, firewall drop alerts, and hardware auto_trig_flag0 capture."
    },
    codec0: {
      name: "Bidirectional Wire Codec · ENG0",
      file: "src/wire_codec.v",
      desc: "Programmable CRC-5/8/15/16/32 (pre-reg crc_zero_r/crc_done_r), USB/CAN/HDLC bit-stuffing, NRZI/Manchester coder, 16-bit fractional NCO, and 8-bit edge-resync DPLL."
    },
    codec1: {
      name: "Bidirectional Wire Codec · ENG1",
      file: "src/wire_codec.v",
      desc: "Full-duplex partner codec supporting 75%-blanked IEEE 802.3 Manchester recovery (rx_mode=3) for on-chip 10 Mbps 10BASE-T loopback; crc_reset preserves lock."
    },
    pad_safety: {
      name: "reconfig_guard & Hardware Pad Safety Interlock",
      file: "src/project.v",
      desc: "od_mode hard-locks bidir_out=2'b00; pin_oe_mask latches sticky oe_fault; reconfig_guard isolates live 126 B partial swaps (Hi-Z uio_oe=2'b00 + $stable glitch-free uo hold)."
    },
    pin_trace: {
      name: "4-Mode 64×16 Pin Trace & Live Rule Profiler",
      file: "src/pin_trace.v",
      desc: "Captures pins, OE, telemetry, or {e1_st, e1_r, e0_st, e0_r} per cycle, armed by hardware wire breakpoints auto_trig_oe and auto_trig_flag0."
    }
  };

  const stepCards = Array.from(document.querySelectorAll(".step-card"));
  const svgNodes = Array.from(document.querySelectorAll(".arch-node"));
  const svgEdges = Array.from(document.querySelectorAll(".arch-edge"));
  const stageFocusLabel = document.getElementById("stage-focus-label");
  const roName = document.getElementById("ro-name");
  const roDesc = document.getElementById("ro-desc");
  const roFile = document.getElementById("ro-file");

  function setReadout(nodeId) {
    const info = NODE_INFO[nodeId];
    if (!info) return;
    roName.textContent = info.name;
    roDesc.textContent = info.desc;
    roFile.textContent = info.file;
  }

  function applyStep(idx) {
    const cfg = STEP_CONFIG[idx] || STEP_CONFIG[0];
    stepCards.forEach((c, i) => c.classList.toggle("active", i === idx));
    stageFocusLabel.textContent = cfg.label;

    const activeAll = new Set([...cfg.copper, ...cfg.cyan, ...cfg.forest]);
    svgNodes.forEach((g) => {
      const id = g.dataset.node;
      g.classList.remove("dim", "lit-copper", "lit-cyan", "lit-forest");
      if (cfg.copper.includes(id)) g.classList.add("lit-copper");
      else if (cfg.cyan.includes(id)) g.classList.add("lit-cyan");
      else if (cfg.forest.includes(id)) g.classList.add("lit-forest");
      else if (activeAll.size) g.classList.add("dim");
    });

    svgEdges.forEach((e) => {
      e.classList.remove("dim", "lit-copper", "lit-cyan");
      if (cfg.edgesCopper.includes(e.id)) e.classList.add("lit-copper");
      else if (cfg.edgesCyan.includes(e.id)) e.classList.add("lit-cyan");
      else e.classList.add("dim");
    });

    setReadout(cfg.defaultNode);
  }

  stepCards.forEach((card, idx) => {
    card.addEventListener("click", () => applyStep(idx));
  });
  svgNodes.forEach((node) => {
    node.addEventListener("click", () => setReadout(node.dataset.node));
  });

  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            applyStep(Number(entry.target.dataset.step));
          }
        });
      },
      { rootMargin: "-32% 0px -48% 0px", threshold: 0.1 }
    );
    stepCards.forEach((c) => io.observe(c));
  }
  applyStep(0);

  // ------------------------------------------------------------
  // ACT III: Real 60 MHz Verilog Waveform + Live Rule Profiler
  // ------------------------------------------------------------
  const DEMO_ORDER = ["eth_loopback", "wire_firewall", "can_inbit_ack", "i2c_target"];
  const DEMO_SHORT = {
    eth_loopback: "10BASE-T Loopback",
    wire_firewall: "Wire Firewall (0xDE)",
    can_inbit_ack: "CAN In-Bit HW ACK",
    i2c_target: "I2C Target Stretch"
  };

  let tracesData = null;
  let activeKey = "eth_loopback";
  let cursor = 0;
  let pxPerSample = 5;
  let playTimer = null;

  const tabsEl = document.getElementById("demo-tabs");
  const titleEl = document.getElementById("scope-title");
  const subEl = document.getElementById("scope-sub");
  const canvas = document.getElementById("wave-canvas");
  const ctx = canvas.getContext("2d");
  const slider = document.getElementById("wave-slider");
  const samplePosEl = document.getElementById("sample-pos");
  const hudCycle = document.getElementById("hud-cycle");
  const hudTime = document.getElementById("hud-time");
  const hudFlags = document.getElementById("hud-flags");
  const hudBeq = document.getElementById("hud-beq");
  const hudOe = document.getElementById("hud-oe");
  const btnPlay = document.getElementById("btn-play");

  function stopPlay() {
    if (playTimer) {
      clearInterval(playTimer);
      playTimer = null;
      btnPlay.textContent = "▶ Play";
    }
  }

  function findEngineMeta(trace, engNum) {
    return (trace.meta || []).find((m) => m.engine === engNum) || null;
  }

  function renderProfiler(trace, sample) {
    [0, 1].forEach((eng) => {
      const meta = findEngineMeta(trace, eng);
      const stId = sample[`e${eng}_st`];
      const ruleIdx = sample[`e${eng}_r`];
      const fired = Boolean(sample[`e${eng}_act`]);

      const stateEl = document.getElementById(`e${eng}-state`);
      const stripEl = document.getElementById(`e${eng}-strip`);
      const detailEl = document.getElementById(`e${eng}-detail`);

      if (!meta) {
        stateEl.textContent = "UNUSED";
        stripEl.innerHTML = Array.from({ length: 16 }, (_, i) => `<div class="rule-cell">${i}</div>`).join("");
        detailEl.textContent = "Engine idle in this single-engine protocol.";
        return;
      }

      const stName = (meta.states && meta.states[String(stId)]) || `S${stId}`;
      stateEl.textContent = `${stName} (S${stId})`;

      const ruleCount = meta.rule_count || (meta.rules ? meta.rules.length : 0);
      stripEl.innerHTML = Array.from({ length: 16 }, (_, i) => {
        const cls = ["rule-cell"];
        if (i < ruleCount) cls.push("used");
        if (i === ruleIdx && fired) cls.push("firing");
        else if (i === ruleIdx) cls.push("matched");
        return `<div class="${cls.join(" ")}" title="Rule ${i}">${i}</div>`;
      }).join("");

      const ruleObj = (meta.rules || []).find((r) => r.idx === ruleIdx);
      if (ruleObj) {
        const status = fired ? "FIRED" : "ARMED";
        detailEl.textContent = `${status} · R${ruleIdx}: ${ruleObj.state} → ${ruleObj.next}  (DSL line ${ruleObj.lineno})`;
      } else {
        detailEl.textContent = fired ? `FIRED · R${ruleIdx}` : `State ${stName} · awaiting trigger`;
      }
    });
  }

  function drawWave() {
    if (!tracesData || !tracesData[activeKey]) return;
    const trace = tracesData[activeKey];
    const samples = trace.samples || [];
    if (!samples.length) return;

    const sigs = trace.signals || [];
    const dpr = window.devicePixelRatio || 1;
    const cssW = canvas.clientWidth || 900;
    const labelW = 98;
    const topPad = 24;
    const rowH = Math.max(36, Math.floor((270 - topPad - 12) / Math.max(1, sigs.length)));
    const cssH = topPad + rowH * sigs.length + 12;

    canvas.style.height = `${cssH}px`;
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    ctx.fillStyle = "#FCFBF8";
    ctx.fillRect(0, 0, cssW, cssH);

    const plotW = cssW - labelW - 14;
    const visibleCount = Math.max(12, Math.floor(plotW / pxPerSample));
    let startIdx = Math.max(0, cursor - Math.floor(visibleCount * 0.45));
    if (startIdx + visibleCount > samples.length) {
      startIdx = Math.max(0, samples.length - visibleCount);
    }
    const endIdx = Math.min(samples.length - 1, startIdx + visibleCount);

    ctx.font = '10.5px "IBM Plex Mono", monospace';
    const tickStep = Math.max(1, Math.ceil(visibleCount / 8));
    for (let i = startIdx; i <= endIdx; i += tickStep) {
      const x = labelW + (i - startIdx) * pxPerSample;
      ctx.strokeStyle = "rgba(20, 22, 25, 0.08)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, topPad - 4);
      ctx.lineTo(x, cssH - 6);
      ctx.stroke();

      ctx.fillStyle = "#666C75";
      ctx.fillText(`c${samples[i].c}`, x + 3, 14);
    }

    for (let i = startIdx; i <= endIdx; i++) {
      if (samples[i].e0_act || samples[i].e1_act) {
        const x = labelW + (i - startIdx) * pxPerSample;
        ctx.fillStyle = "rgba(184, 74, 36, 0.075)";
        ctx.fillRect(x, topPad, Math.max(2, pxPerSample), cssH - topPad - 8);
      }
    }

    ctx.strokeStyle = "rgba(20, 22, 25, 0.16)";
    ctx.beginPath();
    ctx.moveTo(labelW, 0);
    ctx.lineTo(labelW, cssH);
    ctx.stroke();

    const PALETTE = ["#175A76", "#B84A24", "#246147", "#4F467A", "#8A5A19"];
    sigs.forEach((sig, r) => {
      const yTop = topPad + r * rowH + 6;
      const yBot = yTop + rowH - 14;
      const color = PALETTE[r % PALETTE.length];

      ctx.strokeStyle = "rgba(20, 22, 25, 0.07)";
      ctx.beginPath();
      ctx.moveTo(0, topPad + (r + 1) * rowH);
      ctx.lineTo(cssW, topPad + (r + 1) * rowH);
      ctx.stroke();

      ctx.fillStyle = "#141619";
      ctx.font = '500 11.5px "IBM Plex Mono", monospace';
      ctx.fillText(sig, 12, (yTop + yBot) / 2 + 4);

      ctx.strokeStyle = color;
      ctx.lineWidth = 1.75;
      ctx.beginPath();
      for (let i = startIdx; i <= endIdx; i++) {
        const v = Number(samples[i][sig] || 0);
        const x0 = labelW + (i - startIdx) * pxPerSample;
        const x1 = x0 + pxPerSample;
        const y = v ? yTop : yBot;
        if (i === startIdx) {
          ctx.moveTo(x0, y);
        } else {
          const prevY = Number(samples[i - 1][sig] || 0) ? yTop : yBot;
          if (prevY !== y) ctx.lineTo(x0, y);
        }
        ctx.lineTo(x1, y);
      }
      ctx.stroke();
    });

    const cx = labelW + (cursor - startIdx) * pxPerSample + pxPerSample * 0.5;
    ctx.strokeStyle = "#B84A24";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(cx, 0);
    ctx.lineTo(cx, cssH);
    ctx.stroke();

    const s = samples[cursor];
    slider.value = String(cursor);
    samplePosEl.textContent = `${cursor + 1} / ${samples.length}`;
    hudCycle.textContent = `cyc ${s.c}`;
    hudTime.textContent = `${(s.c / (trace.clock_mhz || 60)).toFixed(2)} µs`;
    const flagBits = (s.flags || 0).toString(2).padStart(4, "0");
    hudFlags.textContent = `flags ${flagBits}`;
    hudFlags.classList.toggle("hot", Boolean(s.flags));
    hudBeq.textContent = `byte_eq ${s.beq0 ? 1 : 0}`;
    hudBeq.classList.toggle("hot", Boolean(s.beq0));
    hudOe.textContent = `oe_flt ${s.oe_flt ? 1 : 0}`;
    hudOe.classList.toggle("hot", Boolean(s.oe_flt));
    hudOe.classList.toggle("safe", !s.oe_flt);

    renderProfiler(trace, s);
    canvas._geom = { labelW, startIdx, endIdx };
  }

  function selectDemo(key) {
    stopPlay();
    activeKey = key;
    const trace = tracesData[key];
    titleEl.textContent = trace.title;
    subEl.textContent = trace.subtitle;
    const len = (trace.samples || []).length;
    slider.max = String(Math.max(0, len - 1));
    const firstAct = (trace.samples || []).findIndex((s) => s.e0_act || s.e1_act);
    cursor = firstAct >= 0 ? firstAct : 0;
    pxPerSample = len > 500 ? 3 : 6;

    Array.from(tabsEl.children).forEach((b) => b.classList.toggle("active", b.dataset.key === key));
    drawWave();
  }

  function scrubFromPointer(evt) {
    if (!canvas._geom || !tracesData) return;
    const rect = canvas.getBoundingClientRect();
    const x = evt.clientX - rect.left;
    const { labelW, startIdx } = canvas._geom;
    if (x < labelW) return;
    const idx = Math.round(startIdx + (x - labelW) / pxPerSample);
    const maxIdx = tracesData[activeKey].samples.length - 1;
    cursor = Math.max(0, Math.min(maxIdx, idx));
    drawWave();
  }

  let dragging = false;
  canvas.addEventListener("pointerdown", (e) => { dragging = true; stopPlay(); scrubFromPointer(e); });
  window.addEventListener("pointermove", (e) => { if (dragging) scrubFromPointer(e); });
  window.addEventListener("pointerup", () => { dragging = false; });

  slider.addEventListener("input", () => { stopPlay(); cursor = Number(slider.value); drawWave(); });
  document.getElementById("btn-prev").addEventListener("click", () => { stopPlay(); cursor = Math.max(0, cursor - 1); drawWave(); });
  document.getElementById("btn-next").addEventListener("click", () => {
    stopPlay();
    if (!tracesData) return;
    cursor = Math.min(tracesData[activeKey].samples.length - 1, cursor + 1);
    drawWave();
  });
  document.getElementById("btn-jump-fire").addEventListener("click", () => {
    stopPlay();
    if (!tracesData) return;
    const arr = tracesData[activeKey].samples;
    for (let i = cursor + 1; i < arr.length; i++) {
      if (arr[i].e0_act || arr[i].e1_act || arr[i].flags !== arr[cursor].flags) {
        cursor = i;
        drawWave();
        return;
      }
    }
    cursor = 0;
    drawWave();
  });
  document.getElementById("btn-zin").addEventListener("click", () => { pxPerSample = Math.min(28, pxPerSample * 1.4); drawWave(); });
  document.getElementById("btn-zout").addEventListener("click", () => { pxPerSample = Math.max(1.2, pxPerSample / 1.4); drawWave(); });
  btnPlay.addEventListener("click", () => {
    if (playTimer) { stopPlay(); return; }
    if (!tracesData) return;
    btnPlay.textContent = "❚❚ Pause";
    playTimer = setInterval(() => {
      const len = tracesData[activeKey].samples.length;
      cursor = (cursor + 1) % len;
      drawWave();
    }, 65);
  });

  window.addEventListener("keydown", (e) => {
    if (!tracesData || ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
    if (e.key === "ArrowLeft") {
      stopPlay();
      cursor = Math.max(0, cursor - 1);
      drawWave();
    } else if (e.key === "ArrowRight") {
      stopPlay();
      cursor = Math.min(tracesData[activeKey].samples.length - 1, cursor + 1);
      drawWave();
    }
  });

  window.addEventListener("resize", drawWave);

  fetch("assets/data/traces.json")
    .then((r) => r.json())
    .then((data) => {
      tracesData = data;
      const keys = DEMO_ORDER.filter((k) => k in data);
      tabsEl.innerHTML = keys
        .map((k) => `<button class="demo-tab" type="button" data-key="${k}">${escapeHtml(DEMO_SHORT[k] || k)}</button>`)
        .join("");
      Array.from(tabsEl.children).forEach((btn) => btn.addEventListener("click", () => selectDemo(btn.dataset.key)));
      if (keys.length) selectDemo(keys[0]);
    })
    .catch(() => {
      titleEl.textContent = "Serve via local HTTP server to load traces.json";
      subEl.textContent = "Run: python3 -m http.server 8080 -d docs";
    });

  // ------------------------------------------------------------
  // ACT IV: Independent sigrok-cli Proof Ledger
  // ------------------------------------------------------------
  function classifyProtocol(label) {
    const l = label.toLowerCase();
    if (/(uart|spi|i2c|jtag|usb|ps\/2)/.test(l)) return "serial";
    if (/(modbus|dmx|wiegand)/.test(l)) return "industrial";
    return "media";
  }

  let sigrokRows = [];
  let activeCat = "all";
  let searchQ = "";
  const tbody = document.getElementById("sigrok-tbody");

  function renderSigrok() {
    const filtered = sigrokRows.filter((r) => {
      if (activeCat !== "all" && r._cat !== activeCat) return false;
      if (searchQ) {
        const hay = `${r.label} ${r.decoder} ${(r.expected || []).join(" ")}`.toLowerCase();
        if (!hay.includes(searchQ)) return false;
      }
      return true;
    });

    tbody.innerHTML = filtered
      .map((r) => {
        const exp = escapeHtml((r.expected || []).join(", "));
        const sampleText = escapeHtml((r.sample_annotations || []).slice(0, 14).join("\n"));
        return `
          <tr class="ledger-row" data-idx="${r._idx}">
            <td class="mono" style="color:var(--graphite);">${String(r._idx).padStart(2, "0")}</td>
            <td><strong>${escapeHtml(r.label)}</strong><div class="mono" style="font-size:11px;color:var(--graphite);">${escapeHtml(r.vcd)}</div></td>
            <td class="mono" style="font-size:12px;">${escapeHtml(r.decoder)}</td>
            <td class="mono" style="font-size:12px;">${exp}</td>
            <td class="mono" style="text-align:right;">${r.annotation_count}</td>
            <td style="text-align:center;"><span class="badge-pass">${r.passed ? "PASS" : "FAIL"}</span></td>
          </tr>
          <tr class="ann-drawer" id="ann-${r._idx}">
            <td colspan="6">
              <div class="kicker" style="margin-bottom:4px;">Raw sigrok-cli Annotations (${escapeHtml(r.vcd)})</div>
              <pre class="ann-pre">${sampleText || "No sample annotations recorded."}</pre>
            </td>
          </tr>`;
      })
      .join("");

    tbody.querySelectorAll(".ledger-row").forEach((tr) => {
      tr.addEventListener("click", () => {
        const drawer = document.getElementById(`ann-${tr.dataset.idx}`);
        if (drawer) drawer.classList.toggle("open");
      });
    });
  }

  document.querySelectorAll("#sigrok-filters .fpill").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeCat = btn.dataset.cat;
      document.querySelectorAll("#sigrok-filters .fpill").forEach((b) => b.classList.toggle("active", b === btn));
      renderSigrok();
    });
  });
  document.getElementById("sigrok-search").addEventListener("input", (e) => {
    searchQ = e.target.value.trim().toLowerCase();
    renderSigrok();
  });

  fetch("assets/data/sigrok_manifest.json")
    .then((r) => r.json())
    .then((m) => {
      sigrokRows = (m.results || []).map((r, i) => ({ ...r, _idx: i + 1, _cat: classifyProtocol(r.label) }));
      renderSigrok();
    })
    .catch(() => {});

  // ------------------------------------------------------------
  // ACT V: PPA Data Binding + 2.5x Optical Die Loupe
  // ------------------------------------------------------------
  fetch("assets/data/ppa.json")
    .then((r) => r.json())
    .then((p) => {
      const slow = p.corners[0], typ = p.corners[1], fast = p.corners[2];
      document.getElementById("kpi-slow").textContent = `${slow.fmax_mhz.toFixed(2)} MHz`;
      document.getElementById("kpi-slow-sub").textContent = `${slow.pvt} (+${slow.setup_ns.toFixed(3)} ns setup)`;
      document.getElementById("plate-corners").textContent =
        `${slow.fmax_mhz.toFixed(1)} / ${typ.fmax_mhz.toFixed(1)} / ${fast.fmax_mhz.toFixed(1)} MHz`;
      document.getElementById("kpi-drc").textContent = `${p.drc_magic} / ${p.lvs_errors} / ${p.antenna_errors}`;
      document.getElementById("kpi-cells").textContent = `${p.stdcells.toLocaleString()} cells · ${p.utilization_pct}% util`;
      document.getElementById("ppa-area").textContent = `${p.area_um2.toLocaleString()} µm² (${p.utilization_pct}% utilization)`;
      document.getElementById("ppa-cells").textContent = `${p.stdcells.toLocaleString()} cells`;
      document.getElementById("ppa-power").textContent = `${p.power_mw_typ.toFixed(2)} mW`;
      document.getElementById("ppa-signoff").textContent = `${p.drc_magic} / ${p.lvs_errors} / ${p.antenna_errors}`;
      document.getElementById("die-commit-meta").textContent = p.commit;

      document.getElementById("ppa-corners-body").innerHTML = p.corners
        .map(
          (c) => `<tr>
            <td>${escapeHtml(c.name)}</td>
            <td>${escapeHtml(c.pvt)}</td>
            <td style="font-weight:600;color:var(--copper);">${c.fmax_mhz.toFixed(2)} MHz</td>
            <td style="color:var(--forest);">+${c.setup_ns.toFixed(3)} ns</td>
            <td style="color:var(--forest);">+${c.hold_ns.toFixed(3)} ns</td>
          </tr>`
        )
        .join("");
    })
    .catch(() => {});

  const dieImg = document.getElementById("die-img");
  const dieFallback = document.getElementById("die-fallback");
  const dieViewport = document.getElementById("die-viewport");
  const dieLoupe = document.getElementById("die-loupe");

  dieImg.addEventListener("error", () => {
    dieImg.hidden = true;
    dieFallback.hidden = false;
  });

  dieViewport.addEventListener("mousemove", (e) => {
    if (dieImg.hidden || !dieImg.naturalWidth) return;
    const vpRect = dieViewport.getBoundingClientRect();
    const imgRect = dieImg.getBoundingClientRect();
    const xVp = e.clientX - vpRect.left;
    const yVp = e.clientY - vpRect.top;
    const xImg = e.clientX - imgRect.left;
    const yImg = e.clientY - imgRect.top;
    if (xImg < 0 || yImg < 0 || xImg > imgRect.width || yImg > imgRect.height) {
      dieLoupe.style.display = "none";
      return;
    }
    const zoom = 2.5;
    const half = 78;
    dieLoupe.style.display = "block";
    dieLoupe.style.left = `${xVp - half}px`;
    dieLoupe.style.top = `${yVp - half}px`;
    dieLoupe.style.backgroundImage = `url(${dieImg.src})`;
    dieLoupe.style.backgroundSize = `${imgRect.width * zoom}px ${imgRect.height * zoom}px`;
    dieLoupe.style.backgroundPosition = `${-(xImg * zoom - half)}px ${-(yImg * zoom - half)}px`;
  });
  dieViewport.addEventListener("mouseleave", () => {
    dieLoupe.style.display = "none";
  });
})();
