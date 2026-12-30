"use strict";

// GitHub Pages demo: runs the app's own Python in the browser and answers app.js's API calls.
(() => {
  const VERSION = "314.0.8";
  const BASE = `https://cdn.jsdelivr.net/pyodide/v${VERSION}/full/`;
  const INTEGRITY = "sha384-0Tw0jFeRF+UzB1HbzjzDi5ZNMyMclQPHmYkEquv9V+lAj/rZBHxu1c35Uq28kDPo";

  function loadScript() {
    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      Object.assign(script, {
        src: `${BASE}pyodide.js`, integrity: INTEGRITY, crossOrigin: "anonymous",
        onload: resolve, onerror: () => reject(new Error("Pyodide did not load")),
      });
      document.head.append(script);
    });
  }

  async function start() {
    const [bundle] = await Promise.all([
      fetch("bundle.zip").then((r) => {
        if (!r.ok) throw new Error("bundle.zip did not load");
        return r.arrayBuffer();
      }),
      loadScript(),
    ]);
    const py = await globalThis.loadPyodide({ indexURL: BASE });
    await py.loadPackage("pydantic", { messageCallback: () => {} });
    py.unpackArchive(bundle, "zip", { extractDir: "/srv" });
    py.runPython("import sys; sys.path.insert(0, '/srv')");
    return py.pyimport("app.browser").handle;
  }

  const ready = start();
  const status = document.getElementById("demo-status");
  ready.then(
    () => { status.textContent = "Ready. Everything runs in your browser, so your questions stay on your device."; },
    (error) => {
      console.error(error);
      status.textContent = "The demo could not load. Check your connection and refresh the page.";
    },
  );

  window.localApi = async (path, options) => {
    let handle;
    try {
      handle = await ready;
    } catch {
      throw new Error("The demo could not load. Refresh the page to try again.");
    }
    const reply = JSON.parse(handle(path, options.body));
    if (reply.error) throw new Error(reply.error);
    return reply.ok;
  };
})();
