(function () {
  "use strict";

  var tetrisInterval = null;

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

  // ========== TETRIS ==========

  function startTetris() {
    var canvas = document.getElementById("tetrisCanvas");
    if (!canvas) return;
    var ctx = canvas.getContext("2d");
    if (!ctx) return;
    var scoreEl = document.getElementById("score");
    var highScoreEl = document.getElementById("highScore");
    var gameModal = document.getElementById("gameModal");

    stopTetris();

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

    var tetrominos = [
      [[1,1,1,1]],
      [[1,1],[1,1]],
      [[1,1,1],[0,1,0]],
      [[1,1,1],[1,0,0]],
      [[1,1,1],[0,0,1]],
      [[1,1,0],[0,1,1]],
      [[0,1,1],[1,1,0]]
    ];
    var colors = ["#00f0f0","#f0f000","#a000f0","#00f000","#f00000","#0000f0","#f0a000"];

    function newPiece() {
      var t = Math.floor(Math.random() * tetrominos.length);
      piece = {
        matrix: tetrominos[t],
        color: colors[t],
        x: 5 - Math.floor(tetrominos[t][0].length / 2),
        y: 0
      };
    }

    function rotate(m) {
      var r = [];
      for (var i = 0; i < m[0].length; i++) {
        r[i] = [];
        for (var j = m.length - 1; j >= 0; j--) r[i].push(m[j][i]);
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
            ctx.fillRect(c * 20, r * 20, 19, 19);
          }
        }
      }
      if (piece) {
        ctx.fillStyle = piece.color;
        for (var i = 0; i < piece.matrix.length; i++) {
          for (var j = 0; j < piece.matrix[i].length; j++) {
            if (piece.matrix[i][j]) ctx.fillRect((piece.x + j) * 20, (piece.y + i) * 20, 19, 19);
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
          stopTetris();
          return;
        }
      } else {
        piece.y++;
      }
      draw();
    }

    newPiece();
    tetrisInterval = setInterval(update, 500);

    function tetrisKeydown(e) {
      if (!tetrisInterval) return;
      var key = e.key;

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
        var rotated = rotate(piece.matrix);
        var kicked = false;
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

    window._tetrisKeydown = tetrisKeydown;
    document.addEventListener("keydown", tetrisKeydown);
    draw();
  }

  function stopTetris() {
    if (window._tetrisKeydown) {
      document.removeEventListener("keydown", window._tetrisKeydown);
      window._tetrisKeydown = null;
    }
    if (tetrisInterval) { clearInterval(tetrisInterval); tetrisInterval = null; }
  }

  window.startTetris = startTetris;
  window.stopTetris = stopTetris;

  // Event delegation for all game buttons
  document.addEventListener("click", function (e) {
    var target = e.target;

    // Close button
    if (target.id === "closeGameBtn" || (target.closest && target.closest("#closeGameBtn"))) {
      e.preventDefault();
      var modal = document.getElementById("gameModal");
      if (modal) modal.style.display = "none";
      stopTetris();
      return;
    }
    // Restart button
    if (target.id === "restartGameBtn" || (target.closest && target.closest("#restartGameBtn"))) {
      e.preventDefault();
      startTetris();
      return;
    }
    // Game button
    if (target.id === "gameBtn" || (target.closest && target.closest("#gameBtn"))) {
      var btn = target.id === "gameBtn" ? target : target.closest("#gameBtn");
      if (btn && !btn.getAttribute("onclick")) {
        e.preventDefault();
        var modal2 = document.getElementById("gameModal");
        if (modal2) {
          modal2.style.display = "flex";
          startTetris();
        }
      }
    }
  });
})();
