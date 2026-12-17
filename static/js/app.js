// CampusFlow – client-side UX helpers (sidebar, toasts, confirmation modal, table filter, loading state)
document.addEventListener("DOMContentLoaded", function () {
  // 1. Sidebar toggle (desktop collapse + mobile slide-over)
  var sidebarToggle = document.getElementById("cfSidebarToggle");
  var backdrop = document.getElementById("cfSidebarBackdrop");
  var STORAGE_KEY = "cf_sidebar_collapsed";

  if (window.innerWidth >= 992 && localStorage.getItem(STORAGE_KEY) === "1") {
    document.body.classList.add("cf-sidebar-collapsed");
  }

  if (sidebarToggle) {
    sidebarToggle.addEventListener("click", function () {
      if (window.innerWidth < 992) {
        document.body.classList.toggle("cf-sidebar-open");
      } else {
        document.body.classList.toggle("cf-sidebar-collapsed");
        localStorage.setItem(
          STORAGE_KEY,
          document.body.classList.contains("cf-sidebar-collapsed") ? "1" : "0"
        );
      }
    });
  }

  if (backdrop) {
    backdrop.addEventListener("click", function () {
      document.body.classList.remove("cf-sidebar-open");
    });
  }

  // 2. Initialize Bootstrap toasts for Django flash messages
  document.querySelectorAll(".cf-toast").forEach(function (toastEl) {
    if (window.bootstrap && bootstrap.Toast) {
      var toast = new bootstrap.Toast(toastEl, { delay: 5000 });
      toast.show();
    }
  });

  // Fallback auto-hide alerts
  document.querySelectorAll("[data-autohide]").forEach(function (el) {
    setTimeout(function () {
      el.classList.remove("show");
    }, 6000);
  });

  // 3. Copy-to-clipboard buttons
  document.querySelectorAll("[data-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var value = btn.getAttribute("data-copy");
      if (navigator.clipboard) {
        navigator.clipboard.writeText(value).then(function () {
          var original = btn.innerHTML;
          btn.innerHTML = '<i class="bi bi-check2"></i> Copied';
          setTimeout(function () {
            btn.innerHTML = original;
          }, 1500);
        });
      }
    });
  });

  // 4. Confirmation modal for forms with [data-confirm]
  var confirmModalEl = document.getElementById("cfConfirmModal");
  var confirmMsgEl = document.getElementById("cfConfirmMessage");
  var confirmBtnEl = document.getElementById("cfConfirmSubmit");
  var pendingForm = null;

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (form.dataset.confirmed === "1") {
        return;
      }
      var message = form.getAttribute("data-confirm");
      if (confirmModalEl && confirmMsgEl && confirmBtnEl && window.bootstrap) {
        e.preventDefault();
        pendingForm = form;
        confirmMsgEl.textContent = message;
        var modal = bootstrap.Modal.getOrCreateInstance(confirmModalEl);
        modal.show();
      } else if (!window.confirm(message)) {
        e.preventDefault();
      }
    });
  });

  if (confirmBtnEl) {
    confirmBtnEl.addEventListener("click", function () {
      if (pendingForm) {
        pendingForm.dataset.confirmed = "1";
        pendingForm.submit();
      }
    });
  }

  // 5. Client-side instant table/list search [data-filter-input="#targetTable"]
  document.querySelectorAll("[data-filter-input]").forEach(function (input) {
    var selector = input.getAttribute("data-filter-input");
    var target = document.querySelector(selector);
    if (!target) return;

    input.addEventListener("input", function () {
      var q = input.value.trim().toLowerCase();
      var rows = target.querySelectorAll("[data-filter-row]");
      var visible = 0;
      rows.forEach(function (row) {
        var text = row.textContent.toLowerCase();
        var match = !q || text.indexOf(q) !== -1;
        row.style.display = match ? "" : "none";
        if (match) visible += 1;
      });
      var emptyNotice = target.querySelector("[data-filter-empty]");
      if (emptyNotice) {
        emptyNotice.style.display = visible === 0 ? "" : "none";
      }
    });
  });

  // 6. Button loading state on submit [data-loading-form]
  document.querySelectorAll("form[data-loading-form]").forEach(function (form) {
    form.addEventListener("submit", function () {
      var submitBtn = form.querySelector('button[type="submit"]');
      if (submitBtn && !submitBtn.disabled) {
        var loadingText = submitBtn.getAttribute("data-loading-text") || "Saving...";
        submitBtn.dataset.originalHtml = submitBtn.innerHTML;
        submitBtn.innerHTML =
          '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>' +
          loadingText;
        submitBtn.disabled = true;
      }
    });
  });
});
