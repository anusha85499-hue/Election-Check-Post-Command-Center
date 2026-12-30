/* Shared behaviour: sidebar, password toggle, demo login, confirm dialog, loading state */
(function () {
  "use strict";

  // ---- responsive sidebar ----
  var sidebar = document.getElementById("sidebar");
  var backdrop = document.querySelector(".sidebar-backdrop");
  function openSidebar() {
    if (!sidebar) return;
    sidebar.classList.add("open");
    if (backdrop) backdrop.classList.add("show");
  }
  function closeSidebar() {
    if (!sidebar) return;
    sidebar.classList.remove("open");
    if (backdrop) backdrop.classList.remove("show");
  }
  document.querySelectorAll("[data-sidebar-open]").forEach(function (btn) {
    btn.addEventListener("click", openSidebar);
  });
  document.querySelectorAll("[data-sidebar-close]").forEach(function (btn) {
    btn.addEventListener("click", closeSidebar);
  });

  // ---- dark / light theme ----
  function isDark() {
    return document.documentElement.getAttribute("data-theme") !== "light";
  }

  function syncThemeButtons() {
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      var dark = isDark();
      btn.innerHTML = '<i class="bi bi-' + (dark ? "sun" : "moon-stars") + '"></i>';
      btn.title = dark ? "Switch to light mode" : "Switch to dark mode";
    });
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    try { window.localStorage.setItem("ecpc-theme", theme); } catch (e) { /* private mode */ }
    syncThemeButtons();
    if (typeof window.ECPCOnThemeChange === "function") window.ECPCOnThemeChange();
  }

  document.addEventListener("click", function (event) {
    var btn = event.target.closest("[data-theme-toggle]");
    if (btn) applyTheme(isDark() ? "light" : "dark");
  });
  syncThemeButtons();

  // ---- show / hide password ----
  var toggle = document.getElementById("togglePassword");
  if (toggle) {
    toggle.addEventListener("click", function () {
      var field = document.getElementById("password");
      if (!field) return;
      var showing = field.type === "text";
      field.type = showing ? "password" : "text";
      toggle.innerHTML = showing ? '<i class="bi bi-eye"></i>' : '<i class="bi bi-eye-slash"></i>';
      toggle.setAttribute("aria-label", showing ? "Show password" : "Hide password");
    });
  }

  // ---- one click demonstration logins ----
  document.querySelectorAll(".demo-login").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var user = document.getElementById("username");
      var pass = document.getElementById("password");
      var role = btn.getAttribute("data-role");
      if (role) {
        document.querySelectorAll('input[name="role"]').forEach(function (radio) {
          radio.checked = radio.value === role;
        });
      }
      if (user && pass) {
        user.value = btn.getAttribute("data-user");
        pass.value = btn.getAttribute("data-pass");
        pass.focus();
      }
    });
  });

  // ---- confirmation dialog before delete ----
  var modalEl = document.getElementById("confirmModal");
  var confirmModal = modalEl && window.bootstrap ? new bootstrap.Modal(modalEl) : null;
  var pendingForm = null;

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (form.dataset.confirmed === "yes") return;
      event.preventDefault();
      pendingForm = form;
      var text = form.getAttribute("data-confirm") || "Are you sure you want to continue?";
      var target = document.getElementById("confirmMessage");
      if (target) target.textContent = text;
      if (confirmModal) confirmModal.show();
      else if (window.confirm(text)) { form.dataset.confirmed = "yes"; form.submit(); }
    });
  });

  var okBtn = document.getElementById("confirmOk");
  if (okBtn) {
    okBtn.addEventListener("click", function () {
      if (pendingForm) {
        pendingForm.dataset.confirmed = "yes";
        pendingForm.submit();
      }
      if (confirmModal) confirmModal.hide();
    });
  }

  // ---- loading indicator while a form is being sent ----
  var overlay = document.getElementById("loadingOverlay");
  document.querySelectorAll("form").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (event.defaultPrevented) return;            // the confirm dialog is handling this one
      if (form.dataset.confirm !== undefined && form.dataset.confirmed !== "yes") return;
      if (overlay && form.method.toLowerCase() === "post") overlay.classList.add("show");
    });
  });

  // ---- close flash messages after a while ----
  window.setTimeout(function () {
    document.querySelectorAll("#toastStack .alert").forEach(function (el) {
      if (window.bootstrap) bootstrap.Alert.getOrCreateInstance(el).close();
    });
  }, 6000);
})();
