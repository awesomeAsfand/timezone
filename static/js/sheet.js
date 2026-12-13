// Sheets: the menu, the planner's share sheet and its city settings. Each is a <dialog
// class="sheet">; on a phone (600px and narrower, site.css) it slides up from the bottom, and
// on a wider screen it is a box in the middle. This file opens and closes them for the whole
// site, so the planner's own script only opens its city settings itself.
//   - a button with data-sheet-open="<id>" opens that dialog, and data-focus="<id>" then
//     puts the focus in that field (the menu's search box, from the search icon);
//   - data-sheet-close closes the dialog it is in, and so does a tap on the dimmed page;
//   - on a phone, dragging the handle at the top down by more than 70px closes it.
// It also closes, on phones, the <details data-phone-closed> sections that a wide screen
// shows open (the home page's how-to).
(() => {
  const phone = matchMedia("(max-width: 600px)");

  document.addEventListener("click", (e) => {
    const opener = e.target.closest("[data-sheet-open]");
    if (opener) {
      const d = document.getElementById(opener.dataset.sheetOpen);
      if (d && !d.open) {
        d.showModal();
        const field = opener.dataset.focus && document.getElementById(opener.dataset.focus);
        if (field) field.focus();
      }
      return;
    }
    if (e.target.closest("[data-sheet-close]")) {
      e.target.closest("dialog")?.close();
      return;
    }
    // The dialog itself is hit only outside its content, on the dimmed backdrop.
    if (e.target.matches("dialog.sheet")) e.target.close();
  });

  let drag = null;
  document.addEventListener("pointerdown", (e) => {
    const grab = e.target.closest("dialog.sheet .grab");
    if (!grab || !phone.matches) return;
    const d = grab.closest("dialog");
    drag = { d, y: e.clientY, dy: 0 };
    d.style.transition = "none";
    grab.setPointerCapture(e.pointerId);
  });
  document.addEventListener("pointermove", (e) => {
    if (!drag) return;
    drag.dy = Math.max(0, e.clientY - drag.y);
    drag.d.style.transform = `translateY(${drag.dy}px)`;
  });
  const end = () => {
    if (!drag) return;
    const { d, dy } = drag;
    drag = null;
    d.style.transition = "";
    d.style.transform = "";
    if (dy > 70) d.close();
  };
  document.addEventListener("pointerup", end);
  document.addEventListener("pointercancel", end);

  document.addEventListener("DOMContentLoaded", () => {
    if (!phone.matches) return;
    for (const d of document.querySelectorAll("details[data-phone-closed]")) d.open = false;
  });
})();
