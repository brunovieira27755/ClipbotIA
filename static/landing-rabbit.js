/* One decorative run ending precisely on the landing header logo. */
(() => {
  "use strict";
  const target = document.getElementById("rabbit-brand-target");
  const badge = target?.querySelector("img");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (!badge || reduced.matches || location.hash || window.scrollY > 8 ||
      document.visibilityState === "hidden" || !Element.prototype.animate) return;

  function run() {
    if (!badge.naturalWidth || reduced.matches || window.scrollY > 8 ||
        document.visibilityState === "hidden" || !target.getClientRects().length) return;
    const logo = target.getBoundingClientRect();
    const size = Math.round(Math.max(42, Math.min(62, window.innerWidth * .093)));
    const homeX = logo.left + (logo.width - size) / 2;
    const homeY = logo.top + (logo.height - size) / 2;
    const right = Math.round(window.innerWidth - size - (window.innerWidth < 600 ? 10 : 22));
    const startY = Math.min(window.innerHeight * .49, logo.bottom + (window.innerWidth < 600 ? 122 : 150));
    const dx = Math.max(0, right - homeX);
    const y = startY - homeY;
    const runner = document.createElement("div");
    runner.className = "rabbit-runner";
    runner.setAttribute("aria-hidden", "true");
    runner.style.setProperty("--rabbit-size", size + "px");
    const mark = document.createElement("img");
    mark.src = badge.currentSrc || badge.src; mark.alt = ""; mark.draggable = false;
    runner.append(mark); document.body.append(runner);
    const frame = (offset, x, top, stretch, squash, tilt, opacity) => ({
      offset, transform: `translate3d(${x}px,${top}px,0) rotate(${tilt}deg) scale(${stretch},${squash})`, opacity,
      easing: "ease-in-out"
    });
    const scale = logo.width / size;
    const animation = runner.animate([
      frame(0, right, startY, .8, .8, -10, 0),
      frame(.14, homeX + dx*.94, homeY+y*.88, 1.1, .91, -14, 1),
      frame(.27, homeX + dx*.8, homeY+y*.54-13, .95, 1.05, -20, 1),
      frame(.42, homeX + dx*.65, homeY+y*.44, 1.08, .88, 6, 1),
      frame(.58, homeX + dx*.46, homeY+y*.15-11, .94, 1.05, -14, 1),
      frame(.73, homeX + dx*.28, homeY+y*.15, 1.08, .88, 8, 1),
      frame(.87, homeX + dx*.12, homeY-10, .91, .96, -8, 1),
      frame(1, homeX, homeY, scale, scale, 0, 1),
    ], {duration: 1220, fill: "forwards"});
    const turn = mark.animate([
      {offset:0,transform:"scaleX(-1)"}, {offset:.89,transform:"scaleX(-1)"},
      {offset:1,transform:"scaleX(1)"},
    ], {duration:1220,fill:"forwards"});
    const stop = () => animation.cancel();
    const onMotionChange = () => { if (reduced.matches) stop(); };
    const clean = () => {
      turn.cancel();
      runner.remove();
      window.removeEventListener("scroll",stop);
      window.removeEventListener("resize",stop);
      window.removeEventListener("pagehide",stop);
      reduced.removeEventListener?.("change",onMotionChange);
    };
    animation.onfinish = () => {
      clean();
      target.animate([{transform:"scale(1)"},{transform:"scale(1.12)"},{transform:"scale(1)"}],
        {duration:260,easing:"ease-out"});
    };
    animation.oncancel = clean;
    window.addEventListener("scroll",stop,{passive:true,once:true});
    window.addEventListener("resize",stop,{once:true});
    window.addEventListener("pagehide",stop,{once:true});
    reduced.addEventListener?.("change",onMotionChange);
  }

  if (badge.complete) run();
  else badge.addEventListener("load",run,{once:true});
})();
