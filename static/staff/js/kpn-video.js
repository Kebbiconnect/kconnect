/* KPN §57 embedded video — click-to-play facade.
   The page ships no third-party iframe/script/cookie/image for a
   video. Only when a visitor taps a card does this build the
   official player URL from the validated provider + id the server
   rendered (data-provider / data-video-id) and load it inside the
   card. No autoplay parameter is ever added. If the player does
   not load, a plain link to the video is shown instead. */
(function () {
  "use strict";
  if (window.__kpnVideoReady) return;
  window.__kpnVideoReady = true;

  function embedUrl(card) {
    var provider = card.getAttribute("data-provider") || "";
    var id = card.getAttribute("data-video-id") || "";
    var canonical = card.getAttribute("data-canonical-url") || "";
    if (!/^[A-Za-z0-9_-]+$/.test(id)) return "";
    if (provider === "youtube") {
      return "https://www.youtube-nocookie.com/embed/" + id + "?rel=0";
    }
    if (provider === "tiktok") {
      return "https://www.tiktok.com/embed/v2/" + id;
    }
    if (provider === "facebook" && canonical) {
      // §64: a Facebook share link (share/v, share/r, fb.watch)
      // cannot embed — the player shows "Video unavailable" even
      // for a public video. Legacy stored share links fall back to
      // the plain link instead of a broken player.
      if (/facebook\.com\/share\//.test(canonical) ||
          /\/\/fb\.watch\//.test(canonical)) {
        return "";
      }
      return "https://www.facebook.com/plugins/video.php?href=" +
        encodeURIComponent(canonical) + "&show_text=false";
    }
    return "";
  }

  function load(card) {
    if (card.getAttribute("data-kpn-video-state")) return;
    var url = embedUrl(card);
    var facade = card.querySelector("[data-kpn-video-play]");
    var holder = card.querySelector("[data-kpn-video-player]");
    var fallback = card.querySelector("[data-kpn-video-fallback]");
    if (!url || !holder) {
      if (fallback) fallback.hidden = false;
      return;
    }
    card.setAttribute("data-kpn-video-state", "loading");
    var frame = document.createElement("iframe");
    frame.className = "kpn-video-frame";
    frame.title = facade ? facade.getAttribute("aria-label") || "Video player"
                         : "Video player";
    frame.src = url;
    frame.setAttribute("allow",
      "accelerometer; clipboard-write; encrypted-media; gyroscope; " +
      "picture-in-picture; web-share");
    frame.setAttribute("allowfullscreen", "");
    frame.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
    var settled = false;
    var timer = window.setTimeout(function () {
      if (settled) return;
      settled = true;
      card.setAttribute("data-kpn-video-state", "failed");
      if (fallback) fallback.hidden = false;
    }, 15000);
    frame.addEventListener("load", function () {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      card.setAttribute("data-kpn-video-state", "playing");
      if (fallback) fallback.hidden = true;
    });
    holder.appendChild(frame);
    holder.hidden = false;
    if (facade) facade.hidden = true;
    frame.focus({ preventScroll: true });
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-kpn-video-play]");
    if (!button) return;
    var card = button.closest("[data-kpn-video]");
    if (card) load(card);
  });
})();
