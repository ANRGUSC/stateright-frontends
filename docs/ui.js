const field = document.getElementById("q");
const hits = document.getElementById("hits");
const toggle = document.getElementById("toggle");
const menu = document.getElementById("menu");
toggle.onclick = () => {
  toggle.setAttribute("aria-expanded", menu.classList.toggle("open"));
};
function search() {
  hits.replaceChildren();
  const words = field.value.trim().toLowerCase().split(/\s+/);
  hits.hidden = !words[0];
  if (hits.hidden) return;
  const found = entries
    .map(([name, url, body]) => {
      const title = name.toLowerCase();
      const all = title + " " + body.toLowerCase();
      return {
        name,
        url,
        score: words.every((w) => all.includes(w))
          ? 1 + words.filter((w) => title.includes(w)).length
          : 0,
      };
    })
    .filter((item) => item.score)
    .sort((x, y) => y.score - x.score)
    .slice(0, 10);
  for (const item of found) {
    const a = document.createElement("a");
    a.textContent = item.name;
    a.href = item.url;
    hits.append(a);
  }
  if (!found.length)
    hits.textContent = "No matches. Try fairness, commit or Go.";
}
field.oninput = field.onfocus = search;
field.onkeydown = (e) => {
  if (e.key === "Enter" && !hits.hidden) hits.querySelector("a")?.click();
  if (e.key === "ArrowDown") hits.querySelector("a")?.focus();
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    hits.hidden = true;
    field.blur();
  }
  if (e.key === "/" && e.target !== field) {
    e.preventDefault();
    field.focus();
  }
});
document.addEventListener("click", (e) => {
  if (!e.target.closest("#search")) hits.hidden = true;
});
for (const area of document.querySelectorAll(".codehilite")) {
  const button = document.createElement("button");
  button.textContent = "Copy";
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(
        area.querySelector("pre").textContent,
      );
      button.textContent = "Copied";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(area.querySelector("pre"));
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent = "Selected";
    }
    setTimeout(() => (button.textContent = "Copy"), 1800);
  };
  area.prepend(button);
}
