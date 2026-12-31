(() => {
  const shippingList = document.getElementById("shippingList");
  const shippingAlert = document.getElementById("shippingAlert");
  const searchInput = document.getElementById("shippingSearchInput");
  const statusFilterBar = document.getElementById("shippingStatusFilterBar");
  const clearStatusFilterBtn = document.getElementById("clearStatusFilterBtn");
  const refreshBtn = document.getElementById("shippingRefreshBtn");
  const waToggleBtn = document.getElementById("waReminderToggleBtn");
  const waPanel = document.getElementById("whatsappReminderPanel");
  const waDueBadge = document.getElementById("waDueCountBadge");
  const waProviderEl = document.getElementById("waProvider");
  const waApiUrlEl = document.getElementById("waApiUrl");
  const waGroupIdEl = document.getElementById("waGroupId");
  const waApiTokenEl = document.getElementById("waApiToken");
  const waDispatchHourEl = document.getElementById("waDispatchHour");
  const waSaveConfigBtn = document.getElementById("waSaveConfigBtn");
  const waRunNowBtn = document.getElementById("waRunNowBtn");
  const waTestBtn = document.getElementById("waTestBtn");
  const waReminderList = document.getElementById("waReminderList");

  if (!shippingList) return;

  let allOrders = [];
  const editingCadIds = new Set();

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showAlert(type, message) {
    if (!shippingAlert) return;
    shippingAlert.className = `alert alert-${type}`;
    shippingAlert.textContent = message;
    shippingAlert.classList.remove("hidden");
  }

  function hideAlert() {
    if (!shippingAlert) return;
    shippingAlert.classList.add("hidden");
    shippingAlert.textContent = "";
  }

  function computeDaysLeftBadge(dispatchDateStr) {
    if (!dispatchDateStr) {
      return { text: "No dispatch date", cls: "days-left-neutral" };
    }
    const parts = String(dispatchDateStr).split("-");
    if (parts.length !== 3) {
      return { text: dispatchDateStr, cls: "days-left-neutral" };
    }
    const target = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const diffDays = Math.round((target - today) / (1000 * 60 * 60 * 24));

    if (diffDays > 3) {
      return { text: `${diffDays} days left`, cls: "days-left-green" };
    }
    if (diffDays > 1) {
      return { text: `${diffDays} days left`, cls: "days-left-orange" };
    }
    if (diffDays === 1) {
      return { text: "1 day left", cls: "days-left-red" };
    }
    if (diffDays === 0) {
      return { text: "Dispatch today", cls: "days-left-red" };
    }
    const overdue = Math.abs(diffDays);
    return { text: `${overdue} day${overdue === 1 ? "" : "s"} overdue`, cls: "days-left-red" };
  }

  function computeCadReminder(order) {
    if (String(order.cad_image_no || "").trim()) {
      return null;
    }
    let createdMs = NaN;
    if (order.created_at) {
      const normalized = String(order.created_at).replace(" ", "T");
      createdMs = Date.parse(normalized.endsWith("Z") ? normalized : `${normalized}Z`);
      if (Number.isNaN(createdMs)) {
        createdMs = Date.parse(String(order.created_at));
      }
    } else if (order.order_placing_date) {
      createdMs = Date.parse(`${order.order_placing_date}T00:00:00`);
    }

    if (Number.isNaN(createdMs)) {
      return { text: "24h CAD Reminder", overdue: false };
    }

    const deadlineMs = createdMs + 24 * 60 * 60 * 1000;
    const remMs = deadlineMs - Date.now();
    if (remMs <= 0) {
      return { text: "24h CAD Overdue!", overdue: true };
    }
    const hrs = Math.floor(remMs / (60 * 60 * 1000));
    const mins = Math.floor((remMs % (60 * 60 * 1000)) / (60 * 1000));
    return { text: `24h CAD Reminder (${hrs}h ${mins}m left)`, overdue: false };
  }

  function copyToClipboard(text, btnEl) {
    const onDone = () => {
      const orig = btnEl.textContent;
      btnEl.textContent = "Copied!";
      setTimeout(() => {
        btnEl.textContent = orig;
      }, 1500);
    };

    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(onDone).catch(() => fallbackCopy(text, onDone));
    } else {
      fallbackCopy(text, onDone);
    }
  }

  function fallbackCopy(text, onDone) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand("copy");
      onDone();
    } catch (_err) {
      showAlert("error", "Unable to copy automatically. Please copy the link manually.");
    } finally {
      document.body.removeChild(ta);
    }
  }

  function normalizeStatusName(name) {
    const s = String(name || "").trim();
    return s === "Fake Shipping" ? "Fake Tracking" : s;
  }

  function getOrderStatuses(order) {
    if (Array.isArray(order.shipping_statuses) && order.shipping_statuses.length) {
      return order.shipping_statuses.map(normalizeStatusName);
    }
    if (order.shipping_status) {
      return String(order.shipping_status)
        .split(",")
        .map(normalizeStatusName)
        .filter(Boolean);
    }
    return [];
  }

  const STATUS_FLOW_ORDER = [
    "CAD",
    "Production",
    "Received from Production",
    "Shipped",
    "Delivered",
    "Review",
  ];

  function getLatestFlowStatus(selectedStatuses) {
    if (!selectedStatuses || !selectedStatuses.length) return "";
    let latest = "";
    STATUS_FLOW_ORDER.forEach((step) => {
      if (selectedStatuses.includes(step)) {
        latest = step;
      }
    });
    return latest;
  }

  function getStatusButtonColorClass(status) {
    if (status === "Shipped" || status === "Delivered" || status === "Review") {
      return "active-green";
    }
    if (status === "CAD" || status === "Production" || status === "Received from Production") {
      return "active-orange";
    }
    if (status === "Fake Tracking" || status === "Fake Shipping") {
      return "active-red";
    }
    return "active";
  }

  function getSelectedFilterStatuses() {
    if (!statusFilterBar) return [];
    return Array.from(statusFilterBar.querySelectorAll(".shipping-status-filter-cb:checked")).map(
      (cb) => cb.value
    );
  }

  function getCurrentDisplayStatuses(order) {
    const orderStatuses = getOrderStatuses(order);
    const latestStatus = getLatestFlowStatus(orderStatuses);
    const current = [];
    if (latestStatus) {
      current.push(latestStatus);
    }
    if (orderStatuses.includes("Fake Tracking")) {
      current.push("Fake Tracking");
    }
    return current.length ? current : ["Pending"];
  }

  function getFilteredOrders() {
    const q = (searchInput ? searchInput.value : "").trim().toLowerCase();
    const selectedFilters = getSelectedFilterStatuses();

    return allOrders.filter((o) => {
      const currentStatuses = getCurrentDisplayStatuses(o);
      if (selectedFilters.length) {
        const matchesAny = currentStatuses.some((st) => selectedFilters.includes(st));
        if (!matchesAny) return false;
      }
      if (q) {
        const oid = String(o.order_id || "").toLowerCase();
        const cname = String(o.customer_name || "").toLowerCase();
        if (!oid.includes(q) && !cname.includes(q)) return false;
      }
      return true;
    });
  }

  function renderCards() {
    const filtered = getFilteredOrders();
    if (!filtered.length) {
      shippingList.innerHTML = `<p class="hint">No orders match the current filter.</p>`;
      return;
    }

    shippingList.innerHTML = filtered
      .map((o) => {
        const selectedStatuses = getOrderStatuses(o);
        const hasStatus = (name) => selectedStatuses.includes(name);
        const btnCls = (name) => (hasStatus(name) ? getStatusButtonColorClass(name) : "");

        const latestStatus = getLatestFlowStatus(selectedStatuses);
        const hasFakeTracking = hasStatus("Fake Tracking");
        const topBadges = [];
        if (latestStatus) {
          topBadges.push(`<span class="shipping-status-badge">${escapeHtml(latestStatus)}</span>`);
        }
        if (hasFakeTracking) {
          topBadges.push(`<span class="shipping-status-badge fake-tracking">Fake Tracking</span>`);
        }
        const statusBadgesHtml = topBadges.length
          ? topBadges.join("")
          : `<span class="shipping-status-badge pending">Pending</span>`;

        const hasShipped = hasStatus("Shipped");
        const hasDelivered = hasStatus("Delivered");
        const hasReview = hasStatus("Review");
        const isCompletedFlow = hasShipped || hasDelivered || hasReview;

        let rightTopExtraHtml = "";
        if (isCompletedFlow) {
          if (hasShipped) {
            rightTopExtraHtml += `<span class="shipping-complete-badge">Complete</span>`;
          }
          if (hasDelivered) {
            rightTopExtraHtml += `<span class="shipping-ask-review-badge">Ask for Review</span>`;
          }
          if (hasReview) {
            rightTopExtraHtml += `<span class="shipping-thumbsup-badge" title="Reviewed">👍</span>`;
          }
        } else {
          const daysInfo = computeDaysLeftBadge(o.dispatch_date);
          rightTopExtraHtml = `<span class="days-left-badge ${daysInfo.cls}">${escapeHtml(daysInfo.text)}</span>`;
        }

        const thumbSrc = o.main_image_url && (o.main_image_url.startsWith("/uploads/") || o.main_image_url.startsWith("/api/drive-image/"))
          ? `${o.main_image_url}?thumb=150`
          : o.main_image_url;
        const thumbHtml = thumbSrc
          ? `<img class="shipping-thumb" src="${escapeHtml(thumbSrc)}" alt="${escapeHtml(o.order_id)}" loading="lazy" decoding="async" />`
          : `<div class="shipping-thumb-empty">No Photo</div>`;

        const driveLink = o.shipping_drive_folder_link || "";
        const cadValue = String(o.cad_image_no || "").trim();
        const isEditingCad = !cadValue || editingCadIds.has(o.order_id);
        const cadReminder = computeCadReminder(o);

        const cadFieldHtml = isEditingCad
          ? `
            <input type="text" class="shipping-cad-input" placeholder="Enter CAD No." value="${escapeHtml(cadValue)}" aria-label="CAD No for ${escapeHtml(o.order_id)}" />
            <button type="button" class="btn btn-primary btn-xs cad-save-btn">Save</button>
          `
          : `
            <span class="cad-saved-pill">CAD No: <strong style="margin-left:4px;">${escapeHtml(cadValue)}</strong></span>
            <button type="button" class="btn btn-outline btn-xs cad-edit-btn">Edit</button>
          `;

        const cadReminderHtml = cadReminder
          ? `<span class="cad-reminder-badge ${cadReminder.overdue ? "overdue" : ""}">${escapeHtml(cadReminder.text)}</span>`
          : "";

        const editAuditHtml = o.last_edited_by
          ? `<div class="shipping-edit-audit">Edited by <strong>${escapeHtml(o.last_edited_by)}</strong>${o.last_edited_at ? ` &bull; ${escapeHtml(o.last_edited_at)}` : ""}</div>`
          : "";

        return `
          <div class="shipping-order-card" data-order-id="${escapeHtml(o.order_id)}">
            <div class="shipping-left-col">
              <div class="shipping-left">
                ${thumbHtml}
              <div class="shipping-info-col">
                <div class="shipping-meta-row">
                  <span class="shipping-meta-item"><strong>Order No:</strong> <span class="order-id-pill">${escapeHtml(o.order_id)}</span></span>
                  <span class="shipping-meta-item"><strong>Customer:</strong> ${escapeHtml(o.customer_name)}</span>
                  <span class="date-highlight-pill order-date-pill">Order Date: ${escapeHtml(o.order_placing_date || "—")}</span>
                  <span class="date-highlight-pill dispatch-date-pill">Dispatch Date: ${escapeHtml(o.dispatch_date || "—")}</span>
                </div>

                <div class="shipping-cad-row">
                  ${cadFieldHtml}
                  <button type="button" class="ship-status-btn cad-set-btn ${btnCls("CAD")}" data-status="CAD">CAD</button>
                  ${cadReminderHtml}
                </div>

                <div class="shipping-actions-row">
                  <button type="button" class="ship-status-btn ${btnCls("Production")}" data-status="Production">Production</button>
                  <button type="button" class="ship-status-btn ${btnCls("Received from Production")}" data-status="Received from Production">Received from Production</button>
                  <span class="shipping-ship-pair">
                    <button type="button" class="ship-status-btn ${btnCls("Shipped")}" data-status="Shipped">Shipped</button>
                    <button type="button" class="ship-status-btn ${btnCls("Fake Tracking")}" data-status="Fake Tracking">Fake Tracking</button>
                  </span>
                  <button type="button" class="ship-status-btn ${btnCls("Delivered")}" data-status="Delivered">Delivered</button>
                  <button type="button" class="ship-status-btn ${btnCls("Review")}" data-status="Review">Review</button>
                </div>
              </div>
              </div>
              ${editAuditHtml}
            </div>

            <div class="shipping-right">
              <div class="shipping-right-top">
                <div class="shipping-status-badges">${statusBadgesHtml}</div>
                ${rightTopExtraHtml}
              </div>

              <div class="shipping-right-bottom">
                <div class="shipping-upload-controls">
                  <input type="file" multiple accept="image/*" class="shipping-photo-input" aria-label="Add product photos for ${escapeHtml(o.order_id)}" />
                  <button type="button" class="btn btn-primary btn-xs shipping-upload-btn">Upload to Drive</button>
                </div>
                <div class="shipping-progress-wrap hidden">
                  <div class="shipping-progress-track">
                    <div class="shipping-progress-fill"></div>
                  </div>
                  <span class="shipping-progress-pct">0%</span>
                </div>
                <div class="shipping-drive-link-box ${driveLink ? "" : "hidden"}">
                  <a href="${escapeHtml(driveLink)}" target="_blank" rel="noopener">${escapeHtml(driveLink)}</a>
                  <button type="button" class="btn btn-outline btn-xs shipping-copy-link-btn">Copy</button>
                </div>
              </div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  async function updateOrderShipping(orderId, payload) {
    hideAlert();
    try {
      const resp = await fetch(`/api/orders/${encodeURIComponent(orderId)}/shipping`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (!resp.ok) {
        showAlert("error", data.error || "Failed to update shipping status.");
        return;
      }
      const idx = allOrders.findIndex((o) => o.order_id === orderId);
      if (idx !== -1 && data.order) {
        allOrders[idx].shipping_status = data.order.shipping_status;
        allOrders[idx].last_edited_by = data.order.last_edited_by;
        allOrders[idx].last_edited_at = data.order.last_edited_at;
        if (Array.isArray(data.order.shipping_statuses)) {
          allOrders[idx].shipping_statuses = data.order.shipping_statuses;
        } else {
          allOrders[idx].shipping_statuses = getOrderStatuses(data.order);
        }
        if (data.order.item) {
          allOrders[idx].cad_image_no = data.order.item.cad_image_no;
        }
      }
      renderCards();
    } catch (_err) {
      showAlert("error", "Network error while updating shipping status.");
    }
  }

  function uploadPhotosWithProgress(cardEl, orderId) {
    hideAlert();
    const fileInput = cardEl.querySelector(".shipping-photo-input");
    const uploadBtn = cardEl.querySelector(".shipping-upload-btn");
    const progressWrap = cardEl.querySelector(".shipping-progress-wrap");
    const progressFill = cardEl.querySelector(".shipping-progress-fill");
    const progressPct = cardEl.querySelector(".shipping-progress-pct");
    const linkBox = cardEl.querySelector(".shipping-drive-link-box");
    const linkAnchor = linkBox.querySelector("a");

    const files = fileInput && fileInput.files ? Array.from(fileInput.files) : [];
    if (!files.length) {
      showAlert("error", "Please choose one or more product photos to upload.");
      return;
    }

    const formData = new FormData();
    files.forEach((f) => formData.append("photos", f));

    progressWrap.classList.remove("hidden");
    progressFill.style.width = "0%";
    progressPct.textContent = "0%";
    uploadBtn.disabled = true;

    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/orders/${encodeURIComponent(orderId)}/shipping-photos`, true);

    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable) {
        const pct = Math.min(95, Math.round((evt.loaded / evt.total) * 95));
        progressFill.style.width = `${pct}%`;
        progressPct.textContent = `${pct}%`;
      }
    };

    xhr.onload = () => {
      uploadBtn.disabled = false;
      let data = {};
      try {
        data = JSON.parse(xhr.responseText || "{}");
      } catch (_e) {
        data = {};
      }
      if (xhr.status >= 200 && xhr.status < 300 && data.success) {
        progressFill.style.width = "100%";
        progressPct.textContent = "100%";
        const driveUrl = data.drive_folder_link || "";
        if (driveUrl) {
          linkAnchor.href = driveUrl;
          linkAnchor.textContent = driveUrl;
          linkBox.classList.remove("hidden");
          const idx = allOrders.findIndex((o) => o.order_id === orderId);
          if (idx !== -1) {
            allOrders[idx].shipping_drive_folder_link = driveUrl;
            if (data.order) {
              allOrders[idx].last_edited_by = data.order.last_edited_by;
              allOrders[idx].last_edited_at = data.order.last_edited_at;
            }
            renderCards();
          }
        }
        fileInput.value = "";
        showAlert("success", `Uploaded ${files.length} photo(s) to Google Drive for ${orderId}.`);
      } else {
        showAlert("error", data.error || "Failed to upload photos to Google Drive.");
      }
    };

    xhr.onerror = () => {
      uploadBtn.disabled = false;
      showAlert("error", "Network error while uploading photos to Google Drive.");
    };

    xhr.send(formData);
  }

  function renderShippingSkeletons(count = 4) {
    if (!shippingList) return;
    let html = "";
    for (let i = 0; i < count; i += 1) {
      html += `
        <div class="shipping-card shipping-skeleton-card" aria-hidden="true">
          <div class="shipping-skeleton-top">
            <div class="shipping-skeleton-left">
              <div class="skeleton-block skeleton-thumb-md"></div>
              <div class="shipping-skeleton-meta">
                <div class="skeleton-block skeleton-line lg" style="width: 55%;"></div>
                <div class="skeleton-block skeleton-line" style="width: 75%;"></div>
                <div class="skeleton-block skeleton-line sm" style="width: 48%;"></div>
              </div>
            </div>
            <div class="skeleton-block skeleton-pill" style="width: 96px;"></div>
          </div>
          <div class="shipping-skeleton-actions">
            <div class="skeleton-block skeleton-pill" style="width: 72px;"></div>
            <div class="skeleton-block skeleton-pill" style="width: 94px;"></div>
            <div class="skeleton-block skeleton-pill" style="width: 112px;"></div>
            <div class="skeleton-block skeleton-pill" style="width: 82px;"></div>
            <div class="skeleton-block skeleton-pill" style="width: 88px;"></div>
          </div>
        </div>`;
    }
    shippingList.innerHTML = html;
  }

  async function loadOrders() {
    hideAlert();
    renderShippingSkeletons(4);
    try {
      const resp = await fetch("/api/orders");
      const data = await resp.json();
      if (!resp.ok) {
        showAlert("error", data.error || "Failed to load orders.");
        return;
      }
      allOrders = data.orders || [];
      renderCards();
    } catch (_err) {
      showAlert("error", "Unable to load orders.");
    }
  }

  shippingList.addEventListener("click", (evt) => {
    const card = evt.target.closest(".shipping-order-card");
    if (!card) return;
    const orderId = card.dataset.orderId;

    if (evt.target.closest(".cad-edit-btn")) {
      editingCadIds.add(orderId);
      renderCards();
      return;
    }

    if (evt.target.closest(".cad-save-btn")) {
      const cadInput = card.querySelector(".shipping-cad-input");
      const cadVal = cadInput ? cadInput.value.trim() : "";
      editingCadIds.delete(orderId);
      const existingOrder = allOrders.find((o) => o.order_id === orderId);
      const currentStatuses = existingOrder ? getOrderStatuses(existingOrder) : [];
      const payload = { cad_image_no: cadVal };
      if (!currentStatuses.length) {
        payload.shipping_statuses = ["CAD"];
        payload.shipping_status = "CAD";
      }
      updateOrderShipping(orderId, payload);
      return;
    }

    const statusBtn = evt.target.closest(".ship-status-btn");
    if (statusBtn) {
      const targetStatus = statusBtn.dataset.status;
      const existingOrder = allOrders.find((o) => o.order_id === orderId);
      const currentStatuses = existingOrder ? getOrderStatuses(existingOrder) : [];
      const isAlreadySelected = currentStatuses.includes(targetStatus);
      const nextStatuses = isAlreadySelected
        ? currentStatuses.filter((st) => st !== targetStatus)
        : [...currentStatuses, targetStatus];

      const payload = {
        shipping_statuses: nextStatuses,
        shipping_status: nextStatuses.join(", "),
      };
      if (targetStatus === "CAD" && !isAlreadySelected) {
        const cadInput = card.querySelector(".shipping-cad-input");
        if (cadInput) {
          payload.cad_image_no = cadInput.value.trim();
        }
        editingCadIds.delete(orderId);
      }
      updateOrderShipping(orderId, payload);
      return;
    }

    if (evt.target.closest(".shipping-upload-btn")) {
      uploadPhotosWithProgress(card, orderId);
      return;
    }

    const copyBtn = evt.target.closest(".shipping-copy-link-btn");
    if (copyBtn) {
      const anchor = card.querySelector(".shipping-drive-link-box a");
      if (anchor && anchor.href) {
        copyToClipboard(anchor.href, copyBtn);
      }
    }
  });

  if (searchInput) {
    searchInput.addEventListener("input", renderCards);
  }
  if (statusFilterBar) {
    statusFilterBar.addEventListener("change", (evt) => {
      const cb = evt.target.closest(".shipping-status-filter-cb");
      if (cb) {
        const chip = cb.closest(".status-filter-chip");
        if (chip) chip.classList.toggle("checked", cb.checked);
        renderCards();
      }
    });
  }
  if (clearStatusFilterBtn) {
    clearStatusFilterBtn.addEventListener("click", () => {
      if (searchInput) searchInput.value = "";
      if (statusFilterBar) {
        statusFilterBar.querySelectorAll(".shipping-status-filter-cb").forEach((cb) => {
          cb.checked = false;
          const chip = cb.closest(".status-filter-chip");
          if (chip) chip.classList.remove("checked");
        });
      }
      renderCards();
    });
  }
  if (refreshBtn) {
    refreshBtn.addEventListener("click", loadOrders);
  }

  function renderReminderItems(due, logs) {
    if (waDueBadge) {
      waDueBadge.textContent = String((due || []).length);
    }
    if (!waReminderList) return;
    const combined = [...(due || []), ...(logs || [])].slice(0, 20);
    if (!combined.length) {
      waReminderList.innerHTML = `<span class="hint">No due or sent reminders yet.</span>`;
      return;
    }
    waReminderList.innerHTML = combined
      .map((item) => {
        const statusLabel = item.status === "sent"
          ? `Sent (${item.timestamp || item.sent_at || ""})`
          : item.status === "failed"
            ? `Failed: ${item.detail || ""}`
            : "Due (Not sent yet)";
        const waBtn = item.wa_link
          ? `<a href="${escapeHtml(item.wa_link)}" target="_blank" rel="noopener" class="btn btn-outline btn-xs">Open WhatsApp</a>`
          : "";
        return `
          <div class="wa-reminder-item">
            <div>
              <strong>${escapeHtml(item.store_name)}</strong> &bull;
              <span>${escapeHtml(item.order_id)}</span> (${escapeHtml(item.customer_name)}) &mdash;
              <strong>${escapeHtml(item.issue)}</strong>
            </div>
            <div style="display:flex;gap:6px;align-items:center;">
              <span class="hint">${escapeHtml(statusLabel)}</span>
              ${waBtn}
            </div>
          </div>
        `;
      })
      .join("");
  }

  async function loadWhatsAppReminders() {
    if (!waReminderList) return;
    try {
      const resp = await fetch("/api/whatsapp-reminders/config");
      const data = await resp.json();
      if (!resp.ok) return;
      const cfg = data.config || {};
      if (waProviderEl) waProviderEl.value = cfg.provider || "webhook";
      if (waApiUrlEl) waApiUrlEl.value = cfg.api_url || "";
      if (waGroupIdEl) waGroupIdEl.value = cfg.group_id || "";
      if (waApiTokenEl) waApiTokenEl.value = cfg.api_token || "";
      if (waDispatchHourEl) waDispatchHourEl.value = String(cfg.dispatch_hour ?? 17);
      renderReminderItems(data.due || [], data.logs || []);
    } catch (_e) {
      // ignore background load errors
    }
  }

  if (waToggleBtn && waPanel) {
    waToggleBtn.addEventListener("click", () => {
      waPanel.classList.toggle("hidden");
    });
  }

  if (waSaveConfigBtn) {
    waSaveConfigBtn.addEventListener("click", async () => {
      hideAlert();
      const resp = await fetch("/api/whatsapp-reminders/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider: waProviderEl ? waProviderEl.value : "webhook",
          api_url: waApiUrlEl ? waApiUrlEl.value.trim() : "",
          group_id: waGroupIdEl ? waGroupIdEl.value.trim() : "",
          api_token: waApiTokenEl ? waApiTokenEl.value.trim() : "",
          dispatch_hour: waDispatchHourEl ? Number(waDispatchHourEl.value || 17) : 17,
        }),
      });
      if (resp.ok) {
        showAlert("success", "WhatsApp reminder settings saved.");
        loadWhatsAppReminders();
      } else {
        showAlert("error", "Failed to save WhatsApp reminder settings.");
      }
    });
  }

  if (waRunNowBtn) {
    waRunNowBtn.addEventListener("click", async () => {
      hideAlert();
      const resp = await fetch("/api/whatsapp-reminders/run", { method: "POST" });
      const data = await resp.json();
      if (resp.ok) {
        renderReminderItems(data.due || [], data.logs || []);
        const sentCount = (data.sent || []).length;
        const dueCount = (data.due || []).length;
        showAlert(
          "success",
          sentCount
            ? `Sent ${sentCount} WhatsApp reminder(s).`
            : dueCount
              ? `${dueCount} reminder(s) due. Configure API/Webhook URL above to auto-send, or click Open WhatsApp.`
              : "No reminders due right now."
        );
      }
    });
  }

  if (waTestBtn) {
    waTestBtn.addEventListener("click", async () => {
      hideAlert();
      const resp = await fetch("/api/whatsapp-reminders/test", { method: "POST" });
      const data = await resp.json();
      if (data.success) {
        showAlert("success", `Test WhatsApp message sent (${data.detail}).`);
      } else if (data.wa_link) {
        window.open(data.wa_link, "_blank", "noopener");
        showAlert("success", `Opened WhatsApp link (${data.detail}).`);
      } else {
        showAlert("error", data.detail || "Failed to send test message.");
      }
    });
  }

  loadOrders();
  loadWhatsAppReminders();
})();
