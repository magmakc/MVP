(function () {
  "use strict";

  var logoutBtn = document.getElementById("logoutBtn");
  var saveSessionSelect = document.getElementById("saveSessionSelect");

  // Тема: инициализируем ТОЛЬКО если ещё не инициализирована
  if (!window._sfThemeInit) {
    window._sfThemeInit = true;
    var themeBtn = document.getElementById("themeBtn");
    _initTheme();
    if (themeBtn) themeBtn.addEventListener("click", _toggleTheme);
  }

  if (logoutBtn) logoutBtn.addEventListener("click", logout);
  if (saveSessionSelect) saveSessionSelect.addEventListener("change", onSessionSelectChange);

  loadProfile();

  // ===== Theme =====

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

  // ===== Logout =====

  function logout() {
    fetch("/api/auth/logout", {
      method: "POST",
      credentials: "same-origin",
    }).then(function () {
      window.location.href = "/login";
    });
  }

  // ===== Profile =====

  var allSessions = [];

  function loadProfile() {
    fetch("/api/profile", { credentials: "same-origin" })
      .then(function (res) {
        if (res.status === 401) {
          window.location.href = "/login";
          throw new Error("Unauthorized");
        }
        return res.json();
      })
      .then(function (data) {
        renderProfile(data);
      })
      .catch(function (err) {
        if (err.message !== "Unauthorized") console.error(err);
      });
  }

  function renderProfile(data) {
    var user = data.user;
    document.getElementById("profileUsername").textContent = user.username;
    document.getElementById("profileRole").textContent =
      user.role === "admin" ? "Администратор" : "Пользователь";
    document.getElementById("profileCreated").textContent = user.created_at
      ? new Date(user.created_at).toLocaleString("ru-RU")
      : "—";

    allSessions = data.sessions || [];
    renderSessions(allSessions);
    populateSessionDropdown(allSessions);

    // Админка ТОЛЬКО для admin
    var adminSection = document.getElementById("adminSection");
    if (adminSection) {
      if (user.role === "admin") {
        adminSection.classList.remove("hidden");
        loadAdminUsers();
      } else {
        adminSection.classList.add("hidden");
      }
    }

    // Загружаем все сохранения пользователя
    loadAllSaves();
  }

  function renderSessions(sessions) {
    var container = document.getElementById("sessionsList");
    if (!sessions.length) {
      container.innerHTML = '<p class="tagline">Нет сессий</p>';
      return;
    }
    container.innerHTML = sessions
      .map(function (s) {
        var date = new Date(s.created_at).toLocaleString("ru-RU");
        return (
          '<div class="session-item">' +
          '<div class="session-info">' +
          "<strong>" + escapeHtml(s.player_name) + "</strong> — " +
          escapeHtml(genreLabel(s.genre)) +
          "<br/>" + date +
          "</div>" +
          '<div>' +
          '<a href="/game?session=' + encodeURIComponent(s.id) + '" class="btn btn-secondary" style="font-size:0.8rem;text-decoration:none;">Продолжить</a>' +
          '<button class="btn btn-danger" onclick="window.deleteSession(\'' + escapeHtml(s.id) + '\', \'' + escapeJs(escapeHtml(s.player_name)) + '\')">Удалить</button>' +
          "</div>" +
          "</div>"
        );
      })
      .join("");
  }

  function populateSessionDropdown(sessions) {
    if (!saveSessionSelect) return;
    saveSessionSelect.innerHTML =
      '<option value="">Все сохранения</option>' +
      sessions
        .map(function (s) {
          return (
            '<option value="' + escapeHtml(s.id) + '">' +
            escapeHtml(s.player_name) + " — " + escapeHtml(genreLabel(s.genre)) +
            "</option>"
          );
        })
        .join("");
  }

  function onSessionSelectChange() {
    loadAllSaves();
  }

  function loadAllSaves() {
    var container = document.getElementById("savesList");
    var selectedSession = saveSessionSelect ? saveSessionSelect.value : "";

    var sessionsToCheck = selectedSession
      ? allSessions.filter(function (s) { return s.id === selectedSession; })
      : allSessions;

    if (!sessionsToCheck.length) {
      container.innerHTML = '<p class="tagline">Нет сессий для отображения сохранений</p>';
      return;
    }

    // Загружаем сохранения для каждой сессии параллельно
    var promises = sessionsToCheck.map(function (s) {
      return fetch("/api/saves/" + encodeURIComponent(s.id), {
        credentials: "same-origin",
      })
        .then(function (res) {
          return res.ok ? res.json() : { saves: [] };
        })
        .then(function (data) {
          return (data.saves || []).map(function (sv) {
            sv._sessionName = s.player_name;
            sv._sessionGenre = s.genre;
            return sv;
          });
        })
        .catch(function () { return []; });
    });

    Promise.all(promises)
      .then(function (results) {
        var allSaves = [];
        results.forEach(function (arr) { allSaves = allSaves.concat(arr); });
        allSaves.sort(function (a, b) {
          return new Date(b.created_at) - new Date(a.created_at);
        });
        renderAllSaves(allSaves);
      })
      .catch(function (err) {
        console.error("Error loading saves:", err);
        container.innerHTML = '<p class="auth-error">Ошибка загрузки сохранений</p>';
      });
  }

  function renderAllSaves(saves) {
    var container = document.getElementById("savesList");
    if (!saves.length) {
      container.innerHTML = '<p class="tagline">Нет сохранений</p>';
      return;
    }
    container.innerHTML = saves
      .map(function (s) {
        var date = new Date(s.created_at).toLocaleString("ru-RU");
        var badge = s.is_autosave
          ? '<span class="save-badge autosave">Авто</span>'
          : '<span class="save-badge">Ручное</span>';
        var sessionInfo = s._sessionName
          ? escapeHtml(s._sessionName) + (s._sessionGenre ? " — " + escapeHtml(genreLabel(s._sessionGenre)) : "")
          : "";
        return (
          '<div class="save-item">' +
          "<div>" + date + " " + badge +
          (sessionInfo ? "<br/><small>" + sessionInfo + "</small>" : "") +
          "</div>" +
          '<div>' +
          '<button class="btn btn-secondary" style="font-size:0.8rem;" onclick="window.restoreSave(' + s.id + ')">Восстановить</button>' +
          '<button class="btn btn-danger" onclick="window.deleteSave(' + s.id + ')">Удалить</button>' +
          "</div>" +
          "</div>"
        );
      })
      .join("");
  }

  // ===== Delete session =====

  window.deleteSession = function (sessionId, playerName) {
    if (!confirm("Удалить сессию \"" + playerName + "\"? Все сообщения и сохранения будут удалены.")) return;
    fetch("/api/sessions/" + encodeURIComponent(sessionId), {
      method: "DELETE",
      credentials: "same-origin",
    })
      .then(function (res) {
        if (!res.ok) throw new Error("Ошибка удаления");
        return res.json();
      })
      .then(function () {
        loadProfile();
      })
      .catch(function (err) {
        alert(err.message);
      });
  };

  // ===== Restore save =====

  window.restoreSave = function (saveId) {
    if (!confirm("Восстановить сессию из этого сохранения? Текущий прогресс будет потерян.")) return;
    fetch("/api/saves/restore/" + saveId, {
      method: "POST",
      credentials: "same-origin",
    })
      .then(function (res) {
        if (!res.ok) throw new Error("Ошибка восстановления");
        return res.json();
      })
      .then(function (data) {
        alert("Восстановлено " + data.restored_messages + " сообщений");
        window.location.href = "/game?session=" + encodeURIComponent(data.session_id);
      })
      .catch(function (err) {
        alert(err.message);
      });
  };

  window.deleteSave = function (saveId) {
    fetch("/api/saves/" + saveId, {
      method: "DELETE",
      credentials: "same-origin",
    })
      .then(function (res) {
        if (!res.ok) throw new Error("Ошибка удаления");
        return res.json();
      })
      .then(function () {
        loadAllSaves();
      })
      .catch(function (err) {
        alert(err.message);
      });
  };

  function loadAdminUsers() {
    fetch("/api/admin/users", { credentials: "same-origin" })
      .then(function (res) {
        if (!res.ok) throw new Error("Ошибка загрузки");
        return res.json();
      })
      .then(function (users) {
        renderAdminUsers(users);
      })
      .catch(function () {
        document.getElementById("adminUsersList").innerHTML =
          '<p class="auth-error">Ошибка загрузки пользователей</p>';
      });
  }

  function renderAdminUsers(users) {
    var container = document.getElementById("adminUsersList");
    if (!users.length) {
      container.innerHTML = '<p class="tagline">Нет пользователей</p>';
      return;
    }
    container.innerHTML = users
      .map(function (u) {
        var date = new Date(u.created_at).toLocaleString("ru-RU");
        var roleLabel = u.role === "admin"
          ? '<span class="save-badge">Админ</span>'
          : '<span class="save-badge autosave">Пользователь</span>';
        return (
          '<div class="admin-user-item">' +
          '<div class="admin-user-info">' +
          "<strong>" + escapeHtml(u.username) + "</strong> " + roleLabel +
          "<br/>" + date +
          "</div>" +
          '<button class="btn btn-danger" onclick="window.deleteUser(' + u.id + ', \'' + escapeJs(escapeHtml(u.username)) + '\')">Удалить</button>' +
          "</div>"
        );
      })
      .join("");
  }

  window.deleteUser = function (userId, username) {
    if (!confirm("Удалить пользователя \"" + username + "\"? Все его данные будут удалены.")) return;
    fetch("/api/admin/users/" + userId, {
      method: "DELETE",
      credentials: "same-origin",
    })
      .then(function (res) {
        if (!res.ok) return res.json().then(function (d) {
          throw new Error(d.detail || "Ошибка удаления");
        });
        return res.json();
      })
      .then(function () {
        loadAdminUsers();
      })
      .catch(function (err) {
        alert(err.message);
      });
  };

  // ===== Helpers =====

  function genreLabel(code) {
    var labels = {
      fantasy: "Фэнтези",
      "sci-fi": "Научная фантастика",
      horror: "Хоррор",
      detective: "Детектив",
    };
    return labels[code] || code;
  }

  function escapeHtml(str) {
    var div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
  }

  function escapeJs(str) {
    return str.replace(/\\/g, "\\\\").replace(/'/g, "\\'").replace(/"/g, '\\"');
  }
})();
