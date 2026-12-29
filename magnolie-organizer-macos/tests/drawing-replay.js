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

  function run(points, control = false) {
    let stage = "setup", controller;
    const require = (condition, name) => {
      if (!condition) throw new Error(name);
    };
    const dimensions = canvas => canvas.width === width && canvas.height === height;
    const png = canvas => {
      require(dimensions(canvas), "dimensions");
      const url = canvas.toDataURL("image/png");
      require(drawing.validImage(url), "invalid PNG");
      return url;
    };
    const diffs = {};
    const equal = (a, b, key) => {
      require(a.length === width * height * 4 && b.length === a.length, "RGBA length");
      let changedChannels = 0, maxDelta = 0;
      const channels = [0, 0, 0, 0];
      let left = width, top = height, right = -1, bottom = -1;
      for (let i = 0; i < a.length; i++) {
        if (a[i] === b[i]) continue;
        if (!key) return false; // Finish vs Undo only needs a visible change.
        changedChannels++; channels[i % 4]++;
        maxDelta = Math.max(maxDelta, Math.abs(a[i] - b[i]));
        const pixel = i >>> 2, x = pixel % width, y = Math.floor(pixel / width);
        left = Math.min(left, x); top = Math.min(top, y);
        right = Math.max(right, x); bottom = Math.max(bottom, y);
      }
      if (key) diffs[key] = { changedChannels, maxDelta, channels,
        bounds: changedChannels ? [left, top, right, bottom] : null };
      return changedChannels === 0;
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

        // Separate 9,991-point control after the measured runs. No stroke, marker, Undo or Redo.
        if (control) {
          stage = "unmodified readback";
          const second = read(), secondPng = png(canvas);
          const clean = document.createElement("canvas");
          const direct = drawing.render(clean, JSON.parse(before));
          const firstRender = direct.getImageData(0, 0, width, height).data, firstPng = png(clean);
          const repeated = drawing.render(clean, JSON.parse(before));
          const secondRender = repeated.getImageData(0, 0, width, height).data, repeatPng = png(clean);
          const backing = document.createElement("canvas");
          const copy = document.createElement("canvas");
          const ctxCopy = drawing.render(backing, JSON.parse(before));
          copy.width = width;
          copy.height = height;
          copy.getContext("2d").drawImage(backing, 0, 0);
          const afterCopy = ctxCopy.getImageData(0, 0, width, height).data, copyPng = png(backing);
          return {
            points: sheet.strokes.reduce((n, s) => n + s.points.length, 0),
            controlModel: JSON.stringify(sheet) === before,
            rereadRGBA: equal(initial, second, "reread"), rereadPNG: initialPng === secondPng,
            directRGBA: equal(initial, firstRender, "direct"), directPNG: initialPng === firstPng,
            resetRGBA: equal(firstRender, secondRender, "reset"), resetPNG: firstPng === repeatPng,
            copiedRGBA: equal(firstRender, afterCopy, "copied"), copiedPNG: firstPng === copyPng,
            diffs
          };
        }

        stage = "stroke";
        require(controller.begin(...path[0], "pen"), "begin");
        for (const point of path.slice(1)) controller.move(...point);
        const stroke = sheet.strokes[rows];
        const strokeOK = controller.isInteracting() && drawing.valid(sheet) &&
          sheet.strokes.length === rows + 1 && stroke.tool === "pen" &&
          JSON.stringify(stroke.points) === JSON.stringify(path) &&
          sheet.strokes.reduce((n, s) => n + s.points.length, 0) === points;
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
        const canonical = ctx.textAlign === "start" && !controller.isInteracting() &&
          controller.canUndo() && !controller.canRedo();
        const finishModel = JSON.stringify(sheet) === model;
        const finishedPng = png(canvas);

        stage = "undo";
        controller.undo();
        const undoModel = controller.canRedo() && JSON.stringify(sheet) === before;
        const undone = read(), undonePng = png(canvas);
        const undoRGBA = equal(initial, undone, "undo");
        const undoPNG = initialPng === undonePng;
        const changedRGBA = !equal(pixels, undone);
        const changedPNG = finishedPng !== undonePng;

        stage = "redo";
        controller.redo();
        const redoModel = !controller.canRedo() && controller.canUndo() &&
          JSON.stringify(sheet) === model;
        const redoRGBA = equal(pixels, read(), "redo");
        const redoPNG = finishedPng === png(canvas);

        stage = "JSON/render";
        const copy = JSON.parse(JSON.stringify(sheet));
        const replay = document.createElement("canvas");
        const replayCtx = drawing.render(replay, copy);
        const replayModel = JSON.stringify(copy) === model;
        const replayRGBA = equal(pixels, replayCtx.getImageData(0, 0, width, height).data, "replay");
        const replayPNG = finishedPng === png(replay);

        stage = "before JSON/render";
        const pre = JSON.parse(before);
        const fresh = document.createElement("canvas");
        const freshCtx = drawing.render(fresh, pre);
        const preModel = JSON.stringify(pre) === before;
        const freshPixels = freshCtx.getImageData(0, 0, width, height).data;
        const freshPng = png(fresh);
        const preInitialRGBA = equal(initial, freshPixels, "preInitial");
        const preInitialPNG = initialPng === freshPng;
        const preUndoRGBA = equal(undone, freshPixels, "preUndo");
        const preUndoPNG = undonePng === freshPng;
        stage = "destroy";
        return {
          points, finishMs, finishReadbackMs, strokeOK, canonical, finishModel,
          undoModel, undoRGBA, undoPNG, changedRGBA, changedPNG,
          redoModel, redoRGBA, redoPNG, replayModel, replayRGBA, replayPNG,
          preModel, preInitialRGBA, preInitialPNG, preUndoRGBA, preUndoPNG, diffs
        };
      } finally {
        controller?.destroy();
      }
    } catch (error) {
      return { points: control ? points - path.length : points, error: `#458 ${points} points / ${stage}: ${error?.message || error?.name || String(error)}` };
    }
  }

  return { width, height, strokePoints: path.length, runs: [25, 10000, 100000].map(n => run(n)).concat(run(10000, true)) };
})();
