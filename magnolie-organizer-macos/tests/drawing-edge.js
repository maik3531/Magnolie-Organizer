// #458 · WKWebView.callAsyncJavaScript · isolated Mac render comparison.
// Inject both Mac projections first; only MagnolieZeichnen has connected-reset.json.
return (async () => {
  "use strict";
  const original = window.Reference458, candidate = window.MagnolieZeichnen;
  const body = document.body;
  let stage = "setup", incident = "";
  const check = (ok, reason) => {
    if (!ok) throw new Error(`#458 ${stage}: ${reason}`);
  };
  check(body && !body.hasChildNodes() && document.activeElement === body, "expected empty body");
  check(typeof original?.render === "function" && typeof candidate?.render === "function" &&
    original.render !== candidate.render, "independent renderers");
  const referenceRender = original.render, candidateRender = candidate.render;
  const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
  const record = event => { incident ||= event.type; };
  const listen = (target, method) => {
    for (const type of ["contextlost", "contextrestored"]) target[method](type, record);
  };
  const freeze = value => {
    if (value && typeof value === "object") {
      for (const child of Object.values(value)) freeze(child);
      Object.freeze(value);
    }
    return value;
  };
  function model(width, height, marker) {
    const strokes = [{
      tool: "pen", renderVersion: 4, color: "#326897", width: 4,
      points: [[.125, .125, .5], [.5, .5, 1], [.875, .875, .75]]
    }];
    if (marker) strokes.push(
      { tool: "highlighter", renderVersion: 4, color: "#ffcd32", width: 36,
        points: [[.125, .5, 1], [.875, .5, 1], [.375, .5, 1]] },
      { tool: "highlighter", renderVersion: 4, color: "#40cd94", width: 28,
        points: [[.375, .25, 1], [.5, .5, 1], [.625, .75, 1]] },
      { tool: "pen", renderVersion: 4, color: "#952055", width: 6,
        points: [[.125, .875, .75], [.5, .5, 1], [.875, .125, .5]] }
    );
    return freeze({ version: 4, width, height, autoSize: false, strokes });
  }

  const canvas = document.createElement("canvas");
  canvas.tabIndex = 0;
  canvas.style.cssText = "position:fixed;left:1px;top:1px;width:270px;height:118px;" +
    "display:block;visibility:visible;opacity:1;margin:0;padding:0;border:0";
  const observer = new MutationObserver(() => { incident ||= "unexpected DOM mutation"; });
  const cases = [];
  try {
    listen(canvas, "addEventListener");
    body.append(canvas);
    const ctx = canvas.getContext("2d");
    check(ctx, "2D context");
    canvas.focus({ preventScroll: true });
    const focus = document.hasFocus(), visibility = document.visibilityState;
    canvas.addEventListener("blur", record);
    document.addEventListener("visibilitychange", record);
    observer.observe(body, { childList: true, subtree: true, attributes: true, attributeOldValue: true });

    function connected(width, height) {
      check(!incident, incident);
      check(document.body === body && body.childNodes.length === 1 && body.firstChild === canvas &&
        canvas.isConnected && canvas.parentNode === body, "DOM identity");
      check(ctx.canvas === canvas && canvas.getContext("2d") === ctx, "context identity");
      check(canvas.width === width && canvas.height === height, "bitmap size");
      check(document.activeElement === canvas && document.hasFocus() === focus, "focus");
      const style = getComputedStyle(canvas), box = canvas.getBoundingClientRect();
      check(document.visibilityState === visibility && !canvas.hidden && style.visibility === "visible" &&
        style.display === "block" && style.opacity === "1", "visibility");
      check(box.left === 1 && box.top === 1 && box.width === 270 && box.height === 118 &&
        canvas.clientWidth === 270 && canvas.clientHeight === 118 &&
        style.width === "270px" && style.height === "118px", "CSS geometry");
    }

    // Observe real attribute writes without replacing native canvas setters.
    // On equality at least one axis must leave its final size and return.
    function checkReset(width, height, same) {
      const writes = observer.takeRecords();
      check(writes.every(m => m.target === canvas && m.type === "attributes" &&
        (m.attributeName === "width" || m.attributeName === "height")), "DOM mutation");
      if (same) {
        const axis = width === 1 && height !== 1 ? "height" : "width";
        const temporary = width === 1 && height === 1 ? "2" : "1";
        check(writes.some(m => m.attributeName === axis && m.oldValue === temporary), "missing size reset");
      }
    }

    await frame();
    connected(300, 150);
    for (const [width, height, marker] of [
      [1, 1, false], [1, 17, false], [19, 1, false], [300, 150, false],
      [540, 236, false], [540, 236, true]
    ]) {
      const label = `${width}x${height}${marker ? " marker" : " pen"}`;
      stage = label;
      const sheet = model(width, height, marker), json = JSON.stringify(sheet);
      const channelsPerComparison = width * height * 4;
      check(candidate.valid(sheet), "invalid model");
      let comparisons = 0;
      for (let pass = 1; pass <= 3; pass++) {
        stage = `${label} #${pass}`;
        const same = canvas.width === width && canvas.height === height;
        check(same === (pass > 1 || marker), "unexpected starting size");
        const fresh = document.createElement("canvas"), copy = freeze(JSON.parse(json));
        listen(fresh, "addEventListener");
        try {
          const ref = referenceRender(fresh, copy);
          check(ref && ref !== ctx && ref.canvas === fresh && !fresh.isConnected &&
            fresh.width === width && fresh.height === height, "reference bitmap/context");
          const expected = ref.getImageData(0, 0, width, height).data;
          const png = fresh.toDataURL("image/png");
          check(candidate.validImage(png) && expected.length === channelsPerComparison &&
            expected.some((v, i) => i % 4 === 3 && v > 0), "empty or invalid reference");
          check(!observer.takeRecords().length, "mutation before render");
          ctx.textAlign = "center";
          check(ctx.textAlign === "center", "context marker");
          check(candidateRender(canvas, sheet) === ctx, "returned context");
          checkReset(width, height, same);

          function compare(phase) {
            stage = `${label} #${pass} ${phase}`;
            connected(width, height);
            check(ctx.textAlign === "start", "context reset");
            check(window.Reference458 === original && original.render === referenceRender &&
              window.MagnolieZeichnen === candidate && candidate.render === candidateRender, "renderer identity");
            check(JSON.stringify(sheet) === json && JSON.stringify(copy) === json, "model changed");
            check(!fresh.isConnected && fresh.getContext("2d") === ref && ref.canvas === fresh &&
              fresh.width === width && fresh.height === height, "reference changed");
            const actual = ctx.getImageData(0, 0, width, height).data;
            const reread = ref.getImageData(0, 0, width, height).data;
            check(actual.length === channelsPerComparison && reread.length === channelsPerComparison, "RGBA length");
            for (let i = 0; i < channelsPerComparison; i++) {
              if (reread[i] !== expected[i]) check(false, `reference RGBA ${i}`);
              if (actual[i] !== expected[i]) check(false, `candidate RGBA ${i}`);
            }
            check(fresh.toDataURL("image/png") === png && canvas.toDataURL("image/png") === png, "PNG");
            check(!incident, incident);
          }
          compare("immediate");
          await frame();
          compare("frame");
          comparisons++;
        } finally {
          listen(fresh, "removeEventListener");
          fresh.remove();
        }
      }
      cases.push({ width, height, marker, comparisons, channelsPerComparison });
    }
    return { passed: true, cases };
  } catch (error) {
    if (error instanceof Error && error.message.startsWith("#458 ")) throw error;
    throw new Error(`#458 ${stage}: ${error?.name || "render failure"}`);
  } finally {
    observer.disconnect();
    document.removeEventListener("visibilitychange", record);
    canvas.removeEventListener("blur", record);
    listen(canvas, "removeEventListener");
    canvas.remove();
  }
})();
