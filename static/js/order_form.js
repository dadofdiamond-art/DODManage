(function () {
  "use strict";

  const config = window.DOD_CONFIG || {
    maxImages: 10,
    maxVideos: 2,
    maxVideoMb: 200,
    stoneTypes: ["Lab Diamond", "Moissanite", "Natural", "Gemstone", "Colored Stone"],
    stoneShapes: [
      "Marquise",
      "Round",
      "Pear",
      "Oval",
      "Emerald",
      "Radiant",
      "Heart",
      "Asscher",
      "Cushion",
      "Custom shape"
    ]
  };

  const IMAGE_EXTS = new Set(["jpg", "jpeg", "png", "webp"]);
  const VIDEO_EXTS = new Set(["mp4", "mov"]);

  const form = document.getElementById("orderForm");
  const alertBox = document.getElementById("formAlert");
  const orderIdInput = document.getElementById("order_id");
  const orderIdStatus = document.getElementById("orderIdStatus");
  const productTypeSelect = document.getElementById("product_type");
  const metalOptionSelect = document.getElementById("metal_option_select");
  const customMetalInput = document.getElementById("custom_metal_option");
  const hiddenMetalInput = document.getElementById("metal_option");
  const sizeClosureSelect = document.getElementById("size_closure_select");
  const customSizeInput = document.getElementById("custom_size_closure");
  const hiddenSizeInput = document.getElementById("size_or_closure");

  const addStoneBtn = document.getElementById("addStoneBtn");
  const stonesContainer = document.getElementById("stonesContainer");
  const noStonesHint = document.getElementById("noStonesHint");

  const mainImageDropzone = document.getElementById("mainImageDropzone");
  const mainImageInput = document.getElementById("mainImageInput");
  const mainImageCountText = document.getElementById("mainImageCountText");
  const mainImagePreviewGrid = document.getElementById("mainImagePreviewGrid");

  const extraImageDropzone = document.getElementById("extraImageDropzone");
  const extraImageInput = document.getElementById("extraImageInput");
  const extraImageCountText = document.getElementById("extraImageCountText");
  const extraImagePreviewGrid = document.getElementById("extraImagePreviewGrid");

  const videoDropzone = document.getElementById("videoDropzone");
  const videoInput = document.getElementById("videoInput");
  const videoCountText = document.getElementById("videoCountText");
  const videoPreviewList = document.getElementById("videoPreviewList");

  const submitBtn = document.getElementById("submitBtn");
  const resetFormBtn = document.getElementById("resetFormBtn");

  const maxExtraImages = Math.max(0, (config.maxImages || 10) - 1);
  let selectedMainImage = null;
  let selectedExtraImages = [];
  let selectedVideos = [];
  let orderIdAvailable = false;
  let orderIdTimer = null;

  function showAlert(type, htmlContent) {
    alertBox.className = `alert alert-${type}`;
    alertBox.innerHTML = htmlContent;
    alertBox.classList.remove("hidden");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function hideAlert() {
    alertBox.classList.add("hidden");
    alertBox.innerHTML = "";
  }

  // --- Conditional Size / Closure Options ---
  function buildRingSizes() {
    const sizes = [];
    for (let whole = 3; whole <= 13; whole++) {
      sizes.push(`US ${whole}`);
      if (whole < 13) {
        sizes.push(`US ${whole}.25`);
        sizes.push(`US ${whole}.5`);
        sizes.push(`US ${whole}.75`);
      }
    }
    return sizes;
  }

  const SIZE_CLOSURE_MAP = {
    "Engagement Ring": buildRingSizes(),
    "Wedding Band": buildRingSizes(),
    "Ring": buildRingSizes(),
    "Bracelet": ['6"', '6.5"', '7"', '7.5"', '8"', "Custom"],
    "Pendant / Necklace": ["Pendant Only", '16" Chain', '18" Chain', '20" Chain', "Custom Bail"],
    "Bracelet / Necklace / Chain": ['6"', '6.5"', '7"', '7.5"', '8"', '16"', '18"', '20"', "Custom"],
    "Pendant": ["Pendant Only", '16" Chain', '18" Chain', "Custom Bail"],
    "Earrings": [
      "Push Back / Friction",
      "Screw Back",
      "La Poussette",
      "Leverback",
      "Hinge / Huggie",
      "Latch Back"
    ],
    "Other (Brooch, Nose Pin, etc.)": [
      "Safety Catch",
      "L-Shape",
      "Nose Bone",
      "Screw Stud",
      "Custom"
    ]
  };

  function syncSizeClosureValue() {
    const selected = sizeClosureSelect.value;
    const isCustom = selected === "Custom" || selected === "Custom Bail";
    if (isCustom) {
      customSizeInput.classList.remove("hidden");
      customSizeInput.required = true;
      const customText = customSizeInput.value.trim();
      hiddenSizeInput.value = customText ? `${selected}: ${customText}` : selected;
    } else {
      customSizeInput.classList.add("hidden");
      customSizeInput.required = false;
      customSizeInput.value = "";
      hiddenSizeInput.value = selected;
    }
  }

  function populateSizeClosureOptions() {
    const ptype = productTypeSelect.value;
    const options = SIZE_CLOSURE_MAP[ptype] || ["Custom"];
    sizeClosureSelect.innerHTML = "";
    const optBlank = document.createElement("option");
    optBlank.value = "";
    optBlank.textContent = "-- Select Size / Closure --";
    sizeClosureSelect.appendChild(optBlank);
    options.forEach((opt) => {
      const el = document.createElement("option");
      el.value = opt;
      el.textContent = opt;
      sizeClosureSelect.appendChild(el);
    });
    syncSizeClosureValue();
  }

  const SIDE_ENGRAVING_MAP = config.sideEngravingMap || {
    "925 Sterling Silver": "DOD 925S",
    "10K Solid Gold": "DOD 10KT",
    "14K Solid Gold": "DOD 14KT",
    "18K Solid Gold": "DOD 18KT",
    "950 Platinum": "DOD 950P"
  };
  const ENGRAVING_PREFIX = config.engravingPrefix || "DOD";
  const HAS_FIXED_ENGRAVING = config.hasFixedEngraving !== false;
  const REQUIRE_FIELDS = config.requireFields !== false;

  function syncMetalOptionValue() {
    const selected = metalOptionSelect.value;
    const isCustom = selected === "Custom Metal";
    if (isCustom) {
      customMetalInput.classList.remove("hidden");
      customMetalInput.required = true;
      const customText = customMetalInput.value.trim();
      hiddenMetalInput.value = customText || "Custom Metal";
    } else {
      customMetalInput.classList.add("hidden");
      customMetalInput.required = false;
      customMetalInput.value = "";
      hiddenMetalInput.value = selected;
    }
    const sideEngravingInput = document.getElementById("side_engraving");
    if (sideEngravingInput && HAS_FIXED_ENGRAVING) {
      sideEngravingInput.value = SIDE_ENGRAVING_MAP[selected] || ENGRAVING_PREFIX;
    }
  }

  metalOptionSelect.addEventListener("change", () => {
    syncMetalOptionValue();
    if (metalOptionSelect.value === "Custom Metal") {
      customMetalInput.focus();
    }
  });
  customMetalInput.addEventListener("input", syncMetalOptionValue);

  productTypeSelect.addEventListener("change", populateSizeClosureOptions);
  sizeClosureSelect.addEventListener("change", syncSizeClosureValue);
  customSizeInput.addEventListener("input", syncSizeClosureValue);

  // --- Real-time Order ID Duplicate Check ---
  async function checkOrderIdAvailability(rawVal) {
    const val = rawVal.trim();
    if (!val) {
      orderIdAvailable = false;
      orderIdStatus.className = "hint";
      orderIdStatus.textContent = "Alphanumeric, max 15 characters.";
      return;
    }
    if (!/^[A-Za-z0-9]{1,15}$/.test(val)) {
      orderIdAvailable = false;
      orderIdStatus.className = "hint err";
      orderIdStatus.textContent = "Only letters and numbers allowed (max 15 chars).";
      return;
    }

    try {
      const resp = await fetch(`/api/check-order-id/${encodeURIComponent(val)}`);
      const data = await resp.json();
      if (data.available) {
        orderIdAvailable = true;
        orderIdStatus.className = "hint ok";
        orderIdStatus.textContent = `Order ID "${val}" is available.`;
      } else {
        orderIdAvailable = false;
        orderIdStatus.className = "hint err";
        orderIdStatus.innerHTML = `Order ID "${val}" already exists in orders.db. <button type="button" id="deleteExistingOrderBtn" class="btn btn-danger-ghost" style="padding:2px 6px;margin-left:4px;">Delete stored entry</button>`;
        const delExistingBtn = document.getElementById("deleteExistingOrderBtn");
        if (delExistingBtn) {
          delExistingBtn.addEventListener("click", async () => {
            if (!window.confirm(`Delete stored order "${val}" and all its files?`)) return;
            const delResp = await fetch(`/api/orders/${encodeURIComponent(val)}`, {
              method: "DELETE"
            });
            if (delResp.ok) {
              showAlert("success", `Stored order <strong>${val}</strong> deleted. You can now reuse this Order ID.`);
              await checkOrderIdAvailability(val);
            } else {
              showAlert("error", `Unable to delete stored order "${val}".`);
            }
          });
        }
      }
    } catch (_err) {
      orderIdStatus.className = "hint";
      orderIdStatus.textContent = "Unable to verify Order ID right now.";
    }
  }

  orderIdInput.addEventListener("input", () => {
    clearTimeout(orderIdTimer);
    orderIdTimer = setTimeout(() => {
      checkOrderIdAvailability(orderIdInput.value);
    }, 220);
  });

  // --- Repeatable Stone Details Rows ---
  function updateStoneRowNumbers() {
    const rows = stonesContainer.querySelectorAll(".stone-row");
    rows.forEach((row, idx) => {
      row.querySelector(".stone-row-title").textContent = `Stone #${idx + 1}`;
    });
    noStonesHint.classList.toggle("hidden", rows.length > 0);
  }

  function addStoneRow(initial = {}) {
    const row = document.createElement("div");
    row.className = "stone-row";

    const stoneTypeOptions =
      `<option value="">-- Select Stone Type --</option>` +
      config.stoneTypes
        .map(
          (st) =>
            `<option value="${st}" ${initial.stone_type === st ? "selected" : ""}>${st}</option>`
        )
        .join("");

    const shapesList = config.stoneShapes || [
      "Marquise",
      "Round",
      "Pear",
      "Oval",
      "Emerald",
      "Radiant",
      "Heart",
      "Asscher",
      "Cushion",
      "Custom shape"
    ];
    const initialShape = initial.shape || "";
    const isCustomInitial = Boolean(initial.shape) && !shapesList.includes(initial.shape);
    const shapeOptions =
      `<option value="">-- Select Shape --</option>` +
      shapesList
        .map((sh) => {
          const isSelected = isCustomInitial ? sh === "Custom shape" : initialShape === sh;
          return `<option value="${sh}" ${isSelected ? "selected" : ""}>${sh}</option>`;
        })
        .join("");

    const stoneCategory = initial.stone_category === "Side Stone" ? "Side Stone" : "Center Stone";
    const parseCaratNum = (val) => {
      const m = String(val || "").match(/(\d+(?:\.\d+)?)/);
      return m ? parseFloat(m[1]) : 0;
    };
    const showIgiInitial = parseCaratNum(initial.carat_weight) >= 1 || Boolean(initial.igi_certificate);

    row.innerHTML = `
      <div class="stone-row-header">
        <span class="stone-row-title">Stone</span>
        <button type="button" class="btn btn-danger-ghost remove-stone-btn">Remove</button>
      </div>
      <div class="stone-grid">
        <div class="field">
          <label>Stone Position</label>
          <select class="stone-category">
            <option value="Center Stone" ${stoneCategory === "Center Stone" ? "selected" : ""}>Center Stone</option>
            <option value="Side Stone" ${stoneCategory === "Side Stone" ? "selected" : ""}>Side Stone</option>
          </select>
        </div>
        <div class="field">
          <label>Stone Type</label>
          <select class="stone-type">${stoneTypeOptions}</select>
        </div>
        <div class="field">
          <label>Shape</label>
          <select class="stone-shape">${shapeOptions}</select>
          <input
            type="text"
            class="stone-shape-custom ${isCustomInitial || initialShape === "Custom shape" ? "" : "hidden"}"
            placeholder="Specify custom shape"
            value="${isCustomInitial ? initial.shape : ""}"
          />
        </div>
        <div class="field">
          <label>Size (mm)</label>
          <select class="stone-size-select"></select>
          <input type="text" class="stone-size hidden" placeholder="Custom size (e.g. 9.0 x 6.5)" value="${initial.size_mm || ""}" />
        </div>
        <div class="field">
          <label>Carat Weight</label>
          <input type="text" inputmode="decimal" class="stone-carat" placeholder="e.g. 1.50" value="${initial.carat_weight || ""}" />
        </div>
        <div class="field">
          <label>Color</label>
          <input type="text" class="stone-color" placeholder="e.g. E-F, D" value="${initial.color || ""}" />
        </div>
        <div class="field">
          <label>Clarity</label>
          <input type="text" class="stone-clarity" placeholder="e.g. VVS1, VS2" value="${initial.clarity || ""}" />
        </div>
        <div class="field stone-igi-field ${showIgiInitial ? "" : "hidden"}">
          <label>IGI Certificate No.</label>
          <input type="text" class="stone-igi" placeholder="e.g. LG612345678" value="${initial.igi_certificate || ""}" />
        </div>
        <div class="field">
          <label>Quantity <span class="hint">(Optional)</span></label>
          <input type="number" min="1" class="stone-qty" placeholder="e.g. 1, 18" value="${initial.quantity || ""}" />
        </div>
        <div class="field">
          <label>Other Remark</label>
          <input type="text" class="stone-remark" placeholder="Any stone remark" value="${initial.other_remark || ""}" />
        </div>
      </div>
    `;

    const categorySelect = row.querySelector(".stone-category");
    const stoneTypeSelect = row.querySelector(".stone-type");
    const caratInput = row.querySelector(".stone-carat");
    const sizeSelect = row.querySelector(".stone-size-select");
    const sizeInput = row.querySelector(".stone-size");
    const qtyInput = row.querySelector(".stone-qty");
    const igiField = row.querySelector(".stone-igi-field");
    const igiInput = row.querySelector(".stone-igi");
    const shapeSelect = row.querySelector(".stone-shape");
    const customShapeInput = row.querySelector(".stone-shape-custom");

    let sizeManuallySelected = Boolean(initial.size_mm);

    function isSideStone() {
      return categorySelect.value === "Side Stone";
    }

    function isLabGrownDiamond() {
      const t = (stoneTypeSelect.value || "").trim().toLowerCase();
      return t === "lab diamond" || (t.includes("lab") && t.includes("diamond")) || t.includes("lab grown");
    }

    function updateIgiVisibility() {
      const showIgi = parseCaratNum(caratInput.value) >= 1;
      igiField.classList.toggle("hidden", !showIgi);
      if (!showIgi) {
        igiInput.value = "";
      }
    }

    function populateChartDropdowns() {
      if (isSideStone()) {
        sizeSelect.classList.add("hidden");
        sizeInput.classList.remove("hidden");
        return;
      }

      sizeSelect.classList.remove("hidden");

      const chart = window.DOD_STONE_CHART || {};
      const shape = shapeSelect.value;
      const entries = chart[shape] || [];

      const prevSize = sizeInput.value.trim();

      sizeSelect.innerHTML = `<option value="">-- Auto / Select Size --</option>`;
      entries.forEach((e) => {
        const opt = document.createElement("option");
        opt.value = e.size;
        opt.textContent = e.size;
        sizeSelect.appendChild(opt);
      });
      const customSizeOpt = document.createElement("option");
      customSizeOpt.value = "__custom__";
      customSizeOpt.textContent = "Custom Size";
      sizeSelect.appendChild(customSizeOpt);

      if (!entries.length) {
        sizeSelect.value = "__custom__";
        sizeInput.classList.remove("hidden");
        return;
      }

      if (prevSize && entries.some((e) => e.size === prevSize)) {
        sizeSelect.value = prevSize;
        sizeInput.classList.add("hidden");
      } else if (prevSize && sizeManuallySelected) {
        sizeSelect.value = "__custom__";
        sizeInput.classList.remove("hidden");
      } else {
        sizeSelect.value = "";
        sizeInput.classList.add("hidden");
      }
    }

    function autoCalculateSizeFromChart() {
      if (isSideStone() || isLabGrownDiamond()) return;
      if (sizeManuallySelected && sizeSelect.value === "__custom__") return;
      if (!caratInput.value.trim()) {
        if (!sizeManuallySelected) {
          sizeSelect.value = "";
          sizeInput.value = "";
          sizeInput.classList.add("hidden");
        }
        return;
      }
      if (!window.lookupStoneSizeByCarat) return;
      const match = window.lookupStoneSizeByCarat(
        shapeSelect.value,
        caratInput.value,
        qtyInput.value
      );
      if (match) {
        sizeSelect.value = match.size;
        sizeInput.value = match.size;
        sizeInput.classList.add("hidden");
        sizeManuallySelected = false;
      }
    }

    stoneTypeSelect.addEventListener("change", () => {
      if (isLabGrownDiamond()) {
        if (!sizeManuallySelected) {
          sizeSelect.value = "";
          sizeInput.value = "";
          sizeInput.classList.add("hidden");
        }
      } else {
        autoCalculateSizeFromChart();
      }
    });

    categorySelect.addEventListener("change", () => {
      populateChartDropdowns();
      autoCalculateSizeFromChart();
    });

    sizeSelect.addEventListener("change", () => {
      sizeManuallySelected = Boolean(sizeSelect.value);
      if (sizeSelect.value === "__custom__") {
        sizeInput.classList.remove("hidden");
        sizeInput.focus();
      } else {
        sizeInput.classList.add("hidden");
        sizeInput.value = sizeSelect.value;
      }
    });

    sizeInput.addEventListener("input", () => {
      sizeManuallySelected = Boolean(sizeInput.value.trim());
    });

    caratInput.addEventListener("keydown", (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const allowedNav = [
        "Backspace",
        "Delete",
        "Tab",
        "Escape",
        "Enter",
        "ArrowLeft",
        "ArrowRight",
        "Home",
        "End"
      ];
      if (allowedNav.includes(e.key)) return;
      if (e.key === ".") {
        if (caratInput.value.includes(".")) {
          e.preventDefault();
        }
        return;
      }
      if (!/^\d$/.test(e.key)) {
        e.preventDefault();
      }
    });

    caratInput.addEventListener("input", () => {
      let cleaned = caratInput.value.replace(/[^0-9.]/g, "");
      const dotIdx = cleaned.indexOf(".");
      if (dotIdx !== -1) {
        cleaned = cleaned.slice(0, dotIdx + 1) + cleaned.slice(dotIdx + 1).replace(/\./g, "");
      }
      if (caratInput.value !== cleaned) {
        caratInput.value = cleaned;
      }
      updateIgiVisibility();
      autoCalculateSizeFromChart();
    });

    qtyInput.addEventListener("input", () => {
      autoCalculateSizeFromChart();
    });

    shapeSelect.addEventListener("change", () => {
      const showCustom = shapeSelect.value === "Custom shape";
      customShapeInput.classList.toggle("hidden", !showCustom);
      if (!showCustom) {
        customShapeInput.value = "";
      } else {
        customShapeInput.focus();
      }
      if (!sizeManuallySelected) {
        sizeInput.value = "";
      }
      populateChartDropdowns();
      autoCalculateSizeFromChart();
    });

    populateChartDropdowns();
    updateIgiVisibility();

    row.querySelector(".remove-stone-btn").addEventListener("click", () => {
      row.remove();
      updateStoneRowNumbers();
    });

    stonesContainer.appendChild(row);
    updateStoneRowNumbers();
  }

  addStoneBtn.addEventListener("click", () => addStoneRow());

  function collectStones() {
    const rows = stonesContainer.querySelectorAll(".stone-row");
    const list = [];
    rows.forEach((row) => {
      const selectedShape = row.querySelector(".stone-shape").value.trim();
      const customShape = row.querySelector(".stone-shape-custom").value.trim();
      const resolvedShape =
        selectedShape === "Custom shape" ? customShape || "Custom shape" : selectedShape;

      const stone = {
        stone_category: row.querySelector(".stone-category").value.trim() || "Center Stone",
        stone_type: row.querySelector(".stone-type").value.trim(),
        shape: resolvedShape,
        size_mm: row.querySelector(".stone-size").value.trim(),
        carat_weight: row.querySelector(".stone-carat").value.trim(),
        color: row.querySelector(".stone-color").value.trim(),
        clarity: row.querySelector(".stone-clarity").value.trim(),
        igi_certificate: row.querySelector(".stone-igi").value.trim(),
        quantity: row.querySelector(".stone-qty").value.trim(),
        other_remark: row.querySelector(".stone-remark").value.trim()
      };
      if (
        stone.size_mm ||
        stone.carat_weight ||
        stone.color ||
        stone.clarity ||
        stone.igi_certificate ||
        stone.quantity ||
        stone.other_remark ||
        customShape ||
        stone.shape
      ) {
        list.push(stone);
      }
    });
    return list;
  }

  // --- Drag & Drop Media Validation & Previews ---
  function getExtension(filename) {
    const idx = filename.lastIndexOf(".");
    return idx >= 0 ? filename.slice(idx + 1).toLowerCase() : "";
  }

  function createImagePreviewCard(file, onRemove) {
    const card = document.createElement("div");
    card.className = "preview-item";

    const img = document.createElement("img");
    img.alt = file.name;
    const reader = new FileReader();
    reader.onload = (e) => {
      img.src = e.target.result;
    };
    reader.readAsDataURL(file);

    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "remove-chip";
    removeBtn.textContent = "×";
    removeBtn.title = "Remove image";
    removeBtn.addEventListener("click", onRemove);

    const nameEl = document.createElement("div");
    nameEl.className = "preview-name";
    nameEl.textContent = file.name;

    card.appendChild(img);
    card.appendChild(removeBtn);
    card.appendChild(nameEl);
    return card;
  }

  function renderMainImagePreview() {
    mainImageCountText.textContent = `${selectedMainImage ? 1 : 0} / 1 image selected`;
    mainImagePreviewGrid.innerHTML = "";
    if (!selectedMainImage) return;
    mainImagePreviewGrid.appendChild(
      createImagePreviewCard(selectedMainImage, () => {
        selectedMainImage = null;
        renderMainImagePreview();
      })
    );
  }

  function renderExtraImagePreviews() {
    extraImageCountText.textContent = `${selectedExtraImages.length} / ${maxExtraImages} extra images selected`;
    extraImagePreviewGrid.innerHTML = "";
    selectedExtraImages.forEach((file, idx) => {
      extraImagePreviewGrid.appendChild(
        createImagePreviewCard(file, () => {
          selectedExtraImages.splice(idx, 1);
          renderExtraImagePreviews();
        })
      );
    });
  }

  function renderVideoList() {
    videoCountText.textContent = `${selectedVideos.length} / ${config.maxVideos} videos selected`;
    videoPreviewList.innerHTML = "";
    selectedVideos.forEach((file, idx) => {
      const chip = document.createElement("div");
      chip.className = "video-chip";
      const sizeMb = (file.size / (1024 * 1024)).toFixed(2);
      chip.innerHTML = `
        <span><strong>${file.name}</strong> <span class="hint">(${sizeMb} MB)</span></span>
        <button type="button" class="btn btn-danger-ghost">Remove</button>
      `;
      chip.querySelector("button").addEventListener("click", () => {
        selectedVideos.splice(idx, 1);
        renderVideoList();
      });
      videoPreviewList.appendChild(chip);
    });
  }

  function handleIncomingMainImage(fileList) {
    if (!fileList || !fileList.length) return;
    if (selectedMainImage) {
      showAlert(
        "error",
        "Only 1 image is allowed in the First Image section. Remove the current image first or add more in Extra Images."
      );
      return;
    }
    if (fileList.length > 1) {
      showAlert("error", "First Image only allows 1 image to be inserted.");
      return;
    }
    const file = fileList[0];
    const ext = getExtension(file.name);
    if (!IMAGE_EXTS.has(ext)) {
      showAlert("error", `"${file.name}" is not a supported image (.jpg, .jpeg, .png, .webp).`);
      return;
    }
    selectedMainImage = file;
    renderMainImagePreview();
  }

  function handleIncomingExtraImages(fileList) {
    const errors = [];
    for (const file of fileList) {
      const ext = getExtension(file.name);
      if (!IMAGE_EXTS.has(ext)) {
        errors.push(`"${file.name}" is not a supported image (.jpg, .jpeg, .png, .webp).`);
        continue;
      }
      if (selectedExtraImages.length >= maxExtraImages) {
        errors.push(`Maximum ${maxExtraImages} extra images allowed.`);
        break;
      }
      selectedExtraImages.push(file);
    }
    if (errors.length) {
      showAlert("error", errors.join("<br />"));
    }
    renderExtraImagePreviews();
  }

  function handleIncomingVideos(fileList) {
    const errors = [];
    const maxBytes = config.maxVideoMb * 1024 * 1024;
    for (const file of fileList) {
      const ext = getExtension(file.name);
      if (!VIDEO_EXTS.has(ext)) {
        errors.push(`"${file.name}" is not a supported video (.mp4, .mov).`);
        continue;
      }
      if (file.size > maxBytes) {
        errors.push(`"${file.name}" exceeds the ${config.maxVideoMb} MB size limit.`);
        continue;
      }
      if (selectedVideos.length >= config.maxVideos) {
        errors.push(`Maximum ${config.maxVideos} videos allowed.`);
        break;
      }
      selectedVideos.push(file);
    }
    if (errors.length) {
      showAlert("error", errors.join("<br />"));
    }
    renderVideoList();
  }

  function wireDropzone(dropzone, input, handler) {
    dropzone.addEventListener("click", () => input.click());
    dropzone.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        input.click();
      }
    });
    dropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    });
    dropzone.addEventListener("dragleave", () => {
      dropzone.classList.remove("dragover");
    });
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("dragover");
      if (e.dataTransfer && e.dataTransfer.files) {
        handler(e.dataTransfer.files);
      }
    });
    input.addEventListener("change", () => {
      if (input.files) {
        handler(input.files);
        input.value = "";
      }
    });
  }

  wireDropzone(mainImageDropzone, mainImageInput, handleIncomingMainImage);
  wireDropzone(extraImageDropzone, extraImageInput, handleIncomingExtraImages);
  wireDropzone(videoDropzone, videoInput, handleIncomingVideos);

  // --- Form Submission ---

  // --- Field Validation ("Authentication" of every input field) ---
  const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
  const PHONE_RE = /^\+?[0-9\s\-()]{7,20}$/;
  const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
  const IGI_RE = /^[A-Za-z0-9\- ]{3,40}$/;

  function setFieldError(inputEl, message) {
    if (!inputEl) return;
    inputEl.classList.add("input-invalid");
    const container = inputEl.closest(".field") || inputEl.parentElement;
    if (!container) return;
    let errEl = container.querySelector(`.field-error-msg[data-for="${inputEl.id || inputEl.className}"]`);
    if (!errEl) {
      errEl = document.createElement("span");
      errEl.className = "field-error-msg";
      errEl.dataset.for = inputEl.id || inputEl.className;
      container.appendChild(errEl);
    }
    errEl.textContent = message;
  }

  function clearFieldError(inputEl) {
    if (!inputEl) return;
    inputEl.classList.remove("input-invalid");
    const container = inputEl.closest(".field") || inputEl.parentElement;
    if (!container) return;
    const errEl = container.querySelector(`.field-error-msg[data-for="${inputEl.id || inputEl.className}"]`);
    if (errEl) errEl.remove();
  }

  function clearAllFieldErrors() {
    form.querySelectorAll(".input-invalid").forEach((el) => el.classList.remove("input-invalid"));
    form.querySelectorAll(".field-error-msg").forEach((el) => el.remove());
  }

  function isValidIsoDate(val) {
    if (!DATE_RE.test(val)) return false;
    const d = new Date(`${val}T00:00:00Z`);
    if (Number.isNaN(d.getTime())) return false;
    const year = d.getUTCFullYear();
    return year >= 1900 && year <= 2100 && d.toISOString().slice(0, 10) === val;
  }

  function validateSingleField(el) {
    if (!el || !el.id) return "";
    const val = (el.value || "").trim();
    clearFieldError(el);

    switch (el.id) {
      case "order_id":
        if (!val && !REQUIRE_FIELDS) return "";
        if (!/^[A-Za-z0-9]{1,15}$/.test(val)) {
          const msg = "Order ID is required (alphanumeric, max 15 chars).";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      case "dispatch_date":
      case "order_placing_date":
      case "factory_receiving_date":
        if (val && !isValidIsoDate(val)) {
          const msg = "Enter a valid date (YYYY-MM-DD).";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      case "customer_name":
        if (!val && !REQUIRE_FIELDS) return "";
        if (val.length < 2 || val.length > 120) {
          const msg = "Customer Name is required (2–120 characters).";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      case "mobile_number":
        if (val) {
          const digits = val.replace(/\D/g, "");
          if (!PHONE_RE.test(val) || digits.length < 7) {
            const msg = "Enter a valid phone number (7–20 digits).";
            setFieldError(el, msg);
            return msg;
          }
        }
        return "";
      case "email":
        if (val && !EMAIL_RE.test(val)) {
          const msg = "Enter a valid email address.";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      case "living_address":
        if (val.length > 300) {
          const msg = "Address must be at most 300 characters.";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      case "product_sku":
        if (!val && !REQUIRE_FIELDS) return "";
        if (!val || val.length > 60) {
          const msg = "Product SKU is required (max 60 characters).";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      case "quantity": {
        if (!val && !REQUIRE_FIELDS) return "";
        if (!/^\d+$/.test(val) || Number(val) < 1 || Number(val) > 10000) {
          const msg = "Quantity must be a whole number between 1 and 10,000.";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      }
      case "custom_metal_option":
        if (metalOptionSelect.value === "Custom Metal" && (!val || val.length > 80)) {
          const msg = "Specify custom metal (max 80 characters).";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      case "cad_image_no":
        if (val.length > 60) {
          const msg = "CAD Image No. must be at most 60 characters.";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      case "custom_size_closure":
        if (
          (sizeClosureSelect.value === "Custom" || sizeClosureSelect.value === "Custom Bail") &&
          (!val || val.length > 80)
        ) {
          const msg = "Specify custom size / closure (max 80 characters).";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      case "engraving":
        if (val.length > 120) {
          const msg = "Center Engraving must be at most 120 characters.";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      case "special_requirements":
        if (val.length > 2000) {
          const msg = "Special Requirements must be at most 2000 characters.";
          setFieldError(el, msg);
          return msg;
        }
        return "";
      default:
        return "";
    }
  }

  function validateAllFormFields() {
    const errors = [];
    const fieldIds = [
      "order_id",
      "dispatch_date",
      "order_placing_date",
      "factory_receiving_date",
      "customer_name",
      "mobile_number",
      "email",
      "living_address",
      "product_sku",
      "quantity",
      "custom_metal_option",
      "cad_image_no",
      "custom_size_closure",
      "engraving",
      "special_requirements"
    ];
    fieldIds.forEach((id) => {
      const msg = validateSingleField(document.getElementById(id));
      if (msg) errors.push(msg);
    });

    const metalToneSelect = document.getElementById("metal_tone");
    clearFieldError(productTypeSelect);
    clearFieldError(metalOptionSelect);
    clearFieldError(metalToneSelect);
    clearFieldError(sizeClosureSelect);

    if (REQUIRE_FIELDS) {
      if (!productTypeSelect.value.trim()) {
        const m = "Please select a Product Type.";
        setFieldError(productTypeSelect, m);
        errors.push(m);
      }
      if (!metalOptionSelect.value.trim()) {
        const m = "Please select a Metal Option.";
        setFieldError(metalOptionSelect, m);
        errors.push(m);
      }
      if (!metalToneSelect.value.trim()) {
        const m = "Please select a Metal Tone.";
        setFieldError(metalToneSelect, m);
        errors.push(m);
      }
      if (!hiddenSizeInput.value.trim()) {
        const m = "Please select a Size / Closure.";
        setFieldError(sizeClosureSelect, m);
        errors.push(m);
      }
    }

    const stoneRows = stonesContainer.querySelectorAll(".stone-row");
    stoneRows.forEach((row, idx) => {
      const n = idx + 1;
      const typeSel = row.querySelector(".stone-type");
      const shapeSel = row.querySelector(".stone-shape");
      const customShape = row.querySelector(".stone-shape-custom");
      const qtyInput = row.querySelector(".stone-qty");
      const caratInput = row.querySelector(".stone-carat");
      const igiInput = row.querySelector(".stone-igi");

      clearFieldError(typeSel);
      clearFieldError(shapeSel);
      clearFieldError(customShape);
      clearFieldError(qtyInput);
      clearFieldError(caratInput);
      clearFieldError(igiInput);

      if (REQUIRE_FIELDS) {
        if (!typeSel.value.trim()) {
          const m = `Stone #${n}: Please select a Stone Type.`;
          setFieldError(typeSel, m);
          errors.push(m);
        }
        if (!shapeSel.value.trim()) {
          const m = `Stone #${n}: Please select a Shape.`;
          setFieldError(shapeSel, m);
          errors.push(m);
        }
      }

      if (shapeSel.value === "Custom shape" && !customShape.value.trim()) {
        const m = `Stone #${n}: Please specify custom shape.`;
        setFieldError(customShape, m);
        errors.push(m);
      }
      const qtyVal = qtyInput.value.trim();
      if (qtyVal && (!/^\d+$/.test(qtyVal) || Number(qtyVal) < 1)) {
        const m = `Stone #${n}: Quantity must be a positive whole number.`;
        setFieldError(qtyInput, m);
        errors.push(m);
      }
      const caratVal = caratInput.value.trim();
      if (caratVal) {
        if (!/^\d+(?:\.\d+)?$/.test(caratVal) || parseFloat(caratVal) <= 0) {
          const m = `Stone #${n}: Carat Weight must be a valid positive number (e.g. 1.50).`;
          setFieldError(caratInput, m);
          errors.push(m);
        }
      }
      const igiVal = igiInput.value.trim();
      if (igiVal && !IGI_RE.test(igiVal)) {
        const m = `Stone #${n}: IGI Cert No. must be 3–40 alphanumeric/hyphen characters.`;
        setFieldError(igiInput, m);
        errors.push(m);
      }
    });

    return errors;
  }

  form.addEventListener("blur", (e) => {
    if (e.target && e.target.id) {
      validateSingleField(e.target);
    }
  }, true);

  form.addEventListener("keydown", (e) => {
    if (e.target && e.target.tagName === "INPUT" && e.target.type === "number") {
      if (["e", "E", "+", "-", "."].includes(e.key)) {
        e.preventDefault();
      }
    }
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    hideAlert();
    syncMetalOptionValue();
    syncSizeClosureValue();

    const validationErrors = validateAllFormFields();
    if (validationErrors.length) {
      showAlert("error", validationErrors.join("<br />"));
      const firstBad = form.querySelector(".input-invalid");
      if (firstBad) firstBad.focus();
      return;
    }

    const orderId = orderIdInput.value.trim();

    async function compressImageForVercel(file) {
      if (!file || !file.type || !file.type.startsWith("image/") || file.size <= 1.2 * 1024 * 1024) {
        return file;
      }
      return new Promise((resolve) => {
        const img = new Image();
        const url = URL.createObjectURL(file);
        img.onload = () => {
          URL.revokeObjectURL(url);
          const maxDim = 1800;
          let { width, height } = img;
          if (width > maxDim || height > maxDim) {
            const scale = Math.min(maxDim / width, maxDim / height);
            width = Math.round(width * scale);
            height = Math.round(height * scale);
          }
          const canvas = document.createElement("canvas");
          canvas.width = width;
          canvas.height = height;
          const ctx = canvas.getContext("2d");
          ctx.drawImage(img, 0, 0, width, height);
          canvas.toBlob(
            (blob) => {
              if (!blob || blob.size >= file.size) {
                resolve(file);
                return;
              }
              const baseName = file.name.replace(/\.[^.]+$/, "");
              resolve(new File([blob], `${baseName}.jpg`, { type: "image/jpeg" }));
            },
            "image/jpeg",
            0.84
          );
        };
        img.onerror = () => {
          URL.revokeObjectURL(url);
          resolve(file);
        };
        img.src = url;
      });
    }

    async function tryDirectDriveUpload(file, prefixedName, mediaType, targetOrderId) {
      const sessResp = await fetch("/api/drive-upload-session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          order_id: targetOrderId,
          filename: prefixedName,
          mime_type: file.type || "application/octet-stream"
        })
      });
      if (!sessResp.ok) {
        throw new Error("Drive session unavailable");
      }
      const sess = await sessResp.json();
      if (!sess.ok || !sess.upload_url) {
        throw new Error(sess.error || "Drive session invalid");
      }
      const putResp = await fetch(sess.upload_url, {
        method: "PUT",
        headers: { "Content-Type": file.type || "application/octet-stream" },
        body: file
      });
      if (!putResp.ok) {
        throw new Error(`Drive direct upload failed (${putResp.status})`);
      }
      const uploadedJson = await putResp.json();
      return {
        media_type: mediaType,
        filename: prefixedName,
        drive_file_id: uploadedJson.id,
        drive_view_link: `https://drive.google.com/file/d/${uploadedJson.id}/view`,
        drive_folder_id: sess.folder_id,
        drive_folder_link: sess.folder_link
      };
    }

    const formData = new FormData(form);
    formData.set("stone_details_json", JSON.stringify(collectStones()));

    submitBtn.disabled = true;
    submitBtn.textContent = "Saving & Generating PDF...";

    try {
      const effectiveOrderId = orderId || `PX${Date.now() % 10000000000}`;
      if (!orderId) {
        formData.set("order_id", effectiveOrderId);
      }

      const preuploadedMedia = [];
      const fallbackMain = [];
      const fallbackExtra = [];
      const fallbackVideos = [];

      const queue = [];
      if (selectedMainImage) {
        queue.push({ file: selectedMainImage, prefix: "main_01_", type: "image", bucket: fallbackMain });
      }
      selectedExtraImages.forEach((file, idx) => {
        const p = `extra_${String(idx + 1).padStart(2, "0")}_`;
        queue.push({ file, prefix: p, type: "image", bucket: fallbackExtra });
      });
      selectedVideos.forEach((file, idx) => {
        const p = `vid_${String(idx + 1).padStart(2, "0")}_`;
        queue.push({ file, prefix: p, type: "video", bucket: fallbackVideos });
      });

      let directEnabled = true;
      for (const item of queue) {
        const prefixedName = `${item.prefix}${item.file.name.replace(/[^a-zA-Z0-9._-]/g, "_")}`;
        if (directEnabled) {
          try {
            submitBtn.textContent = `Uploading ${item.file.name} to Drive...`;
            const uploaded = await tryDirectDriveUpload(item.file, prefixedName, item.type, effectiveOrderId);
            preuploadedMedia.push(uploaded);
            continue;
          } catch (_err) {
            directEnabled = false;
          }
        }
        const prepared = item.type === "image" ? await compressImageForVercel(item.file) : item.file;
        item.bucket.push(prepared);
      }

      if (preuploadedMedia.length) {
        formData.set("preuploaded_media_json", JSON.stringify(preuploadedMedia));
      }
      fallbackMain.forEach((f) => formData.append("main_image", f));
      fallbackExtra.forEach((f) => formData.append("extra_images", f));
      fallbackVideos.forEach((f) => formData.append("videos", f));

      submitBtn.textContent = "Saving & Generating PDF...";
      const resp = await fetch("/api/orders", {
        method: "POST",
        body: formData
      });
      const rawText = await resp.text();
      let data = null;
      try {
        data = JSON.parse(rawText);
      } catch (_parseErr) {
        if (resp.status === 413 || rawText.includes("Request Entity Too Large")) {
          showAlert("error", "Uploaded files exceed Vercel's 4.5 MB limit. Please reduce file size or retry with Google Drive connected.");
        } else {
          showAlert("error", `Server error (${resp.status}): ${rawText.slice(0, 180)}`);
        }
        return;
      }

      if (!resp.ok || !data.ok) {
        const msg = (data.errors || ["Failed to save order."]).join("<br />");
        showAlert("error", msg);
        return;
      }

      const warningsHtml =
        data.warnings && data.warnings.length
          ? `<div style="margin-top:6px;font-size:12.5px;">Note: ${data.warnings.join(" ")}</div>`
          : "";

      showAlert(
        "success",
        `Order <strong>${data.order_id}</strong> saved and both PDFs generated!
         ${warningsHtml}
         <div style="margin-top:10px;display:flex;gap:10px;flex-wrap:wrap;">
           <a href="${data.workpdf_url}" class="btn btn-primary">Download Work PDF</a>
           <a href="${data.ourpdf_url}" class="btn btn-outline">Download Our PDF</a>
           <a href="/orders" class="btn btn-outline">View Orders History</a>
           <button type="button" id="deleteSavedOrderBtn" class="btn btn-danger">Delete Stored Entry</button>
         </div>`
      );

      const deleteSavedBtn = document.getElementById("deleteSavedOrderBtn");
      if (deleteSavedBtn) {
        deleteSavedBtn.addEventListener("click", async () => {
          if (!window.confirm(`Delete stored order "${data.order_id}"?`)) return;
          const delResp = await fetch(`/api/orders/${encodeURIComponent(data.order_id)}`, {
            method: "DELETE"
          });
          if (delResp.ok) {
            showAlert("success", `Stored order <strong>${data.order_id}</strong> has been deleted.`);
            checkOrderIdAvailability(orderIdInput.value);
          } else {
            showAlert("error", `Failed to delete order "${data.order_id}".`);
          }
        });
      }
    } catch (err) {
      showAlert("error", `Network or server error while saving order: ${err.message}`);
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Save Order & Generate PDF";
    }
  });

  resetFormBtn.addEventListener("click", () => {
    form.reset();
    selectedMainImage = null;
    selectedExtraImages = [];
    selectedVideos = [];
    stonesContainer.innerHTML = "";
    clearAllFieldErrors();
    renderMainImagePreview();
    renderExtraImagePreviews();
    renderVideoList();
    updateStoneRowNumbers();
    syncMetalOptionValue();
    populateSizeClosureOptions();
    orderIdStatus.className = "hint";
    orderIdStatus.textContent = "Alphanumeric, max 15 characters.";
    hideAlert();
  });

  // Initialize defaults
  syncMetalOptionValue();
  populateSizeClosureOptions();
  addStoneRow();
})();
