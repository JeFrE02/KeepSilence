import assert from "node:assert/strict";
import { test } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import { startOverlay } from "./app.ts";

test("без правил Hyprland окно не показывается: иначе оно забрало бы фокус", async () => {
  const overlay = await startOverlay({ KEEPSILENCE_UNMANAGED: "0" });
  try {
    overlay.backend.send({ type: "started", id: 1 });
    await sleep(500);
    assert.equal(await overlay.windowUp(), false);
  } finally {
    await overlay.close();
  }
});
