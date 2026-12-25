// Runs the browser tests headless: node tests/run_browser_tests.cjs [path-to-chrome]
// Each page puts data-result="pass" or "fail" on <html> and its message in #result.
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const PAGES = ["round_viewer.html", "utility_export.html"];
const chrome = process.argv[2] || (process.platform === "win32"
  ? path.join(process.env.PROGRAMFILES, "Google/Chrome/Application/chrome.exe") : "chromium");
const profile = fs.mkdtempSync(path.join(__dirname, ".browser-test-"));
try {
  for (const page of PAGES) {
    const run = spawnSync(chrome, ["--headless=new", "--disable-gpu", "--no-first-run",
      "--allow-file-access-from-files", `--user-data-dir=${profile}`, "--virtual-time-budget=3000",
      "--window-size=1366,900", "--dump-dom", pathToFileURL(path.join(__dirname, page)).href],
      { encoding: "utf8", timeout: 30000 });
    if (run.error) throw run.error;
    const message = (run.stdout.match(/<div id="result">([^<]*)<\/div>/) || [])[1];
    const ok = run.status === 0 && run.stdout.includes('data-result="pass"');
    console.log(`${page}: ${message || run.stderr || "no result"}`);
    if (!ok) process.exitCode = 1;
  }
} finally {
  fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
}
