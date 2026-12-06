/** Поддельная речь: заготовленный текст и сценарии, повторяющие то, что будет слать фоновый процесс. */
import { setTimeout as sleep } from "node:timers/promises";
import type { Word } from "../src/protocol.ts";
import type { FakeBackend } from "./backend.ts";

export const PHRASE =
  "Так, эээ, давай добавим в main.py новый обработчик, ну, и как бы, эм, прогоним pytest перед коммитом, а потом, ээ, обновим README.";
export const LONG_PHRASE = [PHRASE, PHRASE, PHRASE, PHRASE].join(" ");

// Что считать Звуком-паразитом, в настоящей программе решает фоновый процесс. Здесь это заглушка.
export const words = (text: string): Word[] =>
  text.split(" ").map((word) => ({ text: word, filler: /^(ээ+|эмм*)[,.!?]?$/i.test(word) }));

const WORDS_PER_SECOND = 2.4;
const LEVEL_MS = 33;

function loudness(t: number): number {
  const wave = (0.5 + 0.3 * Math.sin(t * 9.1) + 0.25 * Math.sin(t * 15.7)) * (0.55 + 0.45 * Math.sin(t * 2.3));
  return Math.max(0.04, Math.min(1, wave + Math.random() * 0.15));
}

/** Громкость 30 раз в секунду и Черновик раз в секунду. */
async function speak(backend: FakeBackend, id: number, all: Word[], seconds: number, pace = WORDS_PER_SECOND) {
  const start = performance.now();
  let drafted = 0;
  for (;;) {
    const t = (performance.now() - start) / 1000;
    if (t >= seconds) return;
    backend.send({ type: "level", id, level: loudness(t) });
    if (Math.floor(t) > drafted) {
      drafted = Math.floor(t);
      backend.send({ type: "draft", id, words: all.slice(0, Math.floor(drafted * pace)) });
    }
    await sleep(LEVEL_MS);
  }
}

async function quiet(backend: FakeBackend, id: number, seconds: number) {
  for (let t = 0; t < seconds * 1000; t += LEVEL_MS) {
    backend.send({ type: "level", id, level: 0.005 });
    await sleep(LEVEL_MS);
  }
}

async function dictate(backend: FakeBackend, id: number, text: string, seconds: number) {
  const all = words(text);
  backend.send({ type: "started", id });
  await speak(backend, id, all, seconds, all.length / seconds);
  backend.send({ type: "recognizing", id });
  await sleep(700);
  backend.send({ type: "done", id, words: all });
}

let counter = Math.floor(Date.now() / 1000);
const next = () => ++counter;

export const SCENARIOS: Record<string, { about: string; run: (backend: FakeBackend) => Promise<void> }> = {
  cycle: {
    about: "обычная Диктовка: речь, распознавание, звуки исчезают",
    async run(backend) {
      await dictate(backend, next(), PHRASE, 9);
      await sleep(5200);
    },
  },
  long: {
    about: "длинная Диктовка: хвост из двух строк, в конце прокрутка к убираемым звукам",
    async run(backend) {
      await dictate(backend, next(), LONG_PHRASE, 14);
      await sleep(5200);
    },
  },
  silence: {
    about: "микрофон молчит, потом звук возвращается",
    async run(backend) {
      const id = next();
      backend.send({ type: "started", id });
      await quiet(backend, id, 2.5);
      backend.send({ type: "silent", id, silent: true });
      await quiet(backend, id, 3);
      backend.send({ type: "silent", id, silent: false });
      const all = words(PHRASE);
      await speak(backend, id, all, 4);
      backend.send({ type: "recognizing", id });
      await sleep(600);
      backend.send({ type: "done", id, words: all.slice(0, 9) });
      await sleep(5200);
    },
  },
  error: {
    about: "распознать не удалось",
    async run(backend) {
      const id = next();
      backend.send({ type: "started", id });
      await speak(backend, id, words(PHRASE), 3);
      backend.send({ type: "recognizing", id });
      await sleep(600);
      backend.send({ type: "error", id, message: "не распознано · запись сохранена" });
      await sleep(4600);
    },
  },
  empty: {
    about: "речи нет: Окошко тихо исчезает",
    async run(backend) {
      const id = next();
      backend.send({ type: "started", id });
      await quiet(backend, id, 1.5);
      backend.send({ type: "recognizing", id });
      await sleep(500);
      backend.send({ type: "empty", id });
      await sleep(800);
    },
  },
  overlap: {
    about: "новая Запись, пока распознаётся предыдущая",
    async run(backend) {
      const first = next();
      backend.send({ type: "started", id: first });
      await speak(backend, first, words(PHRASE), 3);
      backend.send({ type: "recognizing", id: first });
      await sleep(400);
      const second = next();
      backend.send({ type: "started", id: second });
      const all = words("Эээ, а теперь другая Диктовка, эм, поверх первой.");
      await speak(backend, second, all, 1.5, 4);
      backend.send({ type: "done", id: first, words: words(PHRASE) }); // Окошко это пропускает
      await speak(backend, second, all, 2.5, 4);
      backend.send({ type: "recognizing", id: second });
      await sleep(500);
      backend.send({ type: "done", id: second, words: all });
      await sleep(5200);
    },
  },
};
