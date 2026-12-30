// Save only the visible plot. The source path, other tabs and hidden arrays
// stay out of this image. Copy styles before detaching the SVG from its theme.
async function saveTransformFigure(area, p, g, title, label, legend) {
  const svg = area.querySelector(".e-tf-figure svg");
  const source = area.querySelector(".e-tf-figure canvas");
  const readout = area.querySelector(".e-tf-readout").innerText.replace(/\s+/g, " ");
  const theme = getComputedStyle(area);
  const clone = svg.cloneNode(true);
  const nodes = svg.querySelectorAll("*");
  clone.querySelectorAll("*").forEach((el, i) => {
    const css = getComputedStyle(nodes[i]);
    for (const key of [
      "fill",
      "stroke",
      "stroke-width",
      "font-size",
      "font-family",
      "font-weight",
      "opacity",
    ]) {
      el.setAttribute(key, css.getPropertyValue(key));
    }
  });
  clone.setAttribute("viewBox", [0, 0, g.width, g.height].join(" "));
  clone.setAttribute("width", 2 * g.width);
  clone.setAttribute("height", 2 * g.height);
  const w = Math.max(560, g.width + 40),
    h = g.height + (source ? 164 : 132);
  const canvas = document.createElement("canvas");
  canvas.width = w * 2;
  canvas.height = h * 2;
  const ctx = canvas.getContext("2d");
  ctx.scale(2, 2);
  ctx.fillStyle = theme.getPropertyValue("--paper");
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = theme.getPropertyValue("--ink");
  ctx.font = '600 17px system-ui, "Microsoft YaHei"';
  ctx.fillText(title + "  ·  " + p.title, 20, 29, w - 40);
  ctx.font = '13px system-ui, "Microsoft YaHei"';
  ctx.fillStyle = theme.getPropertyValue("--sub");
  ctx.fillText(label, 20, 53, w - 40);
  const left = (w - g.width) / 2,
    top = 65;
  if (source) {
    ctx.drawImage(source, left + g.left, top + g.top, g.right - g.left, g.bottom - g.top);
    const ramp = ctx.createLinearGradient(20, 0, 160, 0);
    tfPalette.forEach((c, i) => ramp.addColorStop(i / (tfPalette.length - 1), c));
    ctx.fillStyle = ramp;
    ctx.fillRect(20, h - 83, 140, 10);
    ctx.fillStyle = theme.getPropertyValue("--sub");
    ctx.fillText(legend, 170, h - 73, w - 190);
  }
  ctx.fillText("光标   " + readout, 20, h - 42, w - 40);
  ctx.fillText(
    "BrainVela Studio   ·   当前视图" + (p.reduced ? "   ·   图形已抽样，完整系数见 NPZ" : ""),
    20,
    h - 17,
    w - 40,
  );
  const xml = new XMLSerializer().serializeToString(clone);
  const image = new Image();
  image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(xml);
  await image.decode();
  ctx.drawImage(image, left, top, g.width, g.height);
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("PNG 编码失败");
  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = "EEG-" + title.split(" ")[0] + "-" + p.kind + ".png";
    link.click();
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }
}
