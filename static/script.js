(function () {
  "use strict";

  var STORAGE_KEY = "storyforge_session_id";
  var ERR_MSG = "Ошибка связи с ИИ, попробуйте позже";

  function getSessionId() {
    var id = localStorage.getItem(STORAGE_KEY);
    if (id && id.length > 0) return id;
    id =
      typeof crypto !== "undefined" && crypto.randomUUID
        ? crypto.randomUUID()
        : "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function (c) {
            var r = (Math.random() * 16) | 0;
            var v = c === "x" ? r : (r & 0x3) | 0x8;
            return v.toString(16);
          });
    localStorage.setItem(STORAGE_KEY, id);
    return id;
  }

  var sessionId = getSessionId();

  var chatEl = document.getElementById("chat");
  var inputEl = document.getElementById("input");
  var sendBtn = document.getElementById("sendBtn");
  var newGameBtn = document.getElementById("newGameBtn");
  var saveBtn = document.getElementById("saveBtn");
  var loadingEl = document.getElementById("loading");
  var genreEl = document.getElementById("genre");
  var playerNameEl = document.getElementById("playerName");
  var startBtn = document.getElementById("startBtn");
  var themeBtn = document.getElementById("themeBtn");
  var msgTypeEl = document.getElementById("msgType");

  var settingsDebounce = null;
  var busy = false;
  var historyLoaded = false;
  var currentGenre = "";
  var currentPlayerName = "";
  var settingsPending = false;

  var isSetupPage = !!startBtn;

  initTheme();

  var gameBtn = document.getElementById("gameBtn");
  var gameModal = document.getElementById("gameModal");
  var closeGameBtn = document.getElementById("closeGameBtn");
  var restartGameBtn = document.getElementById("restartGameBtn");
  var tetrisCanvas = document.getElementById("tetrisCanvas");
  var scoreEl = document.getElementById("score");
  var highScoreEl = document.getElementById("highScore");

  if (gameBtn) {
    gameBtn.onclick = function() {
      if (gameModal) {
        gameModal.style.display = "flex";
        if (tetrisCanvas && scoreEl && highScoreEl) {
          startTetris();
        }
      }
    };
  }

  if (closeGameBtn) {
    closeGameBtn.onclick = function() {
      if (gameModal) {
        gameModal.style.display = "none";
      }
      stopTetris();
    };
  }

  if (restartGameBtn) {
    restartGameBtn.onclick = startTetris;
  }

  var tetrisInterval = null;

  function startTetris() {
    if (!tetrisCanvas) return;
    var ctx = tetrisCanvas.getContext("2d");
    if (!ctx) return;
    var board = [];
    for (var r = 0; r < 20; r++) {
      board[r] = [];
      for (var c = 0; c < 10; c++) board[r][c] = 0;
    }
    var piece = null;
    var score = 0;
    var highScore = parseInt(localStorage.getItem("storyforge_tetris_highscore") || "0", 10);
    if (scoreEl) scoreEl.textContent = "0";
    if (highScoreEl) highScoreEl.textContent = highScore;

    var tetrominos = [[[1,1,1,1]], [[1,1],[1,1]], [[1,1,1],[0,1,0]], [[1,1,1],[1,0,0]], [[1,1,1],[0,0,1]], [[1,1,0],[0,1,1]], [[0,1,1],[1,1,0]]];
    var colors = ["#00f0f0","#f0f000","#a000f0","#00f000","#f00000","#0000f0","#f0a000"];

    function newPiece() {
      var t = Math.floor(Math.random() * tetrominos.length);
      piece = { matrix: tetrominos[t], color: colors[t], x: 5 - Math.floor(tetrominos[t][0].length/2), y: 0 };
    }

    function rotate(m) {
      var r = [];
      for (var i = 0; i < m[0].length; i++) {
        r[i] = [];
        for (var j = m.length-1; j >= 0; j--) r[i].push(m[j][i]);
      }
      return r;
    }

    function collides(ox, oy, mat) {
      for (var i = 0; i < mat.length; i++) {
        for (var j = 0; j < mat[i].length; j++) {
          if (mat[i][j]) {
            var nx = piece.x + j + ox, ny = piece.y + i + oy;
            if (nx < 0 || nx >= 10 || ny >= 20) return true;
            if (ny >= 0 && board[ny][nx]) return true;
          }
        }
      }
      return false;
    }

    function merge() {
      for (var i = 0; i < piece.matrix.length; i++) {
        for (var j = 0; j < piece.matrix[i].length; j++) {
          if (piece.matrix[i][j]) {
            var y = piece.y + i, x = piece.x + j;
            if (y >= 0) board[y][x] = piece.color;
          }
        }
      }
    }

    function clearLines() {
      for (var r = 19; r >= 0; r--) {
        var full = true;
        for (var c = 0; c < 10; c++) if (!board[r][c]) { full = false; break; }
        if (full) {
          board.splice(r, 1);
          board.unshift(new Array(10).fill(0));
          score += 100;
          r++;
        }
      }
      if (scoreEl) scoreEl.textContent = score;
      if (score > highScore) {
        highScore = score;
        if (highScoreEl) highScoreEl.textContent = highScore;
        localStorage.setItem("storyforge_tetris_highscore", highScore);
      }
    }

    function draw() {
      ctx.fillStyle = "#000";
      ctx.fillRect(0, 0, 200, 400);
      for (var r = 0; r < 20; r++) {
        for (var c = 0; c < 10; c++) {
          if (board[r][c]) {
            ctx.fillStyle = board[r][c];
            ctx.fillRect(c*20, r*20, 19, 19);
          }
        }
      }
      if (piece) {
        ctx.fillStyle = piece.color;
        for (var i = 0; i < piece.matrix.length; i++) {
          for (var j = 0; j < piece.matrix[i].length; j++) {
            if (piece.matrix[i][j]) ctx.fillRect((piece.x+j)*20, (piece.y+i)*20, 19, 19);
          }
        }
      }
    }

    function update() {
      if (collides(0, 1, piece.matrix)) {
        merge();
        clearLines();
        newPiece();
        if (collides(0, 0, piece.matrix)) {
          alert("Игра окончена! Счёт: " + score);
          if (gameModal) gameModal.style.display = "none";
          if (tetrisInterval) { clearInterval(tetrisInterval); tetrisInterval = null; }
          return;
        }
      } else {
        piece.y++;
      }
      draw();
    }

    if (tetrisInterval) clearInterval(tetrisInterval);
    newPiece();
    tetrisInterval = setInterval(update, 500);

    function tetrisHandler(e) {
      if (!tetrisInterval) return;
      var key = e.key;

      // Поддержка и стрелок, и WASD
      if (key === "ArrowLeft" || key === "a" || key === "A" || key === "ф" || key === "Ф") {
        if (!collides(-1, 0, piece.matrix)) { piece.x--; draw(); }
        e.preventDefault();
      }
      else if (key === "ArrowRight" || key === "d" || key === "D" || key === "в" || key === "В") {
        if (!collides(1, 0, piece.matrix)) { piece.x++; draw(); }
        e.preventDefault();
      }
      else if (key === "ArrowDown" || key === "s" || key === "S" || key === "ы" || key === "Ы") {
        if (!collides(0, 1, piece.matrix)) { piece.y++; draw(); }
        e.preventDefault();
      }
      else if (key === "ArrowUp" || key === "w" || key === "W" || key === "ц" || key === "Ц") {
        // Wall kick: пробуем повернуть, если стена — сдвигаем
        var rotated = rotate(piece.matrix);
        var kicked = false;
        // Проверяем смещения: 0, -1, +1, -2, +2, -3, +3, -4, +4
        var offsets = [0, -1, 1, -2, 2, -3, 3, -4, 4];
        for (var k = 0; k < offsets.length; k++) {
          if (!collides(offsets[k], 0, rotated)) {
            piece.matrix = rotated;
            piece.x += offsets[k];
            kicked = true;
            break;
          }
        }
        if (kicked) draw();
        e.preventDefault();
      }
    }

    window.tetrisHandler = tetrisHandler;
    document.addEventListener("keydown", tetrisHandler);
    draw();
  }

  function stopTetris() {
    document.removeEventListener("keydown", window.tetrisHandler);
    if (tetrisInterval) { clearInterval(tetrisInterval); tetrisInterval = null; }
  }

  function initTheme() {
    var savedTheme = localStorage.getItem("storyforge_theme");
    if (savedTheme) {
      document.documentElement.setAttribute("data-theme", savedTheme);
      updateThemeBtn(savedTheme);
    } else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
      document.documentElement.setAttribute("data-theme", "light");
      updateThemeBtn("light");
    }
  }

  function updateThemeBtn(theme) {
    if (themeBtn) {
      themeBtn.textContent = theme === "light" ? "🌙" : "☀️";
      themeBtn.title = theme === "light" ? "Тёмная тема" : "Светлая тема";
    }
  }

  function toggleTheme() {
    var currentTheme = document.documentElement.getAttribute("data-theme");
    var newTheme = currentTheme === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", newTheme);
    localStorage.setItem("storyforge_theme", newTheme);
    updateThemeBtn(newTheme);
  }

  if (themeBtn) {
    themeBtn.addEventListener("click", toggleTheme);
  }

  function scrollChatToBottom() {
    chatEl.scrollTop = chatEl.scrollHeight;
  }

  function setBusy(v) {
    busy = v;
    if (sendBtn) sendBtn.disabled = v;
    if (newGameBtn) newGameBtn.disabled = v;
    if (inputEl) inputEl.disabled = v;
    if (genreEl) genreEl.disabled = v;
    if (playerNameEl) playerNameEl.disabled = v;
    if (startBtn) startBtn.disabled = v;
    if (loadingEl) {
      loadingEl.classList.toggle("hidden", !v);
      loadingEl.setAttribute("aria-hidden", v ? "false" : "true");
    }
  }

  function appendMessage(role, text, msgType) {
    var wrap = document.createElement("div");
    wrap.className = "msg " + (role === "user" ? "msg-user" : "msg-assistant");
    var roleEl = document.createElement("div");
    roleEl.className = "msg-role";
    roleEl.textContent = role === "user" ? "Вы" : "Ведущий";
    
    if (role === "user" && msgType) {
      var typeEl = document.createElement("div");
      typeEl.className = "msg-type msg-type-" + msgType;
      typeEl.textContent = msgType === "say" ? "Сказать" : msgType === "do" ? "Сделать" : "История";
      wrap.appendChild(typeEl);
    }
    
    var body = document.createElement("div");
    body.textContent = text;
    wrap.appendChild(roleEl);
    wrap.appendChild(body);
    chatEl.appendChild(wrap);
    scrollChatToBottom();
  }

  function clearChat() {
    if (chatEl) chatEl.innerHTML = "";
  }

  function renderHistory(messages) {
    clearChat();
    for (var i = 0; i < messages.length; i++) {
      appendMessage(messages[i].role, messages[i].content, messages[i].message_type);
    }
  }

  function showErrorInChat() {
    appendMessage("assistant", ERR_MSG, "say");
  }

  function applySettingsFromServer(genre, playerName) {
    if (genre) {
      genreEl.value = genre;
      currentGenre = genre;
    }
    if (playerName != null) {
      playerNameEl.value = playerName;
      currentPlayerName = playerName;
    }
  }

  async function loadHistory() {
    setBusy(true);
    try {
      var res = await fetch("/api/history/" + encodeURIComponent(sessionId));
      if (!res.ok) throw new Error("history");
      var data = await res.json();
      applySettingsFromServer(data.genre, data.player_name);
      renderHistory(data.messages || []);
      historyLoaded = true;
    } catch (e) {
      console.error(e);
      showErrorInChat();
      historyLoaded = true;
    } finally {
      setBusy(false);
    }
  }

  async function sendChat() {
    var text = inputEl.value.trim();
    var msgType = msgTypeEl ? msgTypeEl.value : "say";
    if (!text || busy) return;
    inputEl.value = "";
    appendMessage("user", text, msgType);
    setBusy(true);
    try {
      var res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, message: text, message_type: msgType }),
      });
      if (!res.ok) {
        showErrorInChat();
        return;
      }
      var data = await res.json();
      appendMessage("assistant", data.response, "say");
    } catch (e) {
      console.error(e);
      showErrorInChat();
    } finally {
      setBusy(false);
    }
  }

  async function newGame() {
    window.location.href = "/";
  }

  async function saveSession() {
    if (!sessionId || busy) return;
    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.textContent = "⏳ Сохранение...";
    }
    try {
      var res = await fetch("/api/saves/" + encodeURIComponent(sessionId), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
      });
      if (res.status === 401) {
        appendMessage("assistant", "⚠️ Войдите в аккаунт для сохранения (меню → Войти)", "say");
        return;
      }
      if (!res.ok) {
        var errData = await res.json();
        appendMessage("assistant", "Ошибка сохранения: " + (errData.detail || "неизвестно"), "say");
        return;
      }
      var data = await res.json();
      appendMessage("assistant", "💾 Игра сохранена!", "say");
    } catch (e) {
      console.error(e);
      appendMessage("assistant", "Ошибка сохранения", "say");
    } finally {
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.textContent = "💾 Сохранить";
      }
    }
  }

  async function pushSettings() {
    if (busy) return;
    setBusy(true);
    try {
      var res = await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          genre: genreEl.value,
          player_name: playerNameEl.value.trim() || "Авантюрист",
        }),
      });
      if (!res.ok) {
        showErrorInChat();
        return;
      }
      var data = await res.json();
      applySettingsFromServer(data.genre, data.player_name);
      settingsPending = false;
      clearChat();
      appendMessage("assistant", data.greeting, "say");
    } catch (e) {
      console.error(e);
      settingsPending = false;
      showErrorInChat();
    } finally {
      setBusy(false);
    }
  }

  async function startGame() {
    if (busy) return;
    setBusy(true);
    stopTetris();
    try {
      var res = await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          genre: genreEl.value,
          player_name: playerNameEl.value.trim() || "Авантюрист",
        }),
      });
      if (!res.ok) throw new Error("settings");
      var data = await res.json();
      sessionStorage.setItem("storyforge_started", "true");
      window.location.href = "/game";
    } catch (e) {
      console.error(e);
      setBusy(false);
    }
  }

  function scheduleSettings() {
    if (!historyLoaded) return;
    var newGenre = genreEl.value;
    var newPlayerName = playerNameEl.value.trim() || "Авантюрист";
    if (newGenre === currentGenre && newPlayerName === currentPlayerName) return;
    if (settingsPending || busy) return;
    if (settingsDebounce) clearTimeout(settingsDebounce);
    settingsDebounce = setTimeout(function () {
      settingsDebounce = null;
      settingsPending = true;
      pushSettings();
    }, 800);
  }

  if (isSetupPage) {
    if (startBtn) {
      startBtn.addEventListener("click", startGame);
    }
  } else {
    if (sendBtn) sendBtn.addEventListener("click", sendChat);
    if (newGameBtn) newGameBtn.addEventListener("click", newGame);
    if (saveBtn) saveBtn.addEventListener("click", saveSession);

    inputEl.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendChat();
      }
    });

    genreEl.addEventListener("change", scheduleSettings);
    playerNameEl.addEventListener(
      "input",
      function () {
        scheduleSettings();
      }
    );

    loadHistory();
  }
})();