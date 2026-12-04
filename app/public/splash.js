// Заставка оболочки: оболочка (Rust) вызывает window.cfSplash({state, text, log}).
(function () {
  var root = document.querySelector(".splash");
  var text = document.getElementById("cf-text");
  function invoke(cmd, args) {
    var t = window.__TAURI__;
    if (t && t.core && t.core.invoke) return t.core.invoke(cmd, args || {});
    return Promise.reject(new Error("нет Tauri"));
  }
  window.cfSplash = function (msg) {
    if (!msg) return;
    root.setAttribute("data-state", msg.state || "starting");
    text.textContent = msg.text || "";
  };
  document.getElementById("cf-retry").onclick = function () {
    window.cfSplash({ state: "starting", text: "Запускаю ядро…" });
    invoke("retry_core");
  };
  document.getElementById("cf-logs").onclick = function () { invoke("open_folder", { which: "logs" }); };
  document.getElementById("cf-quit").onclick = function () { invoke("quit_app"); };
  // Окно без рамки: перетаскивание за фон.
  root.addEventListener("mousedown", function (e) {
    if (e.target.closest("button")) return;
    var w = window.__TAURI__ && window.__TAURI__.window;
    if (w && w.getCurrentWindow) w.getCurrentWindow().startDragging();
  });
})();
