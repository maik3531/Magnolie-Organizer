// #458 · WKWebView.callAsyncJavaScript · Mac projection of de4bf7e8d
return (() => {
  "use strict";
  const drawing = window.MagnolieZeichnen;
  const width = 540, height = 236;
  const path = [
    [1/16, 3/4, .5], [1/8, 1/4, .75], [1/4, 5/8, 1],
    [3/8, 1/8, .625], [1/2, 7/8, .875], [5/8, 3/8, .5],
    [3/4, 3/4, 1], [7/8, 1/4, .75], [15/16, 5/8, .625]
  ];

  function run(points) {
    let stage = "setup", controller;
    const require = (condition, name) => {
      if (!condition) throw new Error(name);
      return true;
    };
    const dimensions = canvas => canvas.width === width && canvas.height === height;
    const png = canvas => {
      require(dimensions(canvas), "dimensions");
      const url = canvas.toDataURL("image/png");
      require(drawing.validImage(url), "invalid PNG");
      return url;
    };
    const equal = (a, b) => {
      require(a.length === width * height * 4 && b.length === a.length, "RGBA length");
      for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
      return true;
    };

    try {
      require(drawing && points <= drawing.MAX_POINTS, "drawing API or point limit");
      const sheet = Object.assign(drawing.create(), { width, height, autoSize: false });
      const rows = Math.ceil((points - path.length) / 512);
      require(rows + 1 <= drawing.MAX_STROKES, "stroke limit");
      for (let row = 0; row < rows; row++) {
        const n = Math.min(512, points - path.length - row * 512);
        const y = (row + 1) / (rows + 1);
        sheet.strokes.push({
          tool: "pen", color: "#326897", width: 1.5, renderVersion: 4,
          points: Array.from({ length: n }, (_, i) => [
            .04 + .92 * i / (n - 1), y + .002 * Math.sin(i / 12), .75
          ])
        });
      }
      require(drawing.valid(sheet), "invalid initial model");
      const before = JSON.stringify(sheet);
      const canvas = document.createElement("canvas");
      try {
        stage = "attach";
        controller = drawing.attach(canvas, sheet, () => {}, () => {
          throw new Error("controller failure");
        });
        const ctx = canvas.getContext("2d");
        const read = () => ctx.getImageData(0, 0, width, height).data;
        const initial = read(), initialPng = png(canvas);

        stage = "stroke";
        require(controller.begin(...path[0], "pen"), "begin");
        for (const point of path.slice(1)) controller.move(...point);
        const stroke = sheet.strokes[rows];
        const strokeOK = require(controller.isInteracting() && drawing.valid(sheet) &&
          sheet.strokes.length === rows + 1 && stroke.tool === "pen" &&
          JSON.stringify(stroke.points) === JSON.stringify(path) &&
          sheet.strokes.reduce((n, s) => n + s.points.length, 0) === points, "active pen stroke");
        const model = JSON.stringify(sheet);

        // Flush the preview first. The projected finish calls render(), which
        // resets the context by assigning canvas.width/height, even at 1:1.
        stage = "preview";
        read();
        ctx.textAlign = "center";
        require(ctx.textAlign === "center", "context marker");
        stage = "finish/readback";
        const start = performance.now();
        controller.finish();
        const finished = performance.now();
        const pixels = read();
        const readBack = performance.now();
        const finishMs = finished - start, finishReadbackMs = readBack - start;
        require(Number.isFinite(finishReadbackMs) && finishReadbackMs >= finishMs && finishMs >= 0, "clock");
        const canonical = require(ctx.textAlign === "start" && !controller.isInteracting() &&
          controller.canUndo() && !controller.canRedo(), "canonical redraw");
        const finishModel = require(JSON.stringify(sheet) === model, "model");
        const finishedPng = png(canvas);

        stage = "undo";
        controller.undo();
        const undoModel = require(controller.canRedo() && JSON.stringify(sheet) === before, "model");
        const undone = read(), undonePng = png(canvas);
        const undoRGBA = require(equal(initial, undone), "initial RGBA");
        const undoPNG = require(initialPng === undonePng, "initial PNG");
        const changedRGBA = require(!equal(pixels, undone), "unchanged RGBA");
        const changedPNG = require(finishedPng !== undonePng, "unchanged PNG");

        stage = "redo";
        controller.redo();
        const redoModel = require(!controller.canRedo() && controller.canUndo() &&
          JSON.stringify(sheet) === model, "model");
        const redoRGBA = require(equal(pixels, read()), "RGBA");
        const redoPNG = require(finishedPng === png(canvas), "PNG");

        stage = "JSON/render";
        const copy = JSON.parse(JSON.stringify(sheet));
        const replay = document.createElement("canvas");
        const replayCtx = drawing.render(replay, copy);
        const replayModel = require(JSON.stringify(copy) === model, "model");
        const replayRGBA = require(equal(pixels, replayCtx.getImageData(0, 0, width, height).data), "RGBA");
        const replayPNG = require(finishedPng === png(replay), "PNG");
        stage = "destroy";
        return {
          points, finishMs, finishReadbackMs, strokeOK, canonical, finishModel,
          undoModel, undoRGBA, undoPNG, changedRGBA, changedPNG,
          redoModel, redoRGBA, redoPNG, replayModel, replayRGBA, replayPNG
        };
      } finally {
        controller?.destroy();
      }
    } catch (error) {
      throw new Error(`#458 ${points} points / ${stage}: ${error.message || error.name}`);
    }
  }

  return { width, height, strokePoints: path.length, runs: [25, 10000, 100000].map(run) };
})();
