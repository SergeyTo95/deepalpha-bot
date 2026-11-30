import assert from "node:assert/strict";
import test from "node:test";
import {externalModelMessages} from "../external-models.mjs";

test("external chat sends only recent text and strips local message metadata", () => {
  const messages = Array.from({length: 40}, (_, i) => ({
    role: i % 2 ? "assistant" : "user", content: "previous", id: i,
  }));
  messages.push({role: "assistant", content: "failed", failed: true},
    {role: "user", content: "newest", requestId: "local-only"});
  const result = externalModelMessages(messages);
  assert.equal(result.length, 32);
  assert.deepEqual(result.at(-1), {role: "user", content: "newest"});
  assert.ok(result.every(item => !("id" in item) && item.content !== "failed"));
});

test("external chat keeps a bounded tail and refuses oversized new input", () => {
  const user = {role: "user", content: "message"};
  assert.deepEqual(externalModelMessages([{role: "assistant", content: "x".repeat(32000)}, user]), [user]);
  assert.throws(() => externalModelMessages([{...user, content: "x".repeat(32001)}]));
});
