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

// ปุ่มเลื่อนแถวสินค้า/หมวด (ธีม Organic): <button data-carousel-next="#track"> เลื่อนทีละหนึ่งหน้าจอของแถว
(function () {
  function track(btn, attr) { return document.querySelector(btn.getAttribute(attr)); }
  function sync(el) {
    if (!el) return;
    var max = el.scrollWidth - el.clientWidth - 2;
    document.querySelectorAll('[data-carousel-prev="#' + el.id + '"]').forEach(function (b) { b.disabled = el.scrollLeft <= 2; });
    document.querySelectorAll('[data-carousel-next="#' + el.id + '"]').forEach(function (b) { b.disabled = el.scrollLeft >= max; });
  }
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-carousel-prev],[data-carousel-next]");
    if (!btn) return;
    var next = btn.hasAttribute("data-carousel-next");
    var el = track(btn, next ? "data-carousel-next" : "data-carousel-prev");
    if (el) el.scrollBy({ left: (next ? 1 : -1) * el.clientWidth, behavior: "smooth" });
  });
  function init() {
    document.querySelectorAll(".og-carousel[id]").forEach(function (el) {
      el.addEventListener("scroll", function () { sync(el); }, { passive: true });
      sync(el);
    });
  }
  window.addEventListener("resize", function () { document.querySelectorAll(".og-carousel[id]").forEach(sync); });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();

// ปุ่ม - / + ข้างช่องจำนวน: <div class="og-qty"><button data-qty="-1">...<input>...<button data-qty="1">
document.addEventListener("click", function (e) {
  var btn = e.target.closest(".og-qty [data-qty]");
  if (!btn) return;
  var input = btn.parentElement.querySelector("input");
  var min = parseInt(input.min || "1", 10), max = parseInt(input.max || "99", 10);
  var v = (parseInt(input.value, 10) || min) + parseInt(btn.dataset.qty, 10);
  input.value = Math.max(min, Math.min(max, v));
  input.dispatchEvent(new Event("change", { bubbles: true }));
});
