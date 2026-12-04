// Wipe the e2e data dir so every e2e run starts from an empty database.
import { rmSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const dir = join(dirname(fileURLToPath(import.meta.url)), ".data");
rmSync(dir, { recursive: true, force: true });
mkdirSync(join(dir, "data"), { recursive: true });
mkdirSync(join(dir, "runs"), { recursive: true });
console.log(`e2e data reset: ${dir}`);
