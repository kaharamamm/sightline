// Run with Node and Chrome: node tests/run_round_viewer.cjs [path-to-chrome] [screenshot-path]
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const chrome = process.argv[2] || (process.platform === "win32"
  ? path.join(process.env.PROGRAMFILES, "Google/Chrome/Application/chrome.exe") : "chromium");
const profile = fs.mkdtempSync(path.join(__dirname, ".viewer-test-"));
try {
  const args = ["--headless=new", "--disable-gpu", "--no-first-run", "--allow-file-access-from-files",
    `--user-data-dir=${profile}`, "--virtual-time-budget=3000", "--window-size=1366,900", "--dump-dom"];
  if (process.argv[3]) args.push(`--screenshot=${process.argv[3]}`);
  args.push(pathToFileURL(path.join(__dirname, "round_viewer.html")).href);
  const run = spawnSync(chrome, args, { encoding: "utf8", timeout: 30000 });
  if (run.error) throw run.error;
  const result = run.stdout.match(/<div id="result">([^<]*)<\/div>/);
  if (run.status !== 0 || !run.stdout.includes('data-result="pass"')) {
    throw new Error(result ? result[1] : run.stderr || "Browser returned no test result");
  }
  console.log(result[1]);
} finally {
  fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
}