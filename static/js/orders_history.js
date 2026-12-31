(function () {
  "use strict";

  const searchInput = document.getElementById("searchInput");
  const searchBtn = document.getElementById("searchBtn");
  const clearSearchBtn = document.getElementById("clearSearchBtn");
  const deleteSelectedBtn = document.getElementById("deleteSelectedBtn");
  const downloadSelectedWorkPdfBtn = document.getElementById("downloadSelectedWorkPdfBtn");
  const selectAllCheckbox = document.getElementById("selectAllOrders");
  const ordersAlert = document.getElementById("ordersAlert");
  const tbody = document.getElementById("ordersTableBody");
  const modal = document.getElementById("orderModal");
  const modalTitle = document.getElementById("modalTitle");
  const modalBody = document.getElementById("modalBody");
  const closeModalBtn = document.getElementById("closeModalBtn");
  const stoneSummaryCard = document.getElementById("stoneSummaryCard");
  const stoneSummaryBody = document.getElementById("stoneSummaryBody");
  const dateRangeFilter = document.getElementById("dateRangeFilter");
  const customDateRangeBox = document.getElementById("customDateRangeBox");
  const dateFromFilter = document.getElementById("dateFromFilter");
  const dateToFilter = document.getElementById("dateToFilter");
  const stoneTypeFilter = document.getElementById("stoneTypeFilter");
  const applyFiltersBtn = document.getElementById("applyFiltersBtn");
  const resetFiltersBtn = document.getElementById("resetFiltersBtn");

  function getSelectedOrderIds() {
    return Array.from(tbody.querySelectorAll(".order-select-cb:checked")).map((cb) => cb.value);
  }

  function syncBulkDeleteButton() {
    const selected = getSelectedOrderIds();
    const allCbs = tbody.querySelectorAll(".order-select-cb");
    if (deleteSelectedBtn) {
      deleteSelectedBtn.classList.toggle("hidden", selected.length === 0);
      deleteSelectedBtn.textContent = `Delete Selected (${selected.length})`;
    }
    if (downloadSelectedWorkPdfBtn) {
      downloadSelectedWorkPdfBtn.classList.toggle("hidden", selected.length === 0);
      downloadSelectedWorkPdfBtn.textContent = `Download Selected Work PDF (${selected.length})`;
    }
    if (selectAllCheckbox) {
      selectAllCheckbox.checked = allCbs.length > 0 && selected.length === allCbs.length;
    }
  }

  function showOrdersAlert(type, message) {
    if (!ordersAlert) return;
    ordersAlert.className = `alert alert-${type}`;
    ordersAlert.textContent = message;
    ordersAlert.classList.remove("hidden");
  }

  function escapeHtml(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function computeHistoryCadReminder(o) {
    if (String(o.cad_image_no || "").trim()) return null;
    let createdMs = NaN;
    if (o.created_at) {
      const normalized = String(o.created_at).replace(" ", "T");
      createdMs = Date.parse(normalized.endsWith("Z") ? normalized : `${normalized}Z`);
      if (Number.isNaN(createdMs)) createdMs = Date.parse(String(o.created_at));
    } else if (o.order_placing_date) {
      createdMs = Date.parse(`${o.order_placing_date}T00:00:00`);
    }
    if (Number.isNaN(createdMs)) return { text: "24h CAD Reminder", overdue: false };
    const remMs = createdMs + 24 * 60 * 60 * 1000 - Date.now();
    if (remMs <= 0) return { text: "24h CAD Overdue!", overdue: true };
    const hrs = Math.floor(remMs / 3600000);
    const mins = Math.floor((remMs % 3600000) / 60000);
    return { text: `24h CAD (${hrs}h ${mins}m left)`, overdue: false };
  }

  function renderCadCellHtml(o) {
    const cadVal = String(o.cad_image_no || "").trim();
    if (cadVal) {
      return `
        <div class="history-cad-wrap">
          <span class="cad-saved-pill">${escapeHtml(cadVal)}</span>
          <button type="button" class="btn btn-outline btn-xs history-cad-edit-btn" data-order-id="${escapeHtml(o.order_id)}" data-cad="${escapeHtml(cadVal)}">Edit</button>
        </div>
      `;
    }
    const rem = computeHistoryCadReminder(o);
    const remHtml = rem ? `<span class="cad-reminder-badge ${rem.overdue ? "overdue" : ""}">${escapeHtml(rem.text)}</span>` : "";
    return `
      <div class="history-cad-wrap">
        <input type="text" class="history-cad-input" placeholder="CAD No." value="" aria-label="CAD No for ${escapeHtml(o.order_id)}" />
        <button type="button" class="btn btn-primary btn-xs history-cad-save-btn" data-order-id="${escapeHtml(o.order_id)}">Save</button>
        ${remHtml}
      </div>
    `;
  }

  function renderTableRows(orders) {
    if (!orders.length) {
      tbody.innerHTML = `
        <tr>
          <td colspan="10" style="text-align:center;padding:28px;color:#6b7280;">
            No matching orders found.
          </td>
        </tr>`;
      syncBulkDeleteButton();
      return;
    }

    tbody.innerHTML = orders
      .map(
        (o) => `
      <tr data-order-id="${escapeHtml(o.order_id)}" data-created-at="${escapeHtml(o.created_at || "")}">
        <td>
          <input type="checkbox" class="order-select-cb" value="${escapeHtml(o.order_id)}" aria-label="Select ${escapeHtml(o.order_id)}" />
        </td>
        <td>
          ${
            o.main_image_url
              ? `<img class="history-main-thumb" src="${escapeHtml((o.main_image_url.startsWith("/uploads/") || o.main_image_url.startsWith("/api/drive-image/")) ? `${o.main_image_url}?thumb=120` : o.main_image_url)}" data-preview-url="${escapeHtml(o.main_image_url)}" data-order-id="${escapeHtml(o.order_id)}" alt="${escapeHtml(o.order_id)}" title="Click to preview main photo" loading="lazy" decoding="async" />`
              : `<div class="history-main-thumb-empty">No Photo</div>`
          }
        </td>
        <td>
          <span class="order-id-pill">${escapeHtml(o.order_id)}</span>
          ${o.last_edited_by ? `<div class="history-edit-audit">Edited by <strong>${escapeHtml(o.last_edited_by)}</strong>${o.last_edited_at ? `<br /><span>${escapeHtml(o.last_edited_at)}</span>` : ""}</div>` : ""}
        </td>
        <td>
          <strong>${escapeHtml(o.customer_name)}</strong><br />
          <span class="hint">${escapeHtml(o.mobile_number || "No mobile")}</span>
        </td>
        <td>
          <strong>${escapeHtml(o.product_sku)}</strong><br />
          <span class="hint">${escapeHtml(o.product_type)} (Qty: ${escapeHtml(o.quantity)})</span>
        </td>
        <td>
          ${escapeHtml(o.metal_option)} (${escapeHtml(o.metal_tone)})<br />
          <span class="hint">${escapeHtml(o.size_or_closure)}</span>
        </td>
        <td class="history-cad-cell">${renderCadCellHtml(o)}</td>
        <td>
          <div><span class="date-highlight-pill order-date-pill">Order: ${escapeHtml(o.order_placing_date || "—")}</span></div>
          <div><span class="date-highlight-pill dispatch-date-pill">Dispatch: ${escapeHtml(o.dispatch_date || "—")}</span></div>
        </td>
        <td>${o.image_count} img &bull; ${o.video_count} vid</td>
        <td>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            <button type="button" class="btn btn-outline view-order-btn" data-order-id="${escapeHtml(o.order_id)}">Details</button>
            <button type="button" class="btn btn-outline edit-order-row-btn" data-order-id="${escapeHtml(o.order_id)}">Edit</button>
            <a href="/orders/${encodeURIComponent(o.order_id)}/workpdf" class="btn btn-primary">Work PDF</a>
            <a href="/orders/${encodeURIComponent(o.order_id)}/ourpdf" class="btn btn-outline">Our PDF</a>
            <button type="button" class="btn btn-danger delete-order-btn" data-order-id="${escapeHtml(o.order_id)}">Delete</button>
          </div>
        </td>
      </tr>`
      )
      .join("");
    syncBulkDeleteButton();
    renderStoneSummaryRows(orders);
  }

  function renderStoneSummaryRows(orders) {
    if (!stoneSummaryBody) return;
    const selectedStoneType = (stoneTypeFilter ? stoneTypeFilter.value : "").trim().toLowerCase();
    const hasBothFilters = Boolean(
      (dateRangeFilter && dateRangeFilter.value) &&
      selectedStoneType
    );

    if (!hasBothFilters || !orders.length) {
      if (stoneSummaryCard) stoneSummaryCard.classList.add("hidden");
      stoneSummaryBody.innerHTML = "";
      return;
    }

    const rowsHtml = orders
      .map((o) => {
        const stones = o.stone_details || [];
        const centerStones = stones.filter(
          (s) =>
            (s.stone_category || "Center Stone") !== "Side Stone" &&
            String(s.stone_type || "").trim().toLowerCase() === selectedStoneType
        );
        if (!centerStones.length) return "";
        const sideStones = stones.filter((s) => s.stone_category === "Side Stone");

        const centerHtml = centerStones
          .map(
            (s) => `
          <div style="margin-bottom:3px;font-size:12.5px;">
            <strong>${escapeHtml(s.stone_type || "—")}</strong>:
            Size ${escapeHtml(s.size_mm || "—")} |
            Carat ${escapeHtml(s.carat_weight || "—")} |
            Qty ${escapeHtml(s.quantity || "—")} |
            Color ${escapeHtml(s.color || "—")} |
            Shape ${escapeHtml(s.shape || "—")}
          </div>`
          )
          .join("");

        const sideHtml = sideStones.length
          ? sideStones
              .map(
                (s) => `
              <div style="margin-bottom:3px;font-size:12.5px;">
                Carat ${escapeHtml(s.carat_weight || "—")} |
                Size ${escapeHtml(s.size_mm || "—")} |
                Color ${escapeHtml(s.color || "—")} |
                Qty ${escapeHtml(s.quantity || "—")} |
                Shape ${escapeHtml(s.shape || "—")}
              </div>`
              )
              .join("")
          : `<span class="hint">—</span>`;

        return `
          <tr>
            <td>
          <span class="order-id-pill">${escapeHtml(o.order_id)}</span>
          ${o.last_edited_by ? `<div class="history-edit-audit">Edited by <strong>${escapeHtml(o.last_edited_by)}</strong>${o.last_edited_at ? `<br /><span>${escapeHtml(o.last_edited_at)}</span>` : ""}</div>` : ""}
        </td>
            <td><strong>${escapeHtml(o.customer_name)}</strong></td>
            <td>${centerHtml}</td>
            <td>${sideHtml}</td>
          </tr>`;
      })
      .filter(Boolean)
      .join("");

    if (stoneSummaryCard) {
      stoneSummaryCard.classList.toggle("hidden", !rowsHtml);
    }
    stoneSummaryBody.innerHTML = rowsHtml;
  }

  function renderTableSkeletons(count = 5) {
    if (!tbody) return;
    let html = "";
    for (let i = 0; i < count; i += 1) {
      html += `
        <tr aria-hidden="true">
          <td><div class="skeleton-block" style="width:16px;height:16px;border-radius:4px;"></div></td>
          <td><div class="skeleton-block skeleton-thumb-sm"></div></td>
          <td><div class="skeleton-block skeleton-line" style="width:90px;"></div></td>
          <td><div class="skeleton-block skeleton-line" style="width:110px;margin-bottom:6px;"></div><div class="skeleton-block skeleton-line sm" style="width:75px;"></div></td>
          <td><div class="skeleton-block skeleton-line" style="width:85px;"></div></td>
          <td><div class="skeleton-block skeleton-line" style="width:75px;"></div></td>
          <td><div class="skeleton-block skeleton-line" style="width:95px;margin-bottom:6px;"></div><div class="skeleton-block skeleton-line sm" style="width:80px;"></div></td>
          <td><div class="skeleton-block skeleton-pill" style="width:48px;height:22px;"></div></td>
          <td><div style="display:flex;gap:6px;"><div class="skeleton-block skeleton-pill" style="width:52px;height:26px;"></div><div class="skeleton-block skeleton-pill" style="width:52px;height:26px;"></div></div></td>
        </tr>`;
    }
    tbody.innerHTML = html;
  }

  function renderModalSkeleton() {
    return `
      <div class="modal-skeleton-wrap" aria-hidden="true">
        <div class="skeleton-block skeleton-line lg" style="width:42%;"></div>
        <div class="modal-skeleton-grid">
          <div class="skeleton-block" style="height:44px;"></div>
          <div class="skeleton-block" style="height:44px;"></div>
          <div class="skeleton-block" style="height:44px;"></div>
          <div class="skeleton-block" style="height:44px;"></div>
        </div>
        <div class="skeleton-block" style="height:120px;"></div>
      </div>`;
  }

  async function runSearch(query) {
    if (stoneSummaryCard) {
      stoneSummaryCard.classList.add("hidden");
    }
    renderTableSkeletons(5);
    const params = new URLSearchParams();
    if (query) params.set("q", query);
    if (dateRangeFilter && dateRangeFilter.value) {
      params.set("date_range", dateRangeFilter.value);
      if (dateRangeFilter.value === "custom") {
        if (dateFromFilter && dateFromFilter.value) params.set("date_from", dateFromFilter.value);
        if (dateToFilter && dateToFilter.value) params.set("date_to", dateToFilter.value);
      }
    }
    if (stoneTypeFilter && stoneTypeFilter.value) {
      params.set("stone_type", stoneTypeFilter.value);
    }

    const resp = await fetch(`/api/orders?${params.toString()}`);
    const data = await resp.json();
    renderTableRows(data.orders || []);
  }

  if (dateRangeFilter) {
    dateRangeFilter.addEventListener("change", () => {
      if (stoneSummaryCard) {
        stoneSummaryCard.classList.add("hidden");
      }
      if (customDateRangeBox) {
        customDateRangeBox.classList.toggle("hidden", dateRangeFilter.value !== "custom");
      }
      if (dateRangeFilter.value !== "custom") {
        runSearch(searchInput.value.trim());
      }
    });
  }
  if (dateFromFilter) {
    dateFromFilter.addEventListener("change", () => {
      if (stoneSummaryCard) stoneSummaryCard.classList.add("hidden");
    });
  }
  if (dateToFilter) {
    dateToFilter.addEventListener("change", () => {
      if (stoneSummaryCard) stoneSummaryCard.classList.add("hidden");
    });
  }
  if (stoneTypeFilter) {
    stoneTypeFilter.addEventListener("change", () => runSearch(searchInput.value.trim()));
  }
  if (applyFiltersBtn) {
    applyFiltersBtn.addEventListener("click", () => runSearch(searchInput.value.trim()));
  }
  if (resetFiltersBtn) {
    resetFiltersBtn.addEventListener("click", () => {
      if (dateRangeFilter) dateRangeFilter.value = "";
      if (dateFromFilter) dateFromFilter.value = "";
      if (dateToFilter) dateToFilter.value = "";
      if (customDateRangeBox) customDateRangeBox.classList.add("hidden");
      if (stoneTypeFilter) stoneTypeFilter.value = "";
      searchInput.value = "";
      runSearch("");
    });
  }

  searchBtn.addEventListener("click", () => runSearch(searchInput.value.trim()));
  searchInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      runSearch(searchInput.value.trim());
    }
  });
  clearSearchBtn.addEventListener("click", () => {
    searchInput.value = "";
    runSearch("");
  });

  async function openOrderModal(orderId) {
    modalTitle.textContent = `Order ${orderId}`;
    modalBody.innerHTML = renderModalSkeleton();
    modal.classList.add("open");

    try {
      const resp = await fetch(`/api/orders/${encodeURIComponent(orderId)}`);
      if (!resp.ok) {
        modalBody.innerHTML = "<p>Unable to load order details.</p>";
        return;
      }
      const { order } = await resp.json();
      const item = order.item || {};
      const stones = item.stone_details || [];
      const media = order.media || [];

      const stonesHtml = stones.length
        ? `<table class="data-table" style="margin-top:8px;">
            <thead>
              <tr><th>Category</th><th>Type</th><th>Shape</th><th>Size (mm)</th><th>Carat</th><th>Color</th><th>Clarity</th><th>IGI Cert</th><th>Qty</th><th>Remark</th></tr>
            </thead>
            <tbody>
              ${stones
                .map(
                  (s) => `
                <tr>
                  <td>${escapeHtml(s.stone_category || "Center Stone")}</td>
                  <td>${escapeHtml(s.stone_type || "—")}</td>
                  <td>${escapeHtml(s.shape || "—")}</td>
                  <td>${escapeHtml(s.size_mm || "—")}</td>
                  <td>${escapeHtml(s.carat_weight || "—")}</td>
                  <td>${escapeHtml(s.color || "—")}</td>
                  <td>${escapeHtml(s.clarity || "—")}</td>
                  <td>${escapeHtml(s.igi_certificate || "—")}</td>
                  <td>${escapeHtml(s.quantity || "—")}</td>
                  <td>${escapeHtml(s.other_remark || "—")}</td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table>`
        : `<p class="hint">No stones logged.</p>`;

      const imageMedia = media.filter((m) => m.media_type === "image");
      const imagePreviewsHtml = imageMedia.length
        ? `<div class="preview-grid" style="margin:8px 0 12px;">
            ${imageMedia
              .map((m, idx) => {
                const fileName = (m.local_temp_path || "").split(/[\\/]/).pop() || `image_${idx + 1}.jpg`;
                const localUrl = `/uploads/${encodeURIComponent(order.order_id)}/${encodeURIComponent(fileName)}`;
                const targetUrl = m.drive_view_link || localUrl;
                return `
                  <a href="${escapeHtml(targetUrl)}" target="_blank" rel="noopener" class="preview-item" style="text-decoration:none;color:inherit;" title="${escapeHtml(fileName)}">
                    <img src="${escapeHtml(localUrl)}" alt="${escapeHtml(fileName)}" style="width:100%;height:110px;object-fit:contain;background:#f9fafb;border-radius:4px;" />
                    <div style="font-size:11px;color:#4b5563;text-align:center;margin-top:4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(fileName)}</div>
                  </a>`;
              })
              .join("")}
          </div>`
        : "";

      const mediaHtml = media.length
        ? `<ul style="padding-left:18px;margin:8px 0;">
            ${media
              .map((m) => {
                const fileName = (m.local_temp_path || "").split(/[\\/]/).pop() || m.media_type;
                const link = m.drive_view_link
                  ? `<a href="${escapeHtml(m.drive_view_link)}" target="_blank" rel="noopener">Open in Google Drive</a>`
                  : `<a href="/uploads/${encodeURIComponent(order.order_id)}/${encodeURIComponent(fileName)}" target="_blank" rel="noopener">Open Local File</a>`;
                return `<li><strong>${escapeHtml(m.media_type.toUpperCase())}</strong>: ${escapeHtml(fileName)} — ${link}</li>`;
              })
              .join("")}
          </ul>`
        : `<p class="hint">No media attached.</p>`;

      modalBody.innerHTML = `
        <div class="grid-2" style="margin-bottom:14px;">
          <div>
            <h3 style="margin:0 0 8px;color:#3F070C;font-size:14px;">Customer Info (Private Local Record)</h3>
            <p style="margin:4px 0;"><strong>Name:</strong> ${escapeHtml(order.customer_name)}</p>
            <p style="margin:4px 0;"><strong>Mobile:</strong> ${escapeHtml(order.mobile_number || "—")}</p>
            <p style="margin:4px 0;"><strong>Email:</strong> ${escapeHtml(order.email || "—")}</p>
            <p style="margin:4px 0;"><strong>Address:</strong> ${escapeHtml(order.living_address || "—")}</p>
            <p style="margin:4px 0;"><strong>Order Placing Date:</strong> ${escapeHtml(order.order_placing_date || "—")}</p>
            <p style="margin:4px 0;"><strong>Factory Receiving Date:</strong> ${escapeHtml(order.factory_receiving_date || "—")}</p>
            <p style="margin:4px 0;"><strong>Factory Name:</strong> ${escapeHtml(order.factory_name || "—")}</p>
            <p style="margin:4px 0;"><strong>Person Name:</strong> ${escapeHtml(order.person_name || "—")}</p>
            <p style="margin:4px 0;"><strong>Dispatch Date:</strong> ${escapeHtml(order.dispatch_date || "—")}</p>
          </div>
          <div>
            <h3 style="margin:0 0 8px;color:#3F070C;font-size:14px;">Product Specs</h3>
            <p style="margin:4px 0;"><strong>Type:</strong> ${escapeHtml(item.product_type)}</p>
            <p style="margin:4px 0;"><strong>SKU:</strong> ${escapeHtml(item.product_sku)} (Qty: ${escapeHtml(item.quantity)})</p>
            <p style="margin:4px 0;"><strong>Metal:</strong> ${escapeHtml(item.metal_option)} — ${escapeHtml(item.metal_tone)}</p>
            <p style="margin:4px 0;"><strong>Band / Prong / Basket Tone:</strong> ${escapeHtml(item.band_tone || "—")} / ${escapeHtml(item.prong_tone || "—")} / ${escapeHtml(item.basket_tone || "—")}</p>
            <p style="margin:4px 0;"><strong>CAD Image No.:</strong> ${escapeHtml(item.cad_image_no || "—")}</p>
            <p style="margin:4px 0;"><strong>Size / Closure:</strong> ${escapeHtml(item.size_or_closure)}</p>
            <p style="margin:4px 0;"><strong>Center Engraving:</strong> ${escapeHtml(item.engraving || "—")}</p>
            <p style="margin:4px 0;"><strong>Side Engraving:</strong> ${escapeHtml(item.side_engraving || "—")}</p>
            <p style="margin:4px 0;"><strong>Special Notes:</strong> ${escapeHtml(item.special_requirements || "—")}</p>
          </div>
        </div>
        <h3 style="margin:10px 0 4px;color:#3F070C;font-size:14px;">Stone Details</h3>
        ${stonesHtml}
        <h3 style="margin:14px 0 4px;color:#3F070C;font-size:14px;">Attached Media</h3>
        ${imagePreviewsHtml}
        ${mediaHtml}
        <div class="form-actions" style="margin-top:16px;">
          <button type="button" class="btn btn-outline modal-edit-order-btn" data-order-id="${escapeHtml(order.order_id)}">Edit Order</button>
          <button type="button" class="btn btn-danger modal-delete-order-btn" data-order-id="${escapeHtml(order.order_id)}">Delete Order</button>
          <a href="/orders/${encodeURIComponent(order.order_id)}/workpdf" class="btn btn-primary">Download Work PDF</a>
          <a href="/orders/${encodeURIComponent(order.order_id)}/ourpdf" class="btn btn-outline">Download Our PDF</a>
        </div>
      `;
      modalBody._currentOrder = order;
    } catch (_err) {
      modalBody.innerHTML = "<p>Error fetching order details.</p>";
    }
  }

  async function deleteOrderById(orderId) {
    if (!orderId) return;
    const confirmed = window.confirm(
      `Delete order "${orderId}" and all its stored details? This cannot be undone.`
    );
    if (!confirmed) return;

    try {
      const resp = await fetch(`/api/orders/${encodeURIComponent(orderId)}`, {
        method: "DELETE"
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        showOrdersAlert("error", data.error || `Failed to delete order "${orderId}".`);
        return;
      }
      modal.classList.remove("open");
      showOrdersAlert("success", `Order "${data.deleted_order_id}" has been deleted.`);
      await runSearch(searchInput.value.trim());
    } catch (err) {
      showOrdersAlert("error", `Error deleting order "${orderId}": ${err.message}`);
    }
  }

  async function openOrderEditorById(orderId) {
    modal.classList.add("open");
    modalTitle.textContent = `Edit Order ${orderId}`;
    modalBody.innerHTML = renderModalSkeleton();
    try {
      const resp = await fetch(`/api/orders/${encodeURIComponent(orderId)}`);
      const data = await resp.json();
      if (!resp.ok || !data.order) {
        modalBody.innerHTML = `<p>${escapeHtml(data.error || "Failed to load order.")}</p>`;
        return;
      }
      openEditOrderForm(data.order);
    } catch (_err) {
      modalBody.innerHTML = "<p>Error fetching order details.</p>";
    }
  }

  tbody.addEventListener("click", async (e) => {
    const thumbImg = e.target.closest(".history-main-thumb");
    if (thumbImg) {
      const previewUrl = thumbImg.dataset.previewUrl || thumbImg.src;
      const oid = thumbImg.dataset.orderId || "";
      if (modal && modalTitle && modalBody && previewUrl) {
        modalTitle.textContent = `Main Photo Preview — ${oid}`;
        modalBody.innerHTML = `
          <div style="text-align:center;">
            <img src="${escapeHtml(previewUrl)}" alt="${escapeHtml(oid)}"
              style="max-width:100%;max-height:70vh;object-fit:contain;border-radius:8px;border:1px solid #e5e7eb;" />
          </div>
        `;
        modal.classList.add("open");
      }
      return;
    }

    const cadEditBtn = e.target.closest(".history-cad-edit-btn");
    if (cadEditBtn) {
      const cell = cadEditBtn.closest(".history-cad-cell");
      const orderId = cadEditBtn.dataset.orderId;
      const prevCad = cadEditBtn.dataset.cad || "";
      if (cell) {
        cell.innerHTML = `
          <div class="history-cad-wrap">
            <input type="text" class="history-cad-input" placeholder="CAD No." value="${escapeHtml(prevCad)}" aria-label="CAD No for ${escapeHtml(orderId)}" />
            <button type="button" class="btn btn-primary btn-xs history-cad-save-btn" data-order-id="${escapeHtml(orderId)}">Save</button>
          </div>
        `;
        const inp = cell.querySelector(".history-cad-input");
        if (inp) inp.focus();
      }
      return;
    }

    const cadSaveBtn = e.target.closest(".history-cad-save-btn");
    if (cadSaveBtn) {
      const cell = cadSaveBtn.closest(".history-cad-cell");
      const row = cadSaveBtn.closest("tr");
      const orderId = cadSaveBtn.dataset.orderId;
      const inp = cell ? cell.querySelector(".history-cad-input") : null;
      const cadVal = inp ? inp.value.trim() : "";
      cadSaveBtn.disabled = true;
      try {
        const resp = await fetch(`/api/orders/${encodeURIComponent(orderId)}/shipping`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ cad_image_no: cadVal })
        });
        const data = await resp.json();
        if (!resp.ok || !data.success) {
          showOrdersAlert("error", data.error || "Failed to save CAD No.");
          cadSaveBtn.disabled = false;
          return;
        }
        const savedCad = (data.order && data.order.item && data.order.item.cad_image_no) || "";
        if (cell) {
          cell.innerHTML = renderCadCellHtml({
            order_id: orderId,
            cad_image_no: savedCad,
            created_at: row ? row.dataset.createdAt : ""
          });
        }
        if (row && data.order && data.order.last_edited_by) {
          const idCell = row.children[1];
          if (idCell) {
            let auditEl = idCell.querySelector(".history-edit-audit");
            if (!auditEl) {
              auditEl = document.createElement("div");
              auditEl.className = "history-edit-audit";
              idCell.appendChild(auditEl);
            }
            auditEl.innerHTML = `Edited by <strong>${escapeHtml(data.order.last_edited_by)}</strong>${data.order.last_edited_at ? `<br /><span>${escapeHtml(data.order.last_edited_at)}</span>` : ""}`;
          }
        }
        showOrdersAlert("success", `CAD No. updated for "${orderId}".`);
      } catch (_err) {
        showOrdersAlert("error", "Network error while saving CAD No.");
        cadSaveBtn.disabled = false;
      }
      return;
    }

    const viewBtn = e.target.closest(".view-order-btn");
    if (viewBtn) {
      openOrderModal(viewBtn.dataset.orderId);
      return;
    }
    const editRowBtn = e.target.closest(".edit-order-row-btn");
    if (editRowBtn) {
      openOrderEditorById(editRowBtn.dataset.orderId);
      return;
    }
    const delBtn = e.target.closest(".delete-order-btn");
    if (delBtn) {
      deleteOrderById(delBtn.dataset.orderId);
    }
  });

  tbody.addEventListener("change", (e) => {
    if (e.target.classList.contains("order-select-cb")) {
      syncBulkDeleteButton();
    }
  });

  if (selectAllCheckbox) {
    selectAllCheckbox.addEventListener("change", () => {
      const checked = selectAllCheckbox.checked;
      tbody.querySelectorAll(".order-select-cb").forEach((cb) => {
        cb.checked = checked;
      });
      syncBulkDeleteButton();
    });
  }

  if (downloadSelectedWorkPdfBtn) {
    downloadSelectedWorkPdfBtn.addEventListener("click", async () => {
      const ids = getSelectedOrderIds();
      if (!ids.length) return;
      const origText = downloadSelectedWorkPdfBtn.textContent;
      downloadSelectedWorkPdfBtn.disabled = true;
      downloadSelectedWorkPdfBtn.textContent = "Generating PDF...";
      try {
        const resp = await fetch("/api/orders/bulk-workpdf", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ order_ids: ids })
        });
        if (!resp.ok) {
          const errData = await resp.json().catch(() => ({}));
          showOrdersAlert("error", errData.error || "Failed to generate combined Work PDF.");
          return;
        }
        const blob = await resp.blob();
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = blobUrl;
        a.download = "selected_orders_workpdf.pdf";
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(blobUrl);
      } catch (err) {
        showOrdersAlert("error", `Error generating combined Work PDF: ${err.message}`);
      } finally {
        downloadSelectedWorkPdfBtn.disabled = false;
        downloadSelectedWorkPdfBtn.textContent = origText;
      }
    });
  }

  if (deleteSelectedBtn) {
    deleteSelectedBtn.addEventListener("click", async () => {
      const ids = getSelectedOrderIds();
      if (!ids.length) return;
      const confirmed = window.confirm(
        `Delete ${ids.length} selected stored order(s) and their local files? This cannot be undone.`
      );
      if (!confirmed) return;

      try {
        const resp = await fetch("/api/orders/bulk-delete", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ order_ids: ids })
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
          showOrdersAlert("error", data.error || "Failed to delete selected orders.");
          return;
        }
        showOrdersAlert("success", `Deleted ${data.count} stored order(s).`);
        await runSearch(searchInput.value.trim());
      } catch (err) {
        showOrdersAlert("error", `Error deleting selected orders: ${err.message}`);
      }
    });
  }

  function openEditOrderForm(order) {
    const item = order.item || {};
    const stones = item.stone_details || [];
    modalTitle.textContent = `Edit Order ${order.order_id}`;

    const renderEditStoneRow = (s, idx) => `
      <div class="stone-row" style="margin-bottom:10px;">
        <div class="stone-row-header">
          <span class="stone-row-title">Stone #${idx + 1}</span>
          <button type="button" class="btn btn-danger-ghost edit-remove-stone-btn">Remove</button>
        </div>
        <div class="stone-grid">
          <div class="field">
            <label>Position</label>
            <select class="edit-stone-category">
              <option value="Center Stone" ${(s.stone_category || "Center Stone") === "Center Stone" ? "selected" : ""}>Center Stone</option>
              <option value="Side Stone" ${s.stone_category === "Side Stone" ? "selected" : ""}>Side Stone</option>
            </select>
          </div>
          <div class="field"><label>Type</label><input type="text" class="edit-stone-type" value="${escapeHtml(s.stone_type || "")}" /></div>
          <div class="field"><label>Shape</label><input type="text" class="edit-stone-shape" value="${escapeHtml(s.shape || "")}" /></div>
          <div class="field"><label>Size (mm)</label><input type="text" class="edit-stone-size" value="${escapeHtml(s.size_mm || "")}" /></div>
          <div class="field"><label>Carat</label><input type="text" class="edit-stone-carat" value="${escapeHtml(s.carat_weight || "")}" /></div>
          <div class="field"><label>Color</label><input type="text" class="edit-stone-color" value="${escapeHtml(s.color || "")}" /></div>
          <div class="field"><label>Clarity</label><input type="text" class="edit-stone-clarity" value="${escapeHtml(s.clarity || "")}" /></div>
          <div class="field"><label>IGI Cert No.</label><input type="text" class="edit-stone-igi" value="${escapeHtml(s.igi_certificate || "")}" /></div>
          <div class="field"><label>Qty</label><input type="text" class="edit-stone-qty" value="${escapeHtml(s.quantity || "")}" /></div>
          <div class="field"><label>Other Remark</label><input type="text" class="edit-stone-remark" value="${escapeHtml(s.other_remark || "")}" /></div>
        </div>
      </div>`;

    modalBody.innerHTML = `
      <form id="editOrderForm">
        <div class="grid-3" style="margin-bottom:12px;">
          <div class="field"><label>Customer Name *</label><input type="text" id="edit_customer_name" value="${escapeHtml(order.customer_name)}" required /></div>
          <div class="field"><label>Mobile</label><input type="text" id="edit_mobile_number" value="${escapeHtml(order.mobile_number || "")}" /></div>
          <div class="field"><label>Email</label><input type="email" id="edit_email" value="${escapeHtml(order.email || "")}" /></div>
          <div class="field span-2"><label>Address</label><input type="text" id="edit_living_address" value="${escapeHtml(order.living_address || "")}" /></div>
          <div class="field"><label>Dispatch Date</label><input type="date" id="edit_dispatch_date" value="${escapeHtml(order.dispatch_date || "")}" /></div>
          <div class="field"><label>Order Placing Date</label><input type="date" id="edit_order_placing_date" value="${escapeHtml(order.order_placing_date || "")}" /></div>
          <div class="field"><label>Factory Receiving Date</label><input type="date" id="edit_factory_receiving_date" value="${escapeHtml(order.factory_receiving_date || "")}" /></div>
          <div class="field"><label>Factory Name</label><input type="text" id="edit_factory_name" maxlength="120" value="${escapeHtml(order.factory_name || "")}" placeholder="Enter factory name" /></div>
          <div class="field"><label>Person Name</label><input type="text" id="edit_person_name" maxlength="120" value="${escapeHtml(order.person_name || "")}" placeholder="Enter person name" /></div>
        </div>
        <div class="grid-3" style="margin-bottom:12px;">
          <div class="field"><label>Product Type *</label><input type="text" id="edit_product_type" value="${escapeHtml(item.product_type || "")}" required /></div>
          <div class="field"><label>Product SKU *</label><input type="text" id="edit_product_sku" value="${escapeHtml(item.product_sku || "")}" required /></div>
          <div class="field"><label>Quantity *</label><input type="number" min="1" id="edit_quantity" value="${escapeHtml(item.quantity || 1)}" required /></div>
          <div class="field"><label>Metal Option *</label><input type="text" id="edit_metal_option" value="${escapeHtml(item.metal_option || "")}" required /></div>
          <div class="field"><label>Metal Tone *</label><input type="text" id="edit_metal_tone" value="${escapeHtml(item.metal_tone || "")}" required /></div>
          <div class="field"><label>Band Tone</label><input type="text" id="edit_band_tone" value="${escapeHtml(item.band_tone || "")}" /></div>
          <div class="field"><label>Prong Tone</label><input type="text" id="edit_prong_tone" value="${escapeHtml(item.prong_tone || "")}" /></div>
          <div class="field"><label>Basket Tone</label><input type="text" id="edit_basket_tone" value="${escapeHtml(item.basket_tone || "")}" /></div>
          <div class="field"><label>CAD Image No.</label><input type="text" id="edit_cad_image_no" value="${escapeHtml(item.cad_image_no || "")}" /></div>
          <div class="field"><label>Size / Closure *</label><input type="text" id="edit_size_or_closure" value="${escapeHtml(item.size_or_closure || "")}" required /></div>
          <div class="field"><label>Center Engraving</label><input type="text" id="edit_engraving" value="${escapeHtml(item.engraving || "")}" /></div>
          <div class="field"><label>Side Engraving</label><input type="text" id="edit_side_engraving" value="${escapeHtml(item.side_engraving || "")}" /></div>
          <div class="field span-3"><label>Special Requirements</label><textarea id="edit_special_requirements" rows="2">${escapeHtml(item.special_requirements || "")}</textarea></div>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin:10px 0 6px;">
          <h3 style="margin:0;color:#3F070C;font-size:14px;">Stones</h3>
          <button type="button" id="editAddStoneBtn" class="btn btn-outline">+ Add Stone</button>
        </div>
        <div id="editStonesContainer">${stones.map((s, i) => renderEditStoneRow(s, i)).join("")}</div>
        <div style="margin:12px 0;">
          <h3 style="margin:0 0 6px;color:#3F070C;font-size:14px;">Images &amp; Videos</h3>
          ${
            (order.media || []).length
              ? `<div style="margin-bottom:8px;">
                  ${(order.media || [])
                    .map((m) => {
                      const fname = (m.local_temp_path || "").split(/[\\/]/).pop() || m.media_type;
                      return `
                        <label style="display:flex;align-items:center;gap:8px;margin-bottom:4px;font-size:13px;">
                          <input type="checkbox" class="edit-remove-media-cb" value="${m.id}" />
                          <span>Remove <strong>${escapeHtml(m.media_type.toUpperCase())}</strong>: ${escapeHtml(fname)}</span>
                        </label>`;
                    })
                    .join("")}
                </div>`
              : `<p class="hint" style="margin-bottom:8px;">No existing media attached.</p>`
          }
          <div class="grid-2">
            <div class="field">
              <label for="edit_images">Add Images (.jpg, .jpeg, .png, .webp)</label>
              <input type="file" id="edit_images" accept=".jpg,.jpeg,.png,.webp" multiple />
            </div>
            <div class="field">
              <label for="edit_videos">Add Videos (.mp4, .mov)</label>
              <input type="file" id="edit_videos" accept=".mp4,.mov" multiple />
            </div>
          </div>
        </div>
        <div class="form-actions" style="margin-top:14px;">
          <button type="button" id="cancelEditOrderBtn" class="btn btn-outline">Cancel</button>
          <button type="submit" class="btn btn-primary">Save Changes &amp; Update PDF</button>
        </div>
      </form>
    `;

    const editStonesContainer = document.getElementById("editStonesContainer");
    document.getElementById("editAddStoneBtn").addEventListener("click", () => {
      const idx = editStonesContainer.querySelectorAll(".stone-row").length;
      editStonesContainer.insertAdjacentHTML("beforeend", renderEditStoneRow({}, idx));
    });
    editStonesContainer.addEventListener("click", (ev) => {
      const rmBtn = ev.target.closest(".edit-remove-stone-btn");
      if (rmBtn) rmBtn.closest(".stone-row").remove();
    });
    document.getElementById("cancelEditOrderBtn").addEventListener("click", () => {
      openOrderModal(order.order_id);
    });
    document.getElementById("editOrderForm").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const editErrors = [];
      const cname = document.getElementById("edit_customer_name").value.trim();
      const mob = document.getElementById("edit_mobile_number").value.trim();
      const eml = document.getElementById("edit_email").value.trim();
      const qtyStr = document.getElementById("edit_quantity").value.trim();
      const sku = document.getElementById("edit_product_sku").value.trim();
      const ptype = document.getElementById("edit_product_type").value.trim();
      const mopt = document.getElementById("edit_metal_option").value.trim();
      const mtone = document.getElementById("edit_metal_tone").value.trim();
      const sizeVal = document.getElementById("edit_size_or_closure").value.trim();

      const fnameVal = document.getElementById("edit_factory_name").value.trim();
      const pnameVal = document.getElementById("edit_person_name").value.trim();
      if (fnameVal.length > 120) editErrors.push("Factory Name must be at most 120 characters.");
      if (pnameVal.length > 120) editErrors.push("Person Name must be at most 120 characters.");
      const reqFields = window.DOD_REQUIRE_FIELDS !== false;
      if (reqFields && (cname.length < 2 || cname.length > 120)) {
        editErrors.push("Customer Name must be 2–120 characters.");
      } else if (cname.length > 120) {
        editErrors.push("Customer Name must be at most 120 characters.");
      }
      if (mob && (!/^\+?[0-9\s\-()]{7,20}$/.test(mob) || mob.replace(/\D/g, "").length < 7)) {
        editErrors.push("Mobile Number must be a valid phone number.");
      }
      if (eml && !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(eml)) editErrors.push("Email must be valid.");
      if (reqFields && !ptype) editErrors.push("Product Type is required.");
      if (reqFields && !sku) editErrors.push("Product SKU is required.");
      if (qtyStr && (!/^\d+$/.test(qtyStr) || Number(qtyStr) < 1 || Number(qtyStr) > 10000)) {
        editErrors.push("Quantity must be between 1 and 10,000.");
      } else if (reqFields && !qtyStr) {
        editErrors.push("Quantity must be between 1 and 10,000.");
      }
      if (reqFields && !mopt) editErrors.push("Metal Option is required.");
      if (reqFields && !mtone) editErrors.push("Metal Tone is required.");
      if (reqFields && !sizeVal) editErrors.push("Size / Closure is required.");

      if (editErrors.length) {
        showOrdersAlert("error", editErrors.join(" "));
        return;
      }

      const updatedStones = Array.from(editStonesContainer.querySelectorAll(".stone-row")).map((r) => ({
        stone_category: r.querySelector(".edit-stone-category").value.trim(),
        stone_type: r.querySelector(".edit-stone-type").value.trim(),
        shape: r.querySelector(".edit-stone-shape").value.trim(),
        size_mm: r.querySelector(".edit-stone-size").value.trim(),
        carat_weight: r.querySelector(".edit-stone-carat").value.trim(),
        color: r.querySelector(".edit-stone-color").value.trim(),
        clarity: r.querySelector(".edit-stone-clarity").value.trim(),
        igi_certificate: r.querySelector(".edit-stone-igi").value.trim(),
        quantity: r.querySelector(".edit-stone-qty").value.trim(),
        other_remark: r.querySelector(".edit-stone-remark").value.trim()
      }));
      const removeMediaIds = Array.from(
        document.querySelectorAll(".edit-remove-media-cb:checked")
      ).map((cb) => Number(cb.value));

      const formData = new FormData();
      formData.append("customer_name", document.getElementById("edit_customer_name").value.trim());
      formData.append("mobile_number", document.getElementById("edit_mobile_number").value.trim());
      formData.append("email", document.getElementById("edit_email").value.trim());
      formData.append("living_address", document.getElementById("edit_living_address").value.trim());
      formData.append("dispatch_date", document.getElementById("edit_dispatch_date").value.trim());
      formData.append("order_placing_date", document.getElementById("edit_order_placing_date").value.trim());
      formData.append("factory_receiving_date", document.getElementById("edit_factory_receiving_date").value.trim());
      formData.append("factory_name", document.getElementById("edit_factory_name").value.trim());
      formData.append("person_name", document.getElementById("edit_person_name").value.trim());
      formData.append("product_type", document.getElementById("edit_product_type").value.trim());
      formData.append("product_sku", document.getElementById("edit_product_sku").value.trim());
      formData.append("quantity", String(Number(document.getElementById("edit_quantity").value || 1)));
      formData.append("metal_option", document.getElementById("edit_metal_option").value.trim());
      formData.append("metal_tone", document.getElementById("edit_metal_tone").value.trim());
      formData.append("band_tone", document.getElementById("edit_band_tone").value.trim());
      formData.append("prong_tone", document.getElementById("edit_prong_tone").value.trim());
      formData.append("basket_tone", document.getElementById("edit_basket_tone").value.trim());
      formData.append("cad_image_no", document.getElementById("edit_cad_image_no").value.trim());
      formData.append("size_or_closure", document.getElementById("edit_size_or_closure").value.trim());
      formData.append("engraving", document.getElementById("edit_engraving").value.trim());
      formData.append("side_engraving", document.getElementById("edit_side_engraving").value.trim());
      formData.append("special_requirements", document.getElementById("edit_special_requirements").value.trim());
      formData.append("stone_details_json", JSON.stringify(updatedStones));
      formData.append("remove_media_ids", JSON.stringify(removeMediaIds));

      const editImgInput = document.getElementById("edit_images");
      if (editImgInput && editImgInput.files) {
        Array.from(editImgInput.files).forEach((f) => formData.append("images", f));
      }
      const editVidInput = document.getElementById("edit_videos");
      if (editVidInput && editVidInput.files) {
        Array.from(editVidInput.files).forEach((f) => formData.append("videos", f));
      }

      const resp = await fetch(`/api/orders/${encodeURIComponent(order.order_id)}`, {
        method: "PUT",
        body: formData
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        showOrdersAlert("error", (data.errors || [data.error || "Failed to update order."]).join(" "));
        return;
      }
      showOrdersAlert("success", `Order "${order.order_id}" updated and PDF regenerated.`);
      await runSearch(searchInput.value.trim());
      await openOrderModal(order.order_id);
    });
  }

  modalBody.addEventListener("click", (e) => {
    const editBtn = e.target.closest(".modal-edit-order-btn");
    if (editBtn && modalBody._currentOrder) {
      openEditOrderForm(modalBody._currentOrder);
      return;
    }
    const delBtn = e.target.closest(".modal-delete-order-btn");
    if (delBtn) {
      deleteOrderById(delBtn.dataset.orderId);
    }
  });

  closeModalBtn.addEventListener("click", () => modal.classList.remove("open"));
  modal.addEventListener("click", (e) => {
    if (e.target === modal) {
      modal.classList.remove("open");
    }
  });
})();
