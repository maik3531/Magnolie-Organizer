// #458 · WKWebView.callAsyncJavaScript · Mac projection of de4bf7e8d
return (async () => {
  "use strict";
  const drawing = window.MagnolieZeichnen;
  const width = 540, height = 236;
  const path = [
    [1/16, 3/4, .5], [1/8, 1/4, .75], [1/4, 5/8, 1],
    [3/8, 1/8, .625], [1/2, 7/8, .875], [5/8, 3/8, .5],
    [3/4, 3/4, 1], [7/8, 1/4, .75], [15/16, 5/8, .625]
  ];

  const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
  async function run(points, control = false) {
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
      require(typeof window.Reference458?.render === "function" &&
        window.Reference458.render !== drawing.render, "independent reference");
      const originalRender = window.Reference458.render;
      const reference = (target, json) => {
        require(window.Reference458.render === originalRender, "reference replaced");
        const copy = JSON.parse(json);
        const context = window.Reference458.render(target, copy);
        require(JSON.stringify(copy) === json, "reference model changed");
        return context;
      };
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
      const viewport = document.createElement("div");
      viewport.style.cssText = "position:fixed;top:0;left:0;width:272px;height:120px;padding:0;border:0";
      viewport.append(canvas);
      let clean, observer, observed = false, failed = false;
      try {
        stage = "attach";
        document.body.append(viewport);
        controller = drawing.attach(canvas, sheet, () => {}, () => {
          failed = true;
          throw new Error("controller failure");
        }, viewport);
        const ctx = canvas.getContext("2d");
        const read = () => ctx.getImageData(0, 0, width, height).data;
        // attach owns all primary canvas CSS. Check its actual centered layout
        // and the original DOM node and context, including after bitmap resets.
        const geometry = () => {
          require(!failed && viewport.isConnected && viewport.parentNode === document.body &&
            canvas.isConnected && canvas.parentNode === viewport &&
            viewport.querySelector("canvas") === canvas && ctx.canvas === canvas &&
            canvas.getContext("2d") === ctx, "primary connection/context");
          const box = viewport.getBoundingClientRect(), area = canvas.getBoundingClientRect();
          require(box.left === 0 && box.top === 0 && box.width === 272 && box.height === 120 &&
            viewport.clientWidth === 272 && viewport.clientHeight === 120 &&
            area.left === 1 && area.top === 1 && area.width === 270 && area.height === 118 &&
            canvas.clientWidth === 270 && canvas.clientHeight === 118 && dimensions(canvas) &&
            getComputedStyle(canvas).visibility === "visible", "primary geometry");
        };
        // The immediate sample and next frame must agree byte for byte.
        // Each post-action frame also supplies the state before the next action.
        const stable = async (rgba, url, json) => {
          geometry();
          require(JSON.stringify(sheet) === json, "immediate model");
          await frame();
          geometry();
          require(JSON.stringify(sheet) === json, "frame model");
          require(equal(rgba, read()), "frame RGBA");
          require(url === png(canvas), "frame PNG");
        };
        stage = "layout";
        observer = new ResizeObserver(entries => {
          if (entries.some(e => e.target === viewport && e.contentRect.width === 272 &&
            e.contentRect.height === 120)) observed = true;
        });
        observer.observe(viewport);
        await frame();
        await frame();
        require(observed && JSON.stringify(sheet) === before, "initial resize/model");
        geometry();
        const initial = read(), initialPng = png(canvas);

        // Separate 9,991-point control after the measured runs. No stroke, marker, Undo or Redo.
        if (control) {
          stage = "unmodified readback";
          const second = read(), secondPng = png(canvas);
          clean = document.createElement("canvas");
          clean.style.cssText = "position:fixed;left:0;top:120px;width:270px;height:118px;padding:0;border:0";
          document.body.append(clean);
          const direct = reference(clean, before);
          const cleanGeometry = () => {
            const box = clean.getBoundingClientRect();
            require(clean.isConnected && clean.parentNode === document.body &&
              direct.canvas === clean && clean.getContext("2d") === direct &&
              box.left === 0 && box.top === 120 && box.width === 270 && box.height === 118 &&
              dimensions(clean), "clean connection/context/geometry");
          };
          cleanGeometry();
          const firstRender = direct.getImageData(0, 0, width, height).data, firstPng = png(clean);
          const repeatModel = JSON.parse(before);
          const repeated = drawing.render(clean, repeatModel);
          require(repeated === direct && JSON.stringify(repeatModel) === before, "repeat context/model");
          cleanGeometry();
          const secondRender = repeated.getImageData(0, 0, width, height).data, repeatPng = png(clean);
          const backing = document.createElement("canvas");
          const copy = document.createElement("canvas");
          const ctxCopy = reference(backing, before);
          copy.width = width;
          copy.height = height;
          copy.getContext("2d").drawImage(backing, 0, 0);
          const afterCopy = ctxCopy.getImageData(0, 0, width, height).data, copyPng = png(backing);
          await stable(initial, initialPng, before);
          cleanGeometry();
          require(equal(secondRender, repeated.getImageData(0, 0, width, height).data) &&
            repeatPng === png(clean), "clean frame RGBA/PNG");
          return {
            points: sheet.strokes.reduce((n, s) => n + s.points.length, 0),
            controlModel: JSON.stringify(sheet) === before,
            rereadRGBA: equal(initial, second, "reread"), rereadPNG: initialPng === secondPng,
            directRGBA: equal(initial, firstRender, "direct"), directPNG: initialPng === firstPng,
            resetRGBA: equal(firstRender, secondRender, "reset"), resetPNG: firstPng === repeatPng,
            copiedRGBA: equal(firstRender, afterCopy, "copied"), copiedPNG: firstPng === copyPng,
            diffs, connectedStable: true
          };
        }

        stage = "stroke";
        await stable(initial, initialPng, before);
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
        geometry();
        await stable(read(), png(canvas), model);
        require(controller.isInteracting(), "preview ended before finish");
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
        stage = "finish frame";
        await stable(pixels, finishedPng, model);

        stage = "undo";
        controller.undo();
        const undoModel = controller.canRedo() && JSON.stringify(sheet) === before;
        const undone = read(), undonePng = png(canvas);
        const undoRGBA = equal(initial, undone, "undo");
        const undoPNG = initialPng === undonePng;
        const changedRGBA = !equal(pixels, undone);
        const changedPNG = finishedPng !== undonePng;
        stage = "undo frame";
        await stable(undone, undonePng, before);

        stage = "redo";
        controller.redo();
        const redoModel = !controller.canRedo() && controller.canUndo() &&
          JSON.stringify(sheet) === model;
        const redone = read(), redonePng = png(canvas);
        const redoRGBA = equal(pixels, redone, "redo");
        const redoPNG = finishedPng === redonePng;
        stage = "redo frame";
        await stable(redone, redonePng, model);

        stage = "JSON/render";
        const copy = JSON.parse(JSON.stringify(sheet));
        const replay = document.createElement("canvas");
        require(window.Reference458.render === originalRender, "reference replaced");
        const replayCtx = window.Reference458.render(replay, copy);
        const replayModel = JSON.stringify(copy) === model;
        const replayRGBA = equal(pixels, replayCtx.getImageData(0, 0, width, height).data, "replay");
        const replayPNG = finishedPng === png(replay);

        stage = "before JSON/render";
        const pre = JSON.parse(before);
        const fresh = document.createElement("canvas");
        const freshCtx = window.Reference458.render(fresh, pre);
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
          preModel, preInitialRGBA, preInitialPNG, preUndoRGBA, preUndoPNG, diffs,
          connectedStable: true
        };
      } finally {
        observer?.disconnect();
        try {
          controller?.destroy();
        } finally {
          clean?.remove();
          viewport.remove();
        }
      }
    } catch (error) {
      return { points: control ? points - path.length : points, error: `#458 ${points} points / ${stage}: ${error?.message || error?.name || String(error)}` };
    }
  }

  // Sequential fixtures: only one primary viewport at the origin at a time.
  const runs = [];
  for (const n of [25, 10000, 100000]) runs.push(await run(n));
  runs.push(await run(10000, true));
  return { width, height, strokePoints: path.length, runs };
})();
