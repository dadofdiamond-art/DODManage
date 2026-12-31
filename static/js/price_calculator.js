(function () {
  "use strict";

  const STONE_RATES = {
    "Moissanite": 1500,
    "Color Moissanite": 3000,
    "Fancy Cut Moissanite": 4000,
    "Lab Grown Diamond": 11000,
    "Color Lab Grown Diamond": 15000,
    "Fancy Lab Grown": 20000,
    "Color Stone": 700,
    "Gemstone": 3000,
    "CZ": 550
  };

  function isGoldOrPlatinum(metalName) {
    return (
      metalName === "10KT Gold" ||
      metalName === "14KT Gold" ||
      metalName === "18KT Gold" ||
      metalName === "Platinum"
    );
  }

  function getEffectiveShipping(baseShipping, metalName) {
    return baseShipping + (isGoldOrPlatinum(metalName) ? 2000 : 0);
  }

  const CENTER_STONE_RATES = STONE_RATES;
  const SIDE_STONE_RATES = STONE_RATES;

  function isLabGrownType(stoneType) {
    return (
      stoneType === "Lab Grown Diamond" ||
      stoneType === "Color Lab Grown Diamond" ||
      stoneType === "Fancy Lab Grown"
    );
  }

  const DEFAULT_METAL_SPECS = [
    { name: "Silver", offsetFrom14k: 0.5, rate: 300, labour: 700 },
    { name: "Vermeil", offsetFrom14k: 0.6, rate: 450, labour: 1000 },
    { name: "10KT Gold", offsetFrom14k: -0.3, rate: 6930, labour: 1350 },
    { name: "14KT Gold", offsetFrom14k: 0.0, rate: 9818, labour: 1350 },
    { name: "18KT Gold", offsetFrom14k: 0.7, rate: 12540, labour: 1350 },
    { name: "Platinum", offsetFrom14k: 0.8, rate: 7500, labour: 1300 }
  ];

  const ALL_CARAT_OPTIONS = [
    1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0,
    6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 13.0, 14.0, 15.0
  ];

  // --- Shared helpers ---
  function fmt(num, decimals = 2) {
    if (!Number.isFinite(num)) return "0";
    return num.toLocaleString("en-IN", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals
    });
  }

  function numVal(el, fallback = 0) {
    const v = parseFloat(el.value);
    if (Number.isNaN(v) || v < 0) return fallback;
    return v;
  }

  function calcMetalWeight(offsetFrom14k, weight14k) {
    return Math.max(0, Math.round((weight14k + offsetFrom14k) * 1000) / 1000);
  }

  function calculatePricingRow({
    metalName,
    metalWt,
    metalRate,
    labourRate,
    centerCarat,
    centerRate,
    sideCarat,
    sideRate,
    shipping,
    marginPct,
    etsyPct,
    usdDivisor
  }) {
    const metalAmt = metalWt * metalRate;
    const labourAmt = metalWt * labourRate;
    const diamondAmt = centerCarat * centerRate + sideCarat * sideRate;
    const totalAmt = metalAmt + labourAmt + diamondAmt + shipping;
    const withMargin = totalAmt * (1 + marginPct / 100);
    const etsyCharges = withMargin * (etsyPct / 100);
    const finalTotal = withMargin + etsyCharges;
    const etsy50 = finalTotal * 2;
    const usdPrice = etsy50 / Math.max(1, usdDivisor);

    return {
      metalName,
      metalWt,
      metalRate,
      metalAmt,
      labourAmt,
      centerCarat,
      centerRate,
      sideCarat,
      sideRate,
      diamondAmt,
      shipping,
      totalAmt,
      withMargin,
      etsyCharges,
      finalTotal,
      etsy50,
      usdPrice
    };
  }

  // --- Alert ---
  const alertBox = document.getElementById("priceAlert");
  function showAlert(msg) {
    if (!alertBox) return;
    if (!msg) {
      alertBox.classList.add("hidden");
      alertBox.textContent = "";
      return;
    }
    alertBox.className = "alert alert-error";
    alertBox.textContent = msg;
    alertBox.classList.remove("hidden");
  }

  // =========================================================================
  // 1. QUICK CALCULATOR
  // =========================================================================
  const qcDiamondTypeEl = document.getElementById("qcDiamondType");
  const qcCenterCaratSelectEl = document.getElementById("qcCenterCaratSelect");
  const qcCenterCaratCustomEl = document.getElementById("qcCenterCaratCustom");
  const qcCenterRateEl = document.getElementById("qcCenterRate");
  const qcSideTypeEl = document.getElementById("qcSideStoneType");
  const qcSideCaratEl = document.getElementById("qcSideCarat");
  const qcSideRateEl = document.getElementById("qcSideRate");
  const qcMetalEl = document.getElementById("qcMetal");
  const qcGold14kEl = document.getElementById("qcGold14kWeight");
  const qcMetalRateEl = document.getElementById("qcMetalRate");
  const qcMetalLabourEl = document.getElementById("qcMetalLabour");
  const qcShippingEl = document.getElementById("qcShipping");
  const qcMarginEl = document.getElementById("qcProfitMargin");
  const qcEtsyEl = document.getElementById("qcEtsyCharges");
  const qcResetBtn = document.getElementById("qcResetBtn");
  const qcAutoWeightsStrip = document.getElementById("qcAutoWeightsStrip");
  const qcResultBody = document.getElementById("qcResultBody");

  function syncQuickCenterStoneDefaults() {
    const dType = qcDiamondTypeEl.value;
    qcCenterRateEl.value = String(CENTER_STONE_RATES[dType] ?? 1100);
    qcShippingEl.value = isLabGrownType(dType) ? "5000" : "2500";
  }

  function syncQuickSideStoneDefaults() {
    const sType = qcSideTypeEl.value;
    qcSideRateEl.value = String(SIDE_STONE_RATES[sType] ?? 1100);
  }

  function syncQuickMetalDefaults() {
    const spec = DEFAULT_METAL_SPECS.find((m) => m.name === qcMetalEl.value) || DEFAULT_METAL_SPECS[3];
    qcMetalRateEl.value = String(spec.rate);
    qcMetalLabourEl.value = String(spec.labour);
  }

  function renderQuickCalculator() {
    const weight14k = numVal(qcGold14kEl, 0);
    const centerCarat =
      qcCenterCaratSelectEl.value === "__custom__"
        ? numVal(qcCenterCaratCustomEl, 0)
        : parseFloat(qcCenterCaratSelectEl.value) || 1.0;

    qcAutoWeightsStrip.innerHTML = DEFAULT_METAL_SPECS.map((m) => {
      const w = calcMetalWeight(m.offsetFrom14k, weight14k);
      return `<span class="weight-pill">${m.name}: ${fmt(w, 2)} g</span>`;
    }).join("");

    const spec = DEFAULT_METAL_SPECS.find((m) => m.name === qcMetalEl.value) || DEFAULT_METAL_SPECS[3];
    const row = calculatePricingRow({
      metalName: spec.name,
      metalWt: calcMetalWeight(spec.offsetFrom14k, weight14k),
      metalRate: numVal(qcMetalRateEl, 0),
      labourRate: numVal(qcMetalLabourEl, 0),
      centerCarat,
      centerRate: numVal(qcCenterRateEl, 0),
      sideCarat: numVal(qcSideCaratEl, 0),
      sideRate: numVal(qcSideRateEl, 0),
      shipping: getEffectiveShipping(numVal(qcShippingEl, 0), spec.name),
      marginPct: numVal(qcMarginEl, 30),
      etsyPct: numVal(qcEtsyEl, 25),
      usdDivisor: 100
    });

    const quickUsdStr = `$${fmt(row.usdPrice, 2)}`;
    qcResultBody.innerHTML = `
      <tr>
        <td><strong>${row.metalName}</strong></td>
        <td>${fmt(row.metalWt, 2)}</td>
        <td>₹${fmt(row.metalAmt, 0)}</td>
        <td>₹${fmt(row.labourAmt, 0)}</td>
        <td>₹${fmt(row.diamondAmt, 0)}</td>
        <td>₹${fmt(row.shipping, 0)}</td>
        <td>₹${fmt(row.totalAmt, 0)}</td>
        <td>₹${fmt(row.withMargin, 0)}</td>
        <td>₹${fmt(row.etsyCharges, 0)}</td>
        <td>₹${fmt(row.finalTotal, 0)}</td>
        <td class="price-highlight copy-price-cell" tabindex="0" data-copy-price="${quickUsdStr}" title="Click or press Ctrl+C to copy ${quickUsdStr}">${quickUsdStr}</td>
      </tr>
    `;
  }

  qcDiamondTypeEl.addEventListener("change", () => {
    syncQuickCenterStoneDefaults();
    renderQuickCalculator();
  });
  qcSideTypeEl.addEventListener("change", () => {
    syncQuickSideStoneDefaults();
    renderQuickCalculator();
  });
  qcMetalEl.addEventListener("change", () => {
    syncQuickMetalDefaults();
    renderQuickCalculator();
  });
  qcCenterCaratSelectEl.addEventListener("change", () => {
    const isCustom = qcCenterCaratSelectEl.value === "__custom__";
    qcCenterCaratCustomEl.classList.toggle("hidden", !isCustom);
    if (isCustom) qcCenterCaratCustomEl.focus();
    renderQuickCalculator();
  });

  [
    qcCenterCaratCustomEl,
    qcCenterRateEl,
    qcSideCaratEl,
    qcSideRateEl,
    qcGold14kEl,
    qcMetalRateEl,
    qcMetalLabourEl,
    qcShippingEl,
    qcMarginEl,
    qcEtsyEl
  ].forEach((el) => {
    el.addEventListener("input", renderQuickCalculator);
    el.addEventListener("change", renderQuickCalculator);
  });

  qcResetBtn.addEventListener("click", () => {
    qcDiamondTypeEl.value = "Moissanite";
    qcSideTypeEl.value = "Moissanite";
    qcCenterCaratSelectEl.value = "1.0";
    qcCenterCaratCustomEl.classList.add("hidden");
    qcCenterCaratCustomEl.value = "1.0";
    qcSideCaratEl.value = "0";
    qcMetalEl.value = "14KT Gold";
    qcGold14kEl.value = "0";
    qcMarginEl.value = "30";
    qcEtsyEl.value = "25";
    syncQuickCenterStoneDefaults();
    syncQuickSideStoneDefaults();
    syncQuickMetalDefaults();
    renderQuickCalculator();
  });

  // =========================================================================
  // 2. MAIN CALCULATOR (Right Sidebar Settings + Tabular Matrix)
  // =========================================================================
  const mcCenterTypeEl = document.getElementById("mcCenterType");
  const mcCenterRateEl = document.getElementById("mcCenterRate");
  const mcSideTypeEl = document.getElementById("mcSideType");
  const mcSideRateEl = document.getElementById("mcSideRate");
  const mcSideCaratEl = document.getElementById("mcSideCarat");
  const mcCaratChipsEl = document.getElementById("mcCaratChips");
  const mcCustomCaratsEl = document.getElementById("mcCustomCarats");
  const mcSelect1to5Btn = document.getElementById("mcSelect1to5Btn");
  const mcSelectAllBtn = document.getElementById("mcSelectAllCaratsBtn");
  const mcClearCaratsBtn = document.getElementById("mcClearCaratsBtn");
  const mcGold14kEl = document.getElementById("mcGold14kWeight");
  const mcShippingEl = document.getElementById("mcShipping");
  const mcMarginEl = document.getElementById("mcProfitMargin");
  const mcEtsyEl = document.getElementById("mcEtsyCharges");
  const mcUsdEl = document.getElementById("mcUsdRate");
  const mcMetalRatesBody = document.getElementById("mcMetalRatesBody");
  const mcResetDefaultsBtn = document.getElementById("mcResetDefaultsBtn");
  const mcTableMetalFilterEl = document.getElementById("mcTableMetalFilter");
  const mcAutoWeightsStrip = document.getElementById("mcAutoWeightsStrip");
  const mcVariationsBody = document.getElementById("mcVariationsBody");

  let mcMetalRates = DEFAULT_METAL_SPECS.map((m) => ({ ...m }));

  function buildCaratChips() {
    mcCaratChipsEl.innerHTML = ALL_CARAT_OPTIONS.map((ct) => {
      const checked = ct <= 5.0 ? "checked" : "";
      return `
        <label class="carat-chip-label">
          <input type="checkbox" class="mc-carat-cb" value="${ct}" ${checked} />
          <span>${ct}</span>
        </label>
      `;
    }).join("");
  }

  function buildSidebarMetalRatesTable() {
    mcMetalRatesBody.innerHTML = mcMetalRates
      .map(
        (m, idx) => `
      <tr>
        <td><strong>${m.name}</strong></td>
        <td><input type="number" class="mc-metal-rate-input" data-idx="${idx}" step="any" min="0" value="${m.rate}" /></td>
        <td><input type="number" class="mc-metal-labour-input" data-idx="${idx}" step="any" min="0" value="${m.labour}" /></td>
      </tr>
    `
      )
      .join("");
  }

  function syncMainCenterStoneDefaults() {
    const dType = mcCenterTypeEl.value;
    mcCenterRateEl.value = String(CENTER_STONE_RATES[dType] ?? 1100);
    mcShippingEl.value = isLabGrownType(dType) ? "5000" : "2500";
  }

  function syncMainSideStoneDefaults() {
    const sType = mcSideTypeEl.value;
    mcSideRateEl.value = String(SIDE_STONE_RATES[sType] ?? 1100);
  }

  function getSelectedMainCarats() {
    const set = new Set();
    mcCaratChipsEl.querySelectorAll(".mc-carat-cb:checked").forEach((cb) => {
      const v = parseFloat(cb.value);
      if (!Number.isNaN(v) && v > 0) set.add(v);
    });
    const customParts = (mcCustomCaratsEl.value || "")
      .split(",")
      .map((p) => parseFloat(p.trim()))
      .filter((v) => !Number.isNaN(v) && v > 0);
    customParts.forEach((v) => set.add(v));

    return Array.from(set).sort((a, b) => a - b);
  }

  function renderMainCalculator() {
    const weight14k = numVal(mcGold14kEl, 0);
    showAlert(parseFloat(mcGold14kEl.value) < 0 ? "14K Gold Weight cannot be negative." : "");

    mcAutoWeightsStrip.innerHTML = mcMetalRates
      .map((m) => {
        const w = calcMetalWeight(m.offsetFrom14k, weight14k);
        return `<span class="weight-pill">${m.name}: ${fmt(w, 2)} g</span>`;
      })
      .join("");

    const selectedCarats = getSelectedMainCarats();
    if (!selectedCarats.length) {
      mcVariationsBody.innerHTML = `
        <tr>
          <td colspan="8" style="text-align:center;padding:24px;color:#6b7280;">
            Select at least one Center Carat Weight or enter a Custom Carat in the right sidebar.
          </td>
        </tr>
      `;
      return;
    }

    const filterMetal = mcTableMetalFilterEl.value;
    const metalsToShow =
      filterMetal === "ALL" ? mcMetalRates : mcMetalRates.filter((m) => m.name === filterMetal);

    const centerRate = numVal(mcCenterRateEl, 0);
    const sideCarat = numVal(mcSideCaratEl, 0);
    const sideRate = numVal(mcSideRateEl, 0);
    const shipping = numVal(mcShippingEl, 0);
    const marginPct = numVal(mcMarginEl, 30);
    const etsyPct = numVal(mcEtsyEl, 25);
    const usdDivisor = Math.max(1, numVal(mcUsdEl, 100));

    const rowsHtml = [];
    metalsToShow.forEach((m) => {
      const metalWt = calcMetalWeight(m.offsetFrom14k, weight14k);
      const effectiveShipping = getEffectiveShipping(shipping, m.name);
      selectedCarats.forEach((ct) => {
        const r = calculatePricingRow({
          metalName: m.name,
          metalWt,
          metalRate: m.rate,
          labourRate: m.labour,
          centerCarat: ct,
          centerRate,
          sideCarat,
          sideRate,
          shipping: effectiveShipping,
          marginPct,
          etsyPct,
          usdDivisor
        });
        const usdStr = `$${fmt(r.usdPrice, 2)}`;
        rowsHtml.push(`
          <tr>
            <td><strong>${r.metalName}</strong></td>
            <td>${fmt(r.metalWt, 2)}</td>
            <td>${fmt(r.metalAmt, 0)}</td>
            <td>${fmt(ct, 2).replace(/\.00$/, ".0")}</td>
            <td>${fmt(r.sideCarat, 2)}</td>
            <td>${fmt(r.diamondAmt, 0)}</td>
            <td>${fmt(r.shipping, 0)}</td>
            <td class="copy-price-cell" tabindex="0" data-copy-price="${usdStr}" title="Click or press Ctrl+C to copy ${usdStr}"><strong>${usdStr}</strong></td>
          </tr>
        `);
      });
    });

    mcVariationsBody.innerHTML = rowsHtml.join("");
  }

  mcCenterTypeEl.addEventListener("change", () => {
    syncMainCenterStoneDefaults();
    renderMainCalculator();
  });

  mcSideTypeEl.addEventListener("change", () => {
    syncMainSideStoneDefaults();
    renderMainCalculator();
  });

  mcCaratChipsEl.addEventListener("change", renderMainCalculator);

  mcSelect1to5Btn.addEventListener("click", () => {
    mcCaratChipsEl.querySelectorAll(".mc-carat-cb").forEach((cb) => {
      cb.checked = parseFloat(cb.value) <= 5.0;
    });
    renderMainCalculator();
  });

  mcSelectAllBtn.addEventListener("click", () => {
    mcCaratChipsEl.querySelectorAll(".mc-carat-cb").forEach((cb) => {
      cb.checked = true;
    });
    renderMainCalculator();
  });

  mcClearCaratsBtn.addEventListener("click", () => {
    mcCaratChipsEl.querySelectorAll(".mc-carat-cb").forEach((cb) => {
      cb.checked = false;
    });
    renderMainCalculator();
  });

  mcMetalRatesBody.addEventListener("input", (e) => {
    const target = e.target;
    if (!target || !target.dataset || target.dataset.idx === undefined) return;
    const idx = Number(target.dataset.idx);
    const val = Math.max(0, parseFloat(target.value) || 0);
    if (target.classList.contains("mc-metal-rate-input")) {
      mcMetalRates[idx].rate = val;
    } else if (target.classList.contains("mc-metal-labour-input")) {
      mcMetalRates[idx].labour = val;
    }
    renderMainCalculator();
  });

  [
    mcCenterRateEl,
    mcSideRateEl,
    mcSideCaratEl,
    mcCustomCaratsEl,
    mcGold14kEl,
    mcShippingEl,
    mcMarginEl,
    mcEtsyEl,
    mcUsdEl,
    mcTableMetalFilterEl
  ].forEach((el) => {
    el.addEventListener("input", renderMainCalculator);
    el.addEventListener("change", renderMainCalculator);
  });

  mcResetDefaultsBtn.addEventListener("click", () => {
    mcCenterTypeEl.value = "Moissanite";
    mcSideTypeEl.value = "Moissanite";
    mcSideCaratEl.value = "0";
    mcCustomCaratsEl.value = "";
    mcGold14kEl.value = "0";
    mcMarginEl.value = "30";
    mcEtsyEl.value = "25";
    mcUsdEl.value = "100";
    mcMetalRates = DEFAULT_METAL_SPECS.map((m) => ({ ...m }));
    buildCaratChips();
    buildSidebarMetalRatesTable();
    syncMainCenterStoneDefaults();
    syncMainSideStoneDefaults();
    renderMainCalculator();
  });

  // One-click copy for any $ Price cell
  async function copyPriceText(cell) {
    const val = cell.dataset.copyPrice || cell.textContent.trim();
    if (!val) return;
    let copied = false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(val);
        copied = true;
      }
    } catch (_err) {
      copied = false;
    }
    if (!copied) {
      const ta = document.createElement("textarea");
      ta.value = val;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        copied = document.execCommand("copy");
      } catch (_err) {
        copied = false;
      }
      ta.remove();
    }
    if (copied) {
      const origHtml = cell.innerHTML;
      cell.textContent = "Copied!";
      setTimeout(() => {
        cell.innerHTML = origHtml;
      }, 900);
    }
  }

  function selectPriceCell(cell, shouldFocus = true) {
    if (!cell) return;
    document.querySelectorAll(".copy-price-cell.price-cell-selected").forEach((el) => {
      el.classList.remove("price-cell-selected");
    });
    document.querySelectorAll("tr.price-row-selected").forEach((tr) => {
      tr.classList.remove("price-row-selected");
    });
    cell.classList.add("price-cell-selected");
    const row = cell.closest("tr");
    if (row) row.classList.add("price-row-selected");
    if (shouldFocus && typeof cell.focus === "function") {
      cell.focus({ preventScroll: true });
    }
    if (typeof cell.scrollIntoView === "function") {
      cell.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  }

  document.addEventListener("click", (e) => {
    const cell = e.target.closest(".copy-price-cell");
    if (cell) {
      selectPriceCell(cell, true);
      copyPriceText(cell);
    }
  });

  document.addEventListener("keydown", (e) => {
    const activeTag = document.activeElement ? document.activeElement.tagName : "";
    if (activeTag === "INPUT" || activeTag === "SELECT" || activeTag === "TEXTAREA") {
      return;
    }

    const activeCell =
      (document.activeElement && document.activeElement.closest(".copy-price-cell")) ||
      document.querySelector(".copy-price-cell.price-cell-selected");
    if (!activeCell) return;

    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "c") {
      const selectedText = window.getSelection ? window.getSelection().toString() : "";
      if (!selectedText) {
        e.preventDefault();
        copyPriceText(activeCell);
      }
      return;
    }

    if (e.key === "ArrowDown" || e.key === "ArrowUp" || e.key === "ArrowRight" || e.key === "ArrowLeft") {
      const cells = Array.from(document.querySelectorAll(".copy-price-cell"));
      const idx = cells.indexOf(activeCell);
      if (idx === -1) return;
      e.preventDefault();
      const delta = e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : -1;
      const nextIdx = Math.max(0, Math.min(cells.length - 1, idx + delta));
      selectPriceCell(cells[nextIdx], true);
    }
  });

  // Initialize both Quick & Main Calculators
  syncQuickCenterStoneDefaults();
  syncQuickSideStoneDefaults();
  syncQuickMetalDefaults();
  renderQuickCalculator();

  buildCaratChips();
  buildSidebarMetalRatesTable();
  syncMainCenterStoneDefaults();
  syncMainSideStoneDefaults();
  renderMainCalculator();
})();
