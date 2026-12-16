(function () {
  "use strict";

  // Mobile sidebar
  var sidebar = document.getElementById("sidebar");
  var backdrop = document.getElementById("sidebarBackdrop");
  var toggle = document.getElementById("sidebarToggle");
  function setSidebar(open) {
    if (!sidebar) return;
    sidebar.classList.toggle("open", open);
    if (backdrop) backdrop.classList.toggle("show", open);
  }
  if (toggle) toggle.addEventListener("click", function () { setSidebar(!sidebar.classList.contains("open")); });
  if (backdrop) backdrop.addEventListener("click", function () { setSidebar(false); });

  // Show / hide password
  document.querySelectorAll("[data-toggle-password]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var input = document.getElementById(btn.getAttribute("data-toggle-password"));
      if (!input) return;
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.querySelector("i").className = show ? "bi bi-eye-slash" : "bi bi-eye";
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
    });
  });

  // Generic Bootstrap validation for auth & quick-test forms
  document.querySelectorAll("form.needs-validation").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      var pw = form.querySelector("#password");
      var cpw = form.querySelector("#confirm_password");
      if (pw && cpw) {
        cpw.setCustomValidity(pw.value !== cpw.value ? "Passwords do not match" : "");
      }
      if (!form.checkValidity()) {
        e.preventDefault();
        form.querySelectorAll(":invalid").forEach(function (el) { el.classList.add("is-invalid"); });
        var first = form.querySelector(":invalid");
        if (first) first.focus();
        return;
      }
      var btn = form.querySelector("button[type=submit][data-loading-text]");
      if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>' + btn.getAttribute("data-loading-text");
      }
    });
    form.querySelectorAll("input,textarea,select").forEach(function (el) {
      el.addEventListener("input", function () {
        if (el.id === "password") {
          var cpw = form.querySelector("#confirm_password");
          if (cpw) cpw.setCustomValidity(el.value !== cpw.value ? "Passwords do not match" : "");
        }
        if (el.id === "confirm_password") {
          var pw = form.querySelector("#password");
          if (pw) el.setCustomValidity(pw.value !== el.value ? "Passwords do not match" : "");
        }
        if (el.checkValidity()) el.classList.remove("is-invalid");
      });
    });
  });

  function getCsrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  function newBatchToken() {
    if (window.crypto && window.crypto.randomUUID) {
      return window.crypto.randomUUID();
    }
    return "batch-" + Date.now() + "-" + Math.random().toString(36).slice(2, 10);
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  // ---------- Submit Bug Report Workspace (Manual Batch + File Upload + Neon Analysis) ----------
  var workspace = document.getElementById("submissionWorkspace");
  var analysisPanel = document.getElementById("analysisPanel");

  if (workspace && analysisPanel) {
    var alertHost = document.getElementById("submitAlertHost");
    var pendingBox = document.getElementById("analysisPendingState");
    var completeBox = document.getElementById("analysisCompleteState");
    var errorBox = document.getElementById("analysisErrorState");
    var statusText = document.getElementById("analysisStatusText");
    var errText = document.getElementById("analysisErrorText");

    var tabManualBtn = document.getElementById("tabManualBtn");
    var tabUploadBtn = document.getElementById("tabUploadBtn");
    var manualPane = document.getElementById("manualMethodPane");
    var uploadPane = document.getElementById("uploadMethodPane");

    var manualForm = document.getElementById("manualEntryForm");
    var titleEl = document.getElementById("title");
    var descEl = document.getElementById("description");
    var platformEl = document.getElementById("platform");
    var stepsEl = document.getElementById("steps");
    var expectedEl = document.getElementById("expected");
    var actualEl = document.getElementById("actual");
    var additionalEl = document.getElementById("additional");

    var addToBatchBtn = document.getElementById("addToBatchBtn");
    var analyseManualBtn = document.getElementById("analyseManualBtn");
    var clearQueueBtn = document.getElementById("clearQueueBtn");
    var queueWrap = document.getElementById("manualQueueWrap");
    var queueBody = document.getElementById("manualQueueBody");
    var queueCount = document.getElementById("manualQueueCount");
    var queueSummary = document.getElementById("manualQueueSummary");

    var fileInput = document.getElementById("bugFileInput");
    var chooseFileBtn = document.getElementById("chooseFileBtn");
    var dropzone = document.getElementById("uploadDropzone");
    var selectedFileLabel = document.getElementById("selectedFileLabel");
    var uploadMappingSection = document.getElementById("uploadMappingSection");
    var uploadRowSummary = document.getElementById("uploadRowSummary");
    var titleColSelect = document.getElementById("titleColSelect");
    var descColSelect = document.getElementById("descColSelect");
    var uploadPreviewHead = document.getElementById("uploadPreviewHead");
    var uploadPreviewBody = document.getElementById("uploadPreviewBody");
    var analyseUploadBtn = document.getElementById("analyseUploadBtn");
    var uploadMappingNote = document.getElementById("uploadMappingNote");
    var detectedColumns = document.getElementById("detectedColumns");
    var uploadValidSummary = document.getElementById("uploadValidSummary");
    var uploadInfo = null; // last preview response (columns, column_info, preview rows)

    var manualQueue = [];
    var manualToken = newBatchToken();
    var uploadToken = newBatchToken();
    var selectedFile = null;
    var isAnalysing = false;

    function showAlert(msg) {
      if (!alertHost) return;
      alertHost.hidden = false;
      alertHost.innerHTML =
        '<div class="alert alert-danger alert-dismissible fade show soft-alert" role="alert">' +
        '<i class="bi bi-exclamation-octagon-fill me-2"></i>' +
        escapeHtml(msg) +
        '<button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button></div>';
    }

    function clearAlert() {
      if (!alertHost) return;
      alertHost.hidden = true;
      alertHost.innerHTML = "";
    }

    // Method tabs
    function switchTab(mode) {
      clearAlert();
      var isManual = mode === "manual";
      tabManualBtn.classList.toggle("active", isManual);
      tabUploadBtn.classList.toggle("active", !isManual);
      manualPane.hidden = !isManual;
      uploadPane.hidden = isManual;
    }
    if (tabManualBtn) tabManualBtn.addEventListener("click", function () { switchTab("manual"); });
    if (tabUploadBtn) tabUploadBtn.addEventListener("click", function () { switchTab("upload"); });

    // Read and validate manual form entry
    function readManualInputs() {
      return {
        title: (titleEl.value || "").trim(),
        description: (descEl.value || "").trim(),
        platform: platformEl.value || "Web (any browser)",
        steps: (stepsEl.value || "").trim(),
        expected: (expectedEl.value || "").trim(),
        actual: (actualEl.value || "").trim(),
        additional: (additionalEl.value || "").trim()
      };
    }

    function validateManualItem(item) {
      var valid = true;
      if (item.title.length < 5 || item.title.length > 150) {
        titleEl.classList.add("is-invalid");
        valid = false;
      } else {
        titleEl.classList.remove("is-invalid");
      }
      if (item.description.length < 10 || item.description.length > 5000) {
        descEl.classList.add("is-invalid");
        valid = false;
      } else {
        descEl.classList.remove("is-invalid");
      }
      if (!valid) {
        if (titleEl.classList.contains("is-invalid")) titleEl.focus();
        else descEl.focus();
      }
      return valid;
    }

    function clearManualInputs() {
      titleEl.value = "";
      descEl.value = "";
      stepsEl.value = "";
      expectedEl.value = "";
      actualEl.value = "";
      additionalEl.value = "";
      titleEl.classList.remove("is-invalid");
      descEl.classList.remove("is-invalid");
    }

    function renderManualQueue() {
      var n = manualQueue.length;
      queueCount.textContent = n;
      queueWrap.hidden = n === 0;
      queueSummary.textContent = n === 0
        ? "Ready for single or batch analysis"
        : n + (n === 1 ? " report queued for analysis" : " reports queued for analysis");

      queueBody.innerHTML = "";
      manualQueue.forEach(function (item, idx) {
        var tr = document.createElement("tr");
        tr.innerHTML =
          '<td class="text-muted fw-semibold">' + (idx + 1) + '</td>' +
          '<td class="fw-medium">' + escapeHtml(item.title) + '</td>' +
          '<td class="bug-desc-cell">' + escapeHtml(item.description) + '</td>' +
          '<td>' + escapeHtml(item.platform) + '</td>' +
          '<td class="text-end"><button type="button" class="btn btn-outline-soft btn-sm text-danger" data-remove-idx="' + idx + '" aria-label="Remove report"><i class="bi bi-trash"></i></button></td>';
        queueBody.appendChild(tr);
      });

      queueBody.querySelectorAll("[data-remove-idx]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          var idx = parseInt(btn.getAttribute("data-remove-idx"), 10);
          manualQueue.splice(idx, 1);
          manualToken = newBatchToken();
          renderManualQueue();
        });
      });
    }

    if (titleEl) titleEl.addEventListener("input", function () {
      if (titleEl.value.trim().length >= 5) titleEl.classList.remove("is-invalid");
    });
    if (descEl) descEl.addEventListener("input", function () {
      if (descEl.value.trim().length >= 10) descEl.classList.remove("is-invalid");
    });

    if (addToBatchBtn) {
      addToBatchBtn.addEventListener("click", function () {
        clearAlert();
        var item = readManualInputs();
        if (!validateManualItem(item)) return;
        manualQueue.push(item);
        manualToken = newBatchToken();
        renderManualQueue();
        clearManualInputs();
        titleEl.focus();
      });
    }

    if (clearQueueBtn) {
      clearQueueBtn.addEventListener("click", function () {
        manualQueue = [];
        manualToken = newBatchToken();
        renderManualQueue();
      });
    }

    // Shared Neon Analysis Runner (animation runs strictly while fetch is active)
    function runAnalysisRequest(requestFn, onSuccessReset) {
      if (isAnalysing) return;
      isAnalysing = true;
      clearAlert();

      if (analyseManualBtn) analyseManualBtn.disabled = true;
      if (analyseUploadBtn) analyseUploadBtn.disabled = true;

      var stages = [
        "Analysing bug reports...",
        "Detecting severity...",
        "Classifying bug reports..."
      ];
      var stageIdx = 0;

      analysisPanel.classList.remove("is-complete", "is-error");
      analysisPanel.classList.add("is-analysing");
      pendingBox.hidden = false;
      completeBox.hidden = true;
      errorBox.hidden = true;
      statusText.textContent = stages[0];
      workspace.hidden = true;
      analysisPanel.hidden = false;

      var ticker = window.setInterval(function () {
        stageIdx = (stageIdx + 1) % stages.length;
        statusText.textContent = stages[stageIdx];
      }, 650);

      function finishAnimation() {
        window.clearInterval(ticker);
        analysisPanel.classList.remove("is-analysing");
        isAnalysing = false;
        if (analyseManualBtn) analyseManualBtn.disabled = false;
        updateUploadState();
      }

      requestFn()
        .then(function (resp) {
          return resp.json().then(function (data) {
            return { ok: resp.ok, data: data };
          });
        })
        .then(function (res) {
          finishAnimation();
          if (!res.ok || !res.data || !res.data.ok) {
            throw new Error((res.data && res.data.message) || "Analysis failed.");
          }
          var d = res.data;
          analysisPanel.classList.add("is-complete");
          pendingBox.hidden = true;
          completeBox.hidden = false;
          document.getElementById("resTotalCount").textContent = d.total_reports;
          document.getElementById("resCriticalCount").textContent = d.critical_count;
          document.getElementById("resMajorCount").textContent = d.major_count;
          document.getElementById("resMinorCount").textContent = d.minor_count;
          var summary =
            d.total_reports + (d.total_reports === 1 ? " bug report was" : " bug reports were") +
            " analysed and saved under your latest session.";
          if (d.skipped_rows) {
            summary += " " + d.skipped_rows + (d.skipped_rows === 1 ? " row was" : " rows were") +
              " skipped because it had no usable bug report text.";
          }
          document.getElementById("analysisSummaryText").textContent = summary;
          document.getElementById("analysisUidText").textContent =
            "Analysis ID: " + d.analysis_uid + " · Method: " + d.submission_method;
          if (onSuccessReset) onSuccessReset();
        })
        .catch(function (err) {
          finishAnimation();
          analysisPanel.classList.add("is-error");
          pendingBox.hidden = true;
          completeBox.hidden = true;
          errorBox.hidden = false;
          errText.textContent = err && err.message ? err.message : "Unexpected error during analysis.";
        });
    }

    if (analyseManualBtn) {
      analyseManualBtn.addEventListener("click", function () {
        clearAlert();
        var currentItem = readManualInputs();
        var hasDraftText = currentItem.title.length > 0 || currentItem.description.length > 0;
        var batch = manualQueue.slice();

        if (batch.length === 0) {
          if (!validateManualItem(currentItem)) return;
          batch.push(currentItem);
        } else if (hasDraftText) {
          if (!validateManualItem(currentItem)) return;
          batch.push(currentItem);
          manualQueue.push(currentItem);
          renderManualQueue();
          clearManualInputs();
        }

        var tokenForRun = manualToken;
        runAnalysisRequest(
          function () {
            return fetch("/bugs/analyse-manual", {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-Requested-With": "XMLHttpRequest",
                "X-CSRFToken": getCsrfToken()
              },
              body: JSON.stringify({ request_token: tokenForRun, reports: batch })
            });
          },
          function () {
            manualQueue = [];
            manualToken = newBatchToken();
            clearManualInputs();
            renderManualQueue();
          }
        );
      });
    }

    // File Upload: flexible column mapping, validation and preview
    function resetUpload(message) {
      selectedFile = null;
      uploadInfo = null;
      uploadMappingSection.hidden = true;
      selectedFileLabel.textContent = message || "No file selected";
      if (fileInput) fileInput.value = "";
      updateUploadState();
    }

    function currentMapping() {
      return { title: titleColSelect.value, text: descColSelect.value };
    }

    // Enables "Analyse Reports" only when a file is loaded and the mapping is valid
    function updateUploadState() {
      if (!analyseUploadBtn) return;
      var ok = false;
      var message = "";
      var tone = "";
      if (selectedFile && uploadInfo) {
        var m = currentMapping();
        var info = m.text ? uploadInfo.column_info[m.text] : null;
        if (!m.text) {
          message = "Choose the column that contains the bug description (or the complete report text).";
          tone = "warn";
        } else if (m.title && m.title === m.text) {
          message = "Bug Title and Bug Description must be different columns. Set Bug Title to “None” to use one column as the whole report.";
          tone = "warn";
        } else if (!info || info.valid_count === 0) {
          message = "The selected text column has no usable bug report text. Choose another column.";
          tone = "warn";
        } else {
          ok = true;
          var skipped = uploadInfo.total_rows - info.valid_count;
          message = info.valid_count + " valid bug report" + (info.valid_count === 1 ? "" : "s") +
            " out of " + uploadInfo.total_rows + " row" + (uploadInfo.total_rows === 1 ? "" : "s") + ".";
          if (skipped > 0) message += " " + skipped + " row" + (skipped === 1 ? "" : "s") + " with empty or non-text values will be skipped.";
          if (!m.title) message += " No title column: each report’s own text is shown as its title.";
          tone = "ok";
        }
        if (uploadValidSummary) {
          uploadValidSummary.className = "valid-summary " + tone;
          uploadValidSummary.textContent = message;
        }
        renderSelectedPreview();
      }
      analyseUploadBtn.disabled = !ok || isAnalysing;
    }

    function renderSelectedPreview() {
      if (!uploadInfo) return;
      var m = currentMapping();
      var rows = uploadInfo.preview_rows.map(function (row) {
        var text = m.text ? String(row[m.text] || "") : "";
        var title = m.title ? String(row[m.title] || "") : "";
        if (text.length > 160) text = text.slice(0, 157) + "...";
        var titleCell = title
          ? escapeHtml(title.length > 80 ? title.slice(0, 77) + "..." : title)
          : '<span class="text-muted fst-italic">none (report text is used)</span>';
        var textCell = text ? escapeHtml(text) : '<span class="text-muted fst-italic">empty</span>';
        return '<tr><td class="small fw-medium">' + titleCell + '</td><td class="small bug-desc-cell">' + textCell + "</td></tr>";
      });
      uploadPreviewBody.innerHTML = rows.join("");
    }

    function fillSelect(select, columns, selected, allowNone) {
      select.innerHTML = "";
      var first = document.createElement("option");
      first.value = "";
      first.textContent = allowNone ? "None (no separate title)" : "Choose column…";
      select.appendChild(first);
      columns.forEach(function (col) {
        var opt = document.createElement("option");
        opt.value = col;
        opt.textContent = col;
        if (col === selected) opt.selected = true;
        select.appendChild(opt);
      });
    }

    function handleFileSelection(file) {
      clearAlert();
      if (!file) return;
      var lower = file.name.toLowerCase();
      if (!/\.(xlsx|xls|csv)$/.test(lower)) {
        showAlert("Unsupported file format. Please choose an .xlsx, .xls, or .csv file.");
        return;
      }
      if (file.size === 0) {
        showAlert("The selected file is empty.");
        return;
      }
      var maxMb = parseInt(fileInput.getAttribute("data-max-mb"), 10) || 50;
      if (file.size > maxMb * 1024 * 1024) {
        showAlert("File size exceeds the " + maxMb + " MB limit.");
        return;
      }

      selectedFile = file;
      uploadInfo = null;
      uploadToken = newBatchToken();
      selectedFileLabel.textContent = "Reading " + file.name + "...";
      uploadMappingSection.hidden = true;
      updateUploadState();

      var fd = new FormData();
      fd.append("file", file);

      fetch("/bugs/upload/preview", {
        method: "POST",
        headers: {
          "Accept": "application/json",
          "X-Requested-With": "XMLHttpRequest",
          "X-CSRFToken": getCsrfToken()
        },
        body: fd
      })
        .then(function (resp) {
          return resp.json().then(function (data) { return { ok: resp.ok, data: data }; });
        })
        .then(function (res) {
          if (!res.ok || !res.data || !res.data.ok) {
            resetUpload();
            showAlert((res.data && res.data.message) || "Could not read the uploaded file.");
            return;
          }

          var d = res.data;
          uploadInfo = d;
          selectedFileLabel.textContent = d.filename + " (" + d.total_rows + " rows detected)";
          uploadRowSummary.textContent = "Review the detected columns, change them if needed, then analyse.";
          detectedColumns.textContent = d.columns.join(", ");

          if (d.mapping_note) {
            uploadMappingNote.hidden = false;
            uploadMappingNote.querySelector("span").textContent = d.mapping_note;
          } else {
            uploadMappingNote.hidden = true;
          }

          fillSelect(titleColSelect, d.columns, d.suggested_title, true);
          fillSelect(descColSelect, d.columns, d.suggested_description, false);
          uploadMappingSection.hidden = false;
          updateUploadState();
        })
        .catch(function () {
          resetUpload();
          showAlert("Failed to preview the uploaded file. Please try again.");
        });
    }

    if (titleColSelect) titleColSelect.addEventListener("change", function () { uploadToken = newBatchToken(); updateUploadState(); });
    if (descColSelect) descColSelect.addEventListener("change", function () { uploadToken = newBatchToken(); updateUploadState(); });

    if (chooseFileBtn && fileInput) {
      chooseFileBtn.addEventListener("click", function () { fileInput.click(); });
      fileInput.addEventListener("change", function () {
        if (fileInput.files && fileInput.files[0]) handleFileSelection(fileInput.files[0]);
      });
    }
    if (dropzone) {
      dropzone.addEventListener("dragover", function (e) {
        e.preventDefault();
        dropzone.classList.add("dragover");
      });
      dropzone.addEventListener("dragleave", function () {
        dropzone.classList.remove("dragover");
      });
      dropzone.addEventListener("drop", function (e) {
        e.preventDefault();
        dropzone.classList.remove("dragover");
        if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
          handleFileSelection(e.dataTransfer.files[0]);
        }
      });
    }

    if (analyseUploadBtn) {
      analyseUploadBtn.addEventListener("click", function () {
        clearAlert();
        if (!selectedFile) {
          showAlert("Please select an Excel or CSV file first.");
          return;
        }
        var titleCol = titleColSelect.value;
        var descCol = descColSelect.value;
        if (!descCol) {
          showAlert("Select the column that contains the bug description (or the complete report text).");
          return;
        }
        if (titleCol && titleCol === descCol) {
          showAlert("Bug Title and Bug Description must be different columns. Set Bug Title to “None” to use one column as the whole report.");
          return;
        }

        var fd = new FormData();
        fd.append("file", selectedFile);
        fd.append("title_col", titleCol);
        fd.append("description_col", descCol);
        fd.append("request_token", uploadToken);

        runAnalysisRequest(
          function () {
            return fetch("/bugs/upload/analyse", {
              method: "POST",
              headers: {
                "Accept": "application/json",
                "X-Requested-With": "XMLHttpRequest",
                "X-CSRFToken": getCsrfToken()
              },
              body: fd
            });
          },
          function () {
            uploadToken = newBatchToken();
            resetUpload();
          }
        );
      });
    }

    var submitAnotherBtn = document.getElementById("submitAnotherBtn");
    if (submitAnotherBtn) {
      submitAnotherBtn.addEventListener("click", function () {
        analysisPanel.hidden = true;
        workspace.hidden = false;
      });
    }

    var backToFormBtn = document.getElementById("backToFormBtn");
    if (backToFormBtn) {
      backToFormBtn.addEventListener("click", function () {
        analysisPanel.hidden = true;
        workspace.hidden = false;
      });
    }
  }

  // ---------- Report explorer: severity tabs, search, compact cards ----------
  var explorer = document.getElementById("reportExplorer");
  if (explorer) {
    var pageSize = parseInt(explorer.getAttribute("data-page-size"), 10) || 10;
    var tabs = Array.prototype.slice.call(explorer.querySelectorAll("[data-sev-tab]"));
    var panes = Array.prototype.slice.call(explorer.querySelectorAll("[data-sev-pane]"));
    var searchBox = document.getElementById("reportSearch");
    var activeCategory = explorer.getAttribute("data-default-tab") || "Critical";
    var visibleLimit = {};   // per-category number of cards currently allowed to show

    function activePane() {
      return explorer.querySelector('[data-sev-pane="' + activeCategory + '"]');
    }

    // Search matches the Bug ID (exact number, with or without "#") or any part of the title
    function cardMatches(card, query) {
      if (!query) return true;
      var q = query.trim().toLowerCase();
      if (!q) return true;
      var idQuery = q.charAt(0) === "#" ? q.slice(1) : q;
      if (/^\d+$/.test(idQuery) && card.getAttribute("data-bug-id") === idQuery) return true;
      return (card.getAttribute("data-bug-title") || "").indexOf(q) !== -1;
    }

    function renderPane() {
      var pane = activePane();
      if (!pane) return;
      var cards = Array.prototype.slice.call(pane.querySelectorAll(".bug-card"));
      if (!cards.length) return; // category has its own empty state
      var query = searchBox ? searchBox.value : "";
      var limit = visibleLimit[activeCategory] || pageSize;
      var matches = 0, shown = 0;
      cards.forEach(function (card) {
        var isMatch = cardMatches(card, query);
        if (isMatch) matches += 1;
        var show = isMatch && matches <= limit;
        card.hidden = !show;
        if (show) shown += 1;
      });
      var noMatch = pane.querySelector("[data-no-match]");
      var moreBtn = pane.querySelector("[data-show-more]");
      var showing = pane.querySelector("[data-showing]");
      if (noMatch) noMatch.hidden = matches !== 0;
      if (showing) {
        showing.textContent = matches === 0 ? "" :
          "Showing " + shown + " of " + matches + (query.trim() ? " matching" : "") + " report" + (matches === 1 ? "" : "s");
      }
      if (moreBtn) {
        var remaining = matches - shown;
        moreBtn.hidden = remaining <= 0;
        moreBtn.textContent = "Show " + Math.min(pageSize, remaining) + " more";
      }
    }

    function selectCategory(cat) {
      activeCategory = cat;
      tabs.forEach(function (t) {
        var on = t.getAttribute("data-sev-tab") === cat;
        t.classList.toggle("active", on);
        t.setAttribute("aria-selected", on ? "true" : "false");
      });
      panes.forEach(function (p) { p.hidden = p.getAttribute("data-sev-pane") !== cat; });
      renderPane();
    }

    tabs.forEach(function (t) {
      t.addEventListener("click", function () { selectCategory(t.getAttribute("data-sev-tab")); });
    });
    if (searchBox) {
      searchBox.addEventListener("input", function () {
        visibleLimit[activeCategory] = pageSize;
        renderPane();
      });
    }
    explorer.addEventListener("click", function (e) {
      var toggle = e.target.closest(".bug-toggle");
      if (toggle) {
        var card = toggle.closest(".bug-card");
        var full = card.querySelector(".bug-full");
        var preview = card.querySelector(".bug-preview");
        var open = full.hidden; // currently collapsed -> expand
        full.hidden = !open;
        preview.hidden = open;
        card.classList.toggle("expanded", open);
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
        toggle.querySelector(".toggle-label").textContent = open ? "Hide details" : "View details";
        return;
      }
      if (e.target.closest("[data-show-more]")) {
        visibleLimit[activeCategory] = (visibleLimit[activeCategory] || pageSize) + pageSize;
        renderPane();
        return;
      }
      if (e.target.closest("[data-clear-search]")) {
        if (searchBox) { searchBox.value = ""; searchBox.focus(); }
        visibleLimit[activeCategory] = pageSize;
        renderPane();
      }
    });
    selectCategory(activeCategory);
  }

  // ---------- Delete confirmation modal (Bug Reports pages) ----------
  var deleteModalEl = document.getElementById("deleteReportModal");
  if (deleteModalEl) {
    var deleteForm = document.getElementById("deleteReportForm");
    var deleteName = document.getElementById("deleteReportName");
    document.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-delete-url]");
      if (!btn) return;
      deleteForm.setAttribute("action", btn.getAttribute("data-delete-url"));
      deleteName.textContent = btn.getAttribute("data-delete-title") || "this report";
      if (window.bootstrap && window.bootstrap.Modal) {
        window.bootstrap.Modal.getOrCreateInstance(deleteModalEl).show();
      }
    });
  }

  // ---------- Mark-as-resolved dialog ----------
  var resolveModalEl = document.getElementById("resolveModal");
  if (resolveModalEl) {
    document.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-resolve-url]");
      if (!btn) return;
      document.getElementById("resolveForm").setAttribute("action", btn.getAttribute("data-resolve-url"));
      document.getElementById("resolveName").textContent = btn.getAttribute("data-resolve-title") || "";
      document.getElementById("resolveNext").value = window.location.pathname + window.location.search;
      document.getElementById("resolveNotes").value = "";
      if (window.bootstrap && window.bootstrap.Modal) {
        window.bootstrap.Modal.getOrCreateInstance(resolveModalEl).show();
      }
    });
  }

  // Quick character counter on Severity Prediction optional standalone check
  var ta = document.getElementById("quickDescription");
  var counter = document.getElementById("charCount");
  if (ta && counter) {
    ta.addEventListener("input", function () { counter.textContent = ta.value.length; });
    counter.textContent = ta.value.length;
  }
})();
