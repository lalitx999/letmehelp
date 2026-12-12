// Google AdSense: โหลดสคริปต์โฆษณาเฉพาะเมื่อผู้ใช้ยินยอม (LMH.consent.allows("ads") = กด "ยอมรับทั้งหมด")
// รันตอน DOMContentLoaded เพราะ consent.js (defer) อยู่ท้ายหน้า และต้องทำงานก่อน
(function () {
  const me = document.currentScript;
  const client = me && me.dataset.client;
  if (!client) return;
  let loaded = false;
  function load() {
    if (loaded || !(window.LMH && LMH.consent && LMH.consent.allows("ads"))) return;
    loaded = true;
    const s = document.createElement("script");
    s.async = true;
    s.crossOrigin = "anonymous";
    s.src = "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=" + encodeURIComponent(client);
    document.head.appendChild(s);
  }
  document.addEventListener("DOMContentLoaded", load);
  document.addEventListener("lmh:consent", load);
})();
