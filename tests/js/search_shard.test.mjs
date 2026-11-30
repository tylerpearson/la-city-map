import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { searchShard } from "../../site/js/data.js";

const cases = JSON.parse(readFileSync(new URL("../fixtures/shard_cases.json", import.meta.url)));
for (const [input, names, expected] of cases) {
  test(`searchShard(${JSON.stringify(input)}, ${JSON.stringify(names)})`, () =>
    assert.equal(searchShard(input, new Set(names)), expected));
}
