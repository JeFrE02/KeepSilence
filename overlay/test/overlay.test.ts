import assert from "node:assert/strict";
import { after, before, beforeEach, test } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import { LONG_PHRASE, PHRASE, words } from "../fake/speech.ts";
import type { UiEvent, Word } from "../src/protocol.ts";
import { ETHEREAL, startOverlay } from "./app.ts";

const CLEAN = PHRASE.split(" ").filter((w) => !/^(ээ+|эм+),?$/i.test(w)).join(" ");
const LINE = 19;

let overlay: Awaited<ReturnType<typeof startOverlay>>;
let id = 0;
before(async () => (overlay = await startOverlay()));
after(() => overlay.close());
beforeEach(() => id++);

const send = (event: UiEvent) => overlay.backend.send(event);

async function record(draft?: Word[]) {
  send({ type: "started", id });
  if (draft) send({ type: "draft", id, words: draft });
  await overlay.untilWindow(true);
  return overlay.until("запись", (s) => s.phase === "recording" && s.opacity === 1);
}

const hide = async () => {
  send({ type: "empty", id });
  await overlay.untilWindow(false);
};

test("до первой Записи ничего не видно", async () => {
  assert.equal(await overlay.windowUp(), false);
});

test("с началом Записи появляется Окошко с белой светящейся плашкой времени", async () => {
  await record();
  const seen = await overlay.until("белая плашка", (s) => s.chipFill === "rgb(255, 235, 222)" && s.chipGlows);
  assert.equal(seen.chip, "0:00");
  assert.equal(seen.chars, 0);
  send({ type: "level", id, level: 0.8 });
  await overlay.until("время идёт", (s) => s.chip === "0:01", 2000);
  await hide();
});

test("виден Черновик и число знаков в нём", async () => {
  await record(words("давай добавим тесты"));
  const seen = await overlay.until("черновик", (s) => s.text === "давай добавим тесты");
  assert.equal(seen.chars, "давай добавим тесты".length);
  send({ type: "draft", id, words: words("давай напишем тесты сегодня") });
  await overlay.until("исправленный черновик", (s) => s.text === "давай напишем тесты сегодня");
  await hide();
});

test("на длинной речи Окошко не растёт и показывает свежий хвост", async () => {
  const long = words(`начало ${LONG_PHRASE} конец`);
  await record(long);
  const seen = await overlay.until("хвост", (s) => s.text.endsWith("конец"));
  assert.equal(seen.textHeight, 2 * LINE);
  assert.ok(!seen.text.includes("начало"));
  assert.equal(seen.chars, long.map((w) => w.text).join(" ").length);
  await hide();
});

test("молчащий микрофон: жёлтая надпись вместо текста, со звуком текст возвращается", async () => {
  await record(words("было сказано"));
  send({ type: "silent", id, silent: true });
  const silent = await overlay.until("надпись", (s) => s.message === "микрофон молчит");
  assert.equal(silent.text, "");
  assert.equal(silent.messageColor, "rgb(233, 187, 79)");
  send({ type: "silent", id, silent: false });
  await overlay.until("текст снова", (s) => s.message === "" && s.text === "было сказано");
  await hide();
});

test("при распознавании плашка гаснет, а время застывает", async () => {
  await record(words("раз два"));
  await sleep(1100);
  send({ type: "recognizing", id });
  const seen = await overlay.until("распознавание", (s) => s.phase === "recognizing" && !s.chipGlows);
  assert.equal(seen.chip, "0:01");
  await sleep(1100);
  assert.equal((await overlay.look()).chip, "0:01");
  assert.equal((await overlay.look()).text, "раз два");
  await hide();
});

test("в конце Звуки-паразиты загораются и исчезают, плашка считает их, и Окошко скрывается", async () => {
  await record(words(PHRASE));
  send({ type: "recognizing", id });
  const from = Date.now();
  send({ type: "done", id, words: words(PHRASE) });
  const start = await overlay.until("конец", (s) => s.phase === "done");
  assert.equal(start.chars, PHRASE.length);
  assert.equal(start.chip, "−0");
  assert.ok(start.chipGlows);
  await overlay.until("первый звук горит красным", (s) => s.redWords.includes("эээ,"), 1500);
  const clean = await overlay.until("всё убрано", (s) => s.chars === CLEAN.length && s.chip === "−3", 4500);
  assert.ok(clean.text && CLEAN.endsWith(clean.text), `видно «${clean.text}»`);
  await overlay.untilWindow(false, 5000);
  const lived = Date.now() - from;
  assert.ok(lived > 800 && lived < 1600, `Окошко скрылось через ${lived} мс`);
});

test("Расшифровка из одних звуков исчезает целиком", async () => {
  await record();
  send({ type: "done", id, words: words("Эээ, эм.") });
  await overlay.until("пусто", (s) => s.chars === 0 && s.chip === "−2" && s.text === "", 4000);
  await overlay.untilWindow(false, 5000);
});

test("длинная Расшифровка не раскрывается: те же две строки с концом текста", async () => {
  const long = words(`начало ${LONG_PHRASE} конец`);
  await record(long);
  send({ type: "done", id, words: long });
  await overlay.until("конец", (s) => s.phase === "done" && s.text.endsWith("конец"), 1000);
  for (let i = 0; i < 3; i++) {
    const seen = await overlay.look();
    assert.equal(seen.textHeight, 2 * LINE);
    assert.ok(seen.text.endsWith("конец"));
    await sleep(100);
  }
  await overlay.until("убраны все звуки", (s) => s.chip === "−12", 2000);
  await overlay.untilWindow(false, 3000);
});

test("ошибка: красная надпись, через четыре секунды Окошко скрывается", async () => {
  await record(words("что-то было"));
  send({ type: "recognizing", id });
  const from = Date.now();
  send({ type: "error", id, message: "не распознано · запись сохранена" });
  const seen = await overlay.until("ошибка", (s) => s.message === "не распознано · запись сохранена" && !s.chipGlows);
  assert.equal(seen.messageColor, "rgb(237, 91, 90)");
  assert.equal(seen.text, "");
  assert.equal(seen.chars, 0);
  await overlay.untilWindow(false, 5000);
  assert.ok(Date.now() - from > 3900);
});

test("если Запись не смогла начаться, ошибка всё равно видна", async () => {
  send({ type: "error", id, message: "микрофон недоступен" });
  await overlay.untilWindow(true);
  await overlay.until("ошибка", (s) => s.message === "микрофон недоступен");
  await overlay.untilWindow(false, 5000);
});

test("ошибка печати после Расшифровки сменяет конец", async () => {
  await record();
  send({ type: "done", id, words: words(PHRASE) });
  await overlay.until("конец", (s) => s.phase === "done");
  send({ type: "error", id, message: "не напечатано · запись сохранена" });
  const seen = await overlay.until("ошибка", (s) => s.message === "не напечатано · запись сохранена" && s.textHeight === 2 * LINE);
  assert.equal(seen.phase, "error");
  await overlay.untilWindow(false, 5000);
});

test("«скопировано» после Расшифровки видно не как ошибка", async () => {
  await record();
  send({ type: "done", id, words: words(PHRASE) });
  await overlay.until("конец", (s) => s.phase === "done");
  send({ type: "copied", id, message: "скопировано" });
  const seen = await overlay.until("скопировано", (s) => s.message === "скопировано");
  assert.equal(seen.phase, "done");
  assert.equal(seen.messageColor, "rgb(233, 187, 79)");
  assert.ok(seen.chars > 0);
  await overlay.untilWindow(false, 5000);
});

test("без речи Окошко сразу и тихо исчезает", async () => {
  await record();
  send({ type: "recognizing", id });
  send({ type: "empty", id });
  await overlay.untilWindow(false, 1000);
});

test("новая Запись вытесняет прежнюю, её события пропускаются", async () => {
  const old = id;
  await record(words("первая диктовка"));
  send({ type: "recognizing", id: old });
  id++;
  send({ type: "started", id });
  send({ type: "draft", id, words: words("вторая") });
  await overlay.until("вторая", (s) => s.phase === "recording" && s.text === "вторая");
  send({ type: "done", id: old, words: words("первая диктовка") });
  send({ type: "error", id: old, message: "старая ошибка" });
  send({ type: "empty", id: old });
  await sleep(300);
  const seen = await overlay.look();
  assert.deepEqual([seen.phase, seen.text, seen.message], ["recording", "вторая", ""]);
  assert.equal(await overlay.windowUp(), true);
  await hide();
});

test("новая Запись поверх доигрывающего конца начинается с чистых двух строк", async () => {
  await record();
  send({ type: "done", id, words: words(LONG_PHRASE) });
  await overlay.until("конец", (s) => s.phase === "done");
  id++;
  send({ type: "started", id });
  await overlay.until("новая Запись", (s) => s.phase === "recording" && s.text === "" && s.textHeight === 2 * LINE);
  await sleep(4800); // таймер прежнего конца не должен скрыть новую Запись
  assert.equal(await overlay.windowUp(), true);
  await hide();
});

test("непонятные строки пропускаются", async () => {
  overlay.backend.raw('мусор\n{"type":"started"}\n{"type":"теперь","id":1}\n[1]\nnull\n');
  await sleep(200);
  assert.equal(await overlay.windowUp(), false);
  const line = JSON.stringify({ type: "started", id });
  overlay.backend.raw(line.slice(0, 7)); // строка приходит по частям
  await sleep(50);
  overlay.backend.raw(`${line.slice(7)}\n`);
  await overlay.untilWindow(true);
  await hide();
});

test("после перезапуска фонового процесса Окошко подключается само", async () => {
  await record(words("не доживёт"));
  await overlay.restartBackend(700);
  await overlay.untilWindow(false);
  id = 1; // номера начались заново
  send({ type: "started", id });
  await overlay.untilWindow(true);
  await overlay.until("запись", (s) => s.phase === "recording" && s.text === "");
  await hide();
});

test("смена темы подхватывается без перезапуска", async () => {
  await record();
  overlay.setTheme(ETHEREAL.replace("#ED5B5A", "#00ff88").replace("#ffcead", "#aaccff"));
  await overlay.until("новая плашка", (s) => s.chipFill === "rgb(221, 235, 255)", 3000);
  send({ type: "error", id, message: "ошибка" });
  await overlay.until("новый цвет ошибки", (s) => s.messageColor === "rgb(0, 255, 136)");
  overlay.setTheme(ETHEREAL);
  await overlay.until("прежний цвет", (s) => s.messageColor === "rgb(237, 91, 90)", 3000);
  await overlay.untilWindow(false, 5000);
});

test("при уменьшении движения звуки всё равно убираются", async () => {
  await overlay.page.emulateMedia({ reducedMotion: "reduce" });
  await record();
  send({ type: "done", id, words: words(PHRASE) });
  const clean = await overlay.until("убрано", (s) => s.chip === "−3" && s.chars === CLEAN.length, 3000);
  assert.ok(clean.text && CLEAN.endsWith(clean.text), `видно «${clean.text}»`);
  assert.equal(clean.chars, CLEAN.length);
  await overlay.untilWindow(false, 5000);
  await overlay.page.emulateMedia({ reducedMotion: null });
});
