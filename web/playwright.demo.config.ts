import tests from "./playwright.config";

/** Records the demo film on the same made-up restaurant as the tests: `make demo`. */
const film = { ...tests, testDir: "./demo", outputDir: "./.demo/parts", timeout: 180_000 };

export default film;
