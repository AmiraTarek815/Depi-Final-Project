// Measure .main-content height (never html.scrollHeight, avoiding resize feedback loops)
(function () {
  if (window.parent === window) return;
  let lastHeight = 0;
  let rafId = null;

  function sendHeight() {
    rafId = null;
    const content = document.querySelector(".main-content") || document.body;
    if (!content) return;
    const h = Math.ceil(content.getBoundingClientRect().height);
    if (h > 200 && Math.abs(h - lastHeight) > 2) {
      lastHeight = h;
      window.parent.postMessage({ type: "sers-dash-height", height: h }, "*");
    }
  }

  function scheduleSend() {
    if (rafId) return;
    rafId = window.requestAnimationFrame(sendHeight);
  }

  window.addEventListener("load", () => setTimeout(sendHeight, 120));
  window.addEventListener("resize", scheduleSend);

  document.addEventListener("DOMContentLoaded", () => {
    const target = document.querySelector(".main-content") || document.body;
    if (typeof ResizeObserver !== "undefined" && target) {
      new ResizeObserver(scheduleSend).observe(target);
    }
    scheduleSend();
  });
})();
