(function () {
  "use strict";

  // Тема: инициализируем ТОЛЬКО если ещё не инициализирована
  if (!window._sfThemeInit) {
    window._sfThemeInit = true;
    var themeBtn = document.getElementById("themeBtn");
    _initTheme();
    if (themeBtn) themeBtn.addEventListener("click", _toggleTheme);
  }

  function _initTheme() {
    var saved = localStorage.getItem("storyforge_theme");
    if (saved) {
      document.documentElement.setAttribute("data-theme", saved);
      _updateThemeBtn(saved);
    } else if (
      window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: light)").matches
    ) {
      document.documentElement.setAttribute("data-theme", "light");
      _updateThemeBtn("light");
    }
  }

  function _updateThemeBtn(theme) {
    var btn = document.getElementById("themeBtn");
    if (btn) {
      btn.textContent = theme === "light" ? "🌙" : "☀️";
      btn.title = theme === "light" ? "Тёмная тема" : "Светлая тема";
    }
  }

  function _toggleTheme() {
    var current = document.documentElement.getAttribute("data-theme");
    var next = current === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("storyforge_theme", next);
    _updateThemeBtn(next);
  }

  // Вход
  var loginError = document.getElementById("loginError");
  if (loginForm) {
    loginForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var username = document.getElementById("loginUsername").value.trim();
      var password = document.getElementById("loginPassword").value;

      fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ username: username, password: password }),
      })
        .then(function (res) {
          if (!res.ok) return res.json().then(function (d) {
            throw new Error(d.detail || "Ошибка входа");
          });
          return res.json();
        })
        .then(function () {
          window.location.href = "/profile";
        })
        .catch(function (err) {
          if (loginError) {
            loginError.textContent = err.message;
            loginError.classList.remove("hidden");
          }
        });
    });
  }

  // Регистрация
  var registerError = document.getElementById("registerError");
  if (registerForm) {
    registerForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var username = document.getElementById("regUsername").value.trim();
      var password = document.getElementById("regPassword").value;
      var passwordConfirm = document.getElementById("regPasswordConfirm").value;

      if (password !== passwordConfirm) {
        registerError.textContent = "Пароли не совпадают";
        registerError.classList.remove("hidden");
        return;
      }

      fetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ username: username, password: password }),
      })
        .then(function (res) {
          if (!res.ok) return res.json().then(function (d) {
            throw new Error(d.detail || "Ошибка регистрации");
          });
          return res.json();
        })
        .then(function () {
          window.location.href = "/profile";
        })
        .catch(function (err) {
          if (registerError) {
            registerError.textContent = err.message;
            registerError.classList.remove("hidden");
          }
        });
    });
  }
})();
