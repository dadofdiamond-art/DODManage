(function () {
  "use strict";

  const cfg = window.DOD_CALC_CONFIG || {
    storeKey: "dod",
    storeName: "Dad Of Diamond",
    stoneTypes: ["Lab Diamond", "Moissanite", "Natural", "Gemstone", "Colored Stone"]
  };
  const STORAGE_KEY = `dod_diamond_calc_entries_${cfg.storeKey || "dod"}`;

  const form = document.getElementById("diamondCalcForm");
  const alertBox = document.getElementById("calcAlert");
  const formTitle = document.getElementById("calcFormTitle");
  const typeSelect = document.getElementById("calcDiamondType");
  const shapeSelect = document.getElementById("calcDiamondShape");
  const caratInput = document.getElementById("calcDiamondCarat");
  const sizeSelect = document.getElementById("calcDiamondSize");
  const sizeReqMark = document.getElementById("calcSizeReqMark");
  const colorInput = document.getElementById("calcDiamondColor");
  const qtyInput = document.getElementById("calcDiamondQty");
  const noteInput = document.getElementById("calcDiamondNote");
  const chartHint = document.getElementById("calcChartHint");
  const saveBtn = document.getElementById("saveCalcEntryBtn");
  const cancelEditBtn = document.getElementById("cancelEditCalcBtn");
  const outputContainer = document.getElementById("diamondOutputSections");
  const totalCountEl = document.getElementById("totalCalcCount");
  const clearAllBtn = document.getElementById("clearAllEntriesBtn");
  const shareWhatsappBtn = document.getElementById("shareWhatsappBtn");

  let entries = [];
  let editingId = null;

  function loadEntries() {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      entries = Array.isArray(parsed) ? parsed : [];
    } catch (_err) {
      entries = [];
    }
  }

  function saveEntries() {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(entries));
    } catch (_err) {
      // Ignore storage quota errors
    }
  }

  function showAlert(type, msg) {
    alertBox.className = `alert alert-${type}`;
    alertBox.textContent = msg;
    alertBox.classList.remove("hidden");
  }

  function hideAlert() {
    alertBox.classList.add("hidden");
    alertBox.textContent = "";
  }

  function escapeHtml(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function populateShapes() {
    const chart = window.DOD_STONE_CHART || {};
    const shapes = Object.keys(chart);
    shapeSelect.innerHTML = "";
    shapes.forEach((sh) => {
      const opt = document.createElement("option");
      opt.value = sh;
      opt.textContent = sh;
      shapeSelect.appendChild(opt);
    });
  }

  function populateSizesForShape(shape, preserveSize = "") {
    const chart = window.DOD_STONE_CHART || {};
    const rows = chart[shape] || [];
    sizeSelect.innerHTML = `<option value="">-- Select Size (mm) --</option>`;
    rows.forEach((item) => {
      const opt = document.createElement("option");
      opt.value = item.size;
      opt.textContent = `${item.size} mm (${item.carat} ct)`;
      sizeSelect.appendChild(opt);
    });
    if (preserveSize && rows.some((r) => r.size === preserveSize)) {
      sizeSelect.value = preserveSize;
    }
  }

  function isLabGrownSelected() {
    return typeSelect.value === "Lab Diamond";
  }

  function syncTypeBehavior() {
    const isLab = isLabGrownSelected();
    if (sizeReqMark) {
      sizeReqMark.classList.toggle("hidden", isLab);
    }
    if (isLab) {
      chartHint.textContent = "Auto-size is disabled for Lab Diamond. Leave Size (mm) empty if not needed.";
    } else {
      autoSelectSizeFromCarat();
    }
  }

  function autoSelectSizeFromCarat() {
    if (isLabGrownSelected()) {
      chartHint.textContent = "Auto-size is disabled for Lab Diamond. Leave Size (mm) empty if not needed.";
      return;
    }
    const shape = shapeSelect.value;
    const rawCarat = caratInput.value.trim();
    if (!rawCarat) {
      chartHint.textContent = "Enter carat to auto-select equal or nearest higher size (mm).";
      return;
    }
    if (!window.lookupStoneSizeByCarat) return;
    const match = window.lookupStoneSizeByCarat(shape, rawCarat, 1);
    if (match) {
      sizeSelect.value = match.size;
      chartHint.textContent = `Auto-selected ${match.size} mm (Chart carat: ${match.carat} ct).`;
    } else {
      chartHint.textContent = "Enter a valid positive carat value (e.g. 0.50 or 1.25).";
    }
  }

  function resetFormMode() {
    editingId = null;
    formTitle.textContent = "Add Diamond Entry";
    saveBtn.textContent = "+ Add Entry";
    cancelEditBtn.classList.add("hidden");
    caratInput.value = "";
    colorInput.value = "";
    qtyInput.value = "1";
    noteInput.value = "";
    populateSizesForShape(shapeSelect.value);
    syncTypeBehavior();
  }

  function groupEntriesByType() {
    const groups = new Map();
    (cfg.stoneTypes || []).forEach((t) => groups.set(t, []));
    entries.forEach((entry) => {
      const key = entry.diamondType || "Other";
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(entry);
    });
    return groups;
  }

  function renderOutput() {
    totalCountEl.textContent = String(entries.length);
    if (!entries.length) {
      outputContainer.innerHTML = `<p class="hint" style="padding:12px 0;">No diamond entries added yet. Use the form above to add entries.</p>`;
      return;
    }

    const groups = groupEntriesByType();
    const htmlParts = [];

    groups.forEach((groupItems, typeTitle) => {
      if (!groupItems.length) return;
      const rowsHtml = groupItems
        .map(
          (item, idx) => `
          <tr>
            <td>${idx + 1}</td>
            <td><strong>${escapeHtml(item.shape)}</strong></td>
            <td>${item.sizeMm ? `${escapeHtml(item.sizeMm)} mm` : ""}</td>
            <td>${escapeHtml(item.carat)} ct</td>
            <td>${escapeHtml(item.color || "")}</td>
            <td>${escapeHtml(item.qty || "1")}</td>
            <td>${escapeHtml(item.note || "")}</td>
            <td>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                <button type="button" class="btn btn-outline calc-edit-btn" data-id="${escapeHtml(item.id)}" style="padding:5px 10px;font-size:12.5px;">Edit</button>
                <button type="button" class="btn btn-danger calc-delete-btn" data-id="${escapeHtml(item.id)}" style="padding:5px 10px;font-size:12.5px;">Delete</button>
              </div>
            </td>
          </tr>`
        )
        .join("");

      htmlParts.push(`
        <div class="diamond-group-block">
          <div class="diamond-group-header">
            <span>${escapeHtml(typeTitle)}</span>
            <span class="diamond-group-count">${groupItems.length} ${groupItems.length === 1 ? "Entry" : "Entries"}</span>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th style="width:48px;">#</th>
                  <th>Shape</th>
                  <th>Size (mm)</th>
                  <th>Carat</th>
                  <th>Color</th>
                  <th style="width:80px;">Qty</th>
                  <th>Remark</th>
                  <th style="width:160px;">Actions</th>
                </tr>
              </thead>
              <tbody>${rowsHtml}</tbody>
            </table>
          </div>
        </div>
      `);
    });

    outputContainer.innerHTML = htmlParts.join("");
  }

  function buildPlainTextMessage() {
    if (!entries.length) return "";
    const groups = groupEntriesByType();
    const lines = [`${cfg.storeName || "Dad Of Diamond"} - Diamond Details`, ""];

    groups.forEach((groupItems, typeTitle) => {
      if (!groupItems.length) return;
      lines.push(`${typeTitle}:`);
      groupItems.forEach((item, idx) => {
        const sizePart = item.sizeMm ? ` | Size: ${item.sizeMm} mm` : "";
        const colorPart = item.color ? ` | Color: ${item.color}` : "";
        const qtyPart = item.qty ? ` | Qty: ${item.qty}` : "";
        const notePart = item.note ? ` | Note: ${item.note}` : "";
        lines.push(`${idx + 1}. ${item.shape}${sizePart} | Carat: ${item.carat} ct${colorPart}${qtyPart}${notePart}`);
      });
      lines.push("");
    });

    return lines.join("\n").trim();
  }

  typeSelect.addEventListener("change", syncTypeBehavior);

  shapeSelect.addEventListener("change", () => {
    populateSizesForShape(shapeSelect.value);
    autoSelectSizeFromCarat();
  });

  caratInput.addEventListener("input", autoSelectSizeFromCarat);

  form.addEventListener("keydown", (e) => {
    if (e.target && e.target.tagName === "INPUT" && e.target.type === "number") {
      if (["e", "E", "+", "-", "."].includes(e.key)) {
        e.preventDefault();
      }
    }
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    hideAlert();

    const diamondType = typeSelect.value.trim();
    const shape = shapeSelect.value.trim();
    const rawCarat = caratInput.value.trim();
    const sizeMm = sizeSelect.value.trim();
    const color = colorInput.value.trim();
    const qtyRaw = qtyInput.value.trim();
    const note = noteInput.value.trim();

    const caratMatch = rawCarat.match(/^\d+(?:\.\d+)?$/);
    if (!diamondType) {
      showAlert("error", "Please select a Diamond Type.");
      return;
    }
    if (!shape) {
      showAlert("error", "Please select a Diamond Shape.");
      return;
    }
    if (!caratMatch || parseFloat(rawCarat) <= 0) {
      showAlert("error", "Please enter a valid positive Diamond Carat (e.g. 0.50 or 1.25).");
      caratInput.focus();
      return;
    }
    if (!isLabGrownSelected() && !sizeMm) {
      showAlert("error", "Please select a Diamond Size (mm) from the chart.");
      sizeSelect.focus();
      return;
    }
    if (color.length > 40) {
      showAlert("error", "Color must be at most 40 characters.");
      colorInput.focus();
      return;
    }
    if (qtyRaw && (!/^\d+$/.test(qtyRaw) || Number(qtyRaw) < 1)) {
      showAlert("error", "Quantity must be a positive whole number.");
      qtyInput.focus();
      return;
    }
    if (note.length > 120) {
      showAlert("error", "Remark must be at most 120 characters.");
      noteInput.focus();
      return;
    }

    if (editingId) {
      const idx = entries.findIndex((item) => item.id === editingId);
      if (idx >= 0) {
        entries[idx] = {
          id: editingId,
          diamondType,
          shape,
          carat: rawCarat,
          sizeMm,
          color,
          qty: qtyRaw || "1",
          note
        };
      }
      showAlert("success", "Diamond entry updated.");
    } else {
      entries.push({
        id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
        diamondType,
        shape,
        carat: rawCarat,
        sizeMm,
        color,
        qty: qtyRaw || "1",
        note
      });
      const sizeLabel = sizeMm ? `${sizeMm} mm, ` : "";
      showAlert("success", `Added ${shape} (${sizeLabel}${rawCarat} ct) under ${diamondType}.`);
    }

    saveEntries();
    renderOutput();
    resetFormMode();
  });

  cancelEditBtn.addEventListener("click", () => {
    hideAlert();
    resetFormMode();
  });

  outputContainer.addEventListener("click", (e) => {
    const editBtn = e.target.closest(".calc-edit-btn");
    if (editBtn) {
      const entry = entries.find((item) => item.id === editBtn.dataset.id);
      if (!entry) return;
      hideAlert();
      editingId = entry.id;
      typeSelect.value = entry.diamondType;
      shapeSelect.value = entry.shape;
      populateSizesForShape(entry.shape, entry.sizeMm);
      caratInput.value = entry.carat;
      colorInput.value = entry.color || "";
      qtyInput.value = entry.qty || "1";
      noteInput.value = entry.note || "";
      syncTypeBehavior();
      formTitle.textContent = "Edit Diamond Entry";
      saveBtn.textContent = "Update Entry";
      cancelEditBtn.classList.remove("hidden");
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }

    const delBtn = e.target.closest(".calc-delete-btn");
    if (delBtn) {
      entries = entries.filter((item) => item.id !== delBtn.dataset.id);
      if (editingId === delBtn.dataset.id) {
        resetFormMode();
      }
      saveEntries();
      renderOutput();
      showAlert("success", "Entry deleted.");
    }
  });

  clearAllBtn.addEventListener("click", () => {
    if (!entries.length) return;
    if (!window.confirm("Clear all diamond entries?")) return;
    entries = [];
    saveEntries();
    resetFormMode();
    renderOutput();
    showAlert("success", "All entries cleared.");
  });

  shareWhatsappBtn.addEventListener("click", () => {
    const text = buildPlainTextMessage();
    if (!text) {
      showAlert("error", "Add at least one diamond entry before sharing on WhatsApp.");
      return;
    }
    const url = `https://wa.me/?text=${encodeURIComponent(text)}`;
    window.open(url, "_blank", "noopener");
  });

  populateShapes();
  populateSizesForShape(shapeSelect.value);
  syncTypeBehavior();
  loadEntries();
  renderOutput();
})();
