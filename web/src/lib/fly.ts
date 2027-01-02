/** The picture of a dish flies from its card into the bar at the bottom. Only a flourish:
 *  nothing waits for it, and without animation it does not happen. */
export function flyToBar(button: Element) {
  const picture = button.closest("li, [data-dish-card]")?.querySelector<HTMLElement>("[data-dish]");
  const bar = document.querySelector("[data-cart]") ?? document.querySelector("[data-bar]");
  if (!picture || !bar || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const from = picture.getBoundingClientRect();
  const to = bar.getBoundingClientRect();
  const copy = picture.cloneNode(true) as HTMLElement;
  Object.assign(copy.style, {
    position: "fixed",
    left: `${from.left}px`,
    top: `${from.top}px`,
    width: `${from.width}px`,
    height: `${from.height}px`,
    margin: "0",
    zIndex: "60",
    pointerEvents: "none",
    borderRadius: "999px",
  });
  // An open sheet lies above the page, so the copy has to be inside it.
  (button.closest("dialog") ?? document.body).append(copy);
  const x = to.right - 90 - (from.left + from.width / 2);
  const y = to.top + to.height / 2 - (from.top + from.height / 2);
  copy
    .animate(
      [
        { transform: "none", opacity: 1, easing: "cubic-bezier(0.3, 0, 0.6, 1)" },
        { transform: `translate(${x * 0.45}px, ${y * 0.3 - 50}px) scale(0.7)`, opacity: 1, offset: 0.45 },
        { transform: `translate(${x}px, ${y}px) scale(0.12)`, opacity: 0.4 },
      ],
      { duration: 560, easing: "cubic-bezier(0.5, 0, 0.8, 0.6)" },
    )
    .finished.catch(() => {})
    .finally(() => copy.remove());
}
