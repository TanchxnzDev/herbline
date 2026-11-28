// สคริปต์เล็ก ๆ ที่ใช้ทุกหน้า (ไม่มี library เพิ่ม)
(function () {
  // แสดง toast ที่ HTMX ส่งมา แล้วซ่อนเองหลัง 3 วินาที
  function showToasts(root) {
    root.querySelectorAll(".toast:not(.js-shown)").forEach(function (el) {
      el.classList.add("js-shown");
      if (window.bootstrap) {
        var t = new bootstrap.Toast(el, { delay: 3000 });
        el.addEventListener("hidden.bs.toast", function () { el.remove(); });
        t.show();
      }
    });
  }
  document.addEventListener("htmx:afterSettle", function () { showToasts(document); });
  document.addEventListener("DOMContentLoaded", function () { showToasts(document); });
})();

// ปุ่มคัดลอก: <button class="js-copy" data-copy-target="#input"> หรือ data-copy-text="..."
document.addEventListener("click", function (e) {
  var btn = e.target.closest(".js-copy");
  if (!btn) return;
  var text = btn.dataset.copyText;
  if (!text && btn.dataset.copyTarget) {
    var el = document.querySelector(btn.dataset.copyTarget);
    text = el ? el.value || el.textContent : "";
  }
  if (!text || !navigator.clipboard) return;
  navigator.clipboard.writeText(text).then(function () {
    var old = btn.textContent;
    btn.textContent = "คัดลอกแล้ว";
    setTimeout(function () { btn.textContent = old; }, 1500);
  });
});

// แจ้งการใช้คุกกี้: แสดงครั้งเดียว กดรับทราบแล้วจำไว้ในเครื่อง
(function () {
  var KEY = "hb-cookie-notice";
  function init() {
    var box = document.getElementById("cookie-notice");
    if (!box) return;
    try { if (localStorage.getItem(KEY)) return; } catch (e) { return; }
    box.hidden = false;
    document.getElementById("cookie-ok").addEventListener("click", function () {
      try { localStorage.setItem(KEY, "1"); } catch (e) { /* โหมดส่วนตัวบางเบราว์เซอร์เขียนไม่ได้ */ }
      box.hidden = true;
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
