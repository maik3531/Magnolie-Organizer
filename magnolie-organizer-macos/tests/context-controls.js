// #458 · WKWebView.callAsyncJavaScript · 024dae294 drawing-replay.js, before the gesture
return (() => {
  "use strict";
  const drawing = window.MagnolieZeichnen;
  const width = 540, height = 236, points = 10000 - 9;
  const sheet = Object.assign(drawing.create(), { width, height, autoSize: false });
  const rows = Math.ceil(points / 512);
  for (let row = 0; row < rows; row++) {
    const n = Math.min(512, points - row * 512);
    const y = (row + 1) / (rows + 1);
    sheet.strokes.push({
      tool: "pen", color: "#326897", width: 1.5, renderVersion: 4,
      points: Array.from({ length: n }, (_, i) => [
        .04 + .92 * i / (n - 1), y + .002 * Math.sin(i / 12), .75
      ])
    });
  }
  if (!drawing.valid(sheet) || sheet.strokes.reduce((n, s) => n + s.points.length, 0) !== points)
    throw Error("#458 invalid 9991-point fixture");
  const before = JSON.stringify(sheet);

  function render(canvas, model, rgba = true, png = true) {
    const ctx = drawing.render(canvas, model);
    if (canvas.width !== width || canvas.height !== height) throw Error("bitmap dimensions");
    const pixels = rgba ? ctx.getImageData(0, 0, width, height).data : null;
    if (rgba && pixels.length !== width * height * 4) throw Error("RGBA length");
    const url = png ? canvas.toDataURL("image/png") : null;
    if (png && !drawing.validImage(url)) throw Error("invalid PNG");
    return { pixels, url };
  }

  function compare(a, b) {
    const pngEqual = a.url === null || b.url === null ? null : a.url === b.url;
    if (a.pixels === null || b.pixels === null)
      return { changedChannels: null, maxDelta: null, pngEqual };
    let changedChannels = 0, maxDelta = 0;
    for (let i = 0; i < a.pixels.length; i++) {
      const delta = Math.abs(a.pixels[i] - b.pixels[i]);
      if (delta) { changedChannels++; maxDelta = Math.max(maxDelta, delta); }
    }
    return { changedChannels, maxDelta, pngEqual };
  }

  const reference = render(document.createElement("canvas"), JSON.parse(before));
  function run(name, firstRGBA, firstPNG) {
    let stage = "context";
    try {
      const canvas = document.createElement("canvas");
      const model = JSON.parse(before);
      if (name === "willReadFrequently" && !canvas.getContext("2d", { willReadFrequently: true }))
        throw Error("2D context unavailable");
      stage = "first";
      const first = render(canvas, model, firstRGBA, firstPNG);
      stage = "second";
      const second = render(canvas, model);
      stage = "third";
      const third = render(canvas, model);
      stage = "compare";
      const reported = canvas.getContext("2d").getContextAttributes?.()?.willReadFrequently;
      return {
        modelEqual: JSON.stringify(model) === before,
        reportedWillReadFrequently: typeof reported === "boolean" ? reported : null,
        firstSecond: compare(first, second),
        firstThird: compare(first, third),
        secondThird: compare(second, third),
        refFirst: compare(reference, first),
        refSecond: compare(reference, second),
        refThird: compare(reference, third)
      };
    } catch (error) {
      return { error: `${stage}: ${String(error?.message || error?.name || "failure").slice(0, 120)}` };
    }
  }

  return { width, height, points, variants: {
    standard: run("standard", true, true),
    willReadFrequently: run("willReadFrequently", true, true),
    noReadback: run("noReadback", false, false),
    getImageDataOnly: run("getImageDataOnly", true, false),
    pngOnly: run("pngOnly", false, true)
  } };
})();
