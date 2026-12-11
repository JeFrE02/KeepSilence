/** Что сейчас показывает Окошко: следует за событиями одной, самой новой Диктовки. */
import type { Bridge } from "../bridge.js";
import type { UiEvent, Word } from "../protocol.js";
import { clamp } from "./motion.js";
import { createRing, type RingMode } from "./ring.js";
import { createTranscript } from "./transcript.js";

const DONE_MS = 800; // звуки успевают исчезнуть (около 0,55 с), и Окошко сразу уходит
const ERROR_MS = 4000;
const COPIED_MS = 2500;
const LEAVE_MS = 120; // чуть дольше перехода исчезновения в overlay.css
const SILENT_TEXT = "микрофон молчит";

type Phase = "recording" | "recognizing" | "done" | "error";

const bridge = (window as unknown as { overlay: Bridge }).overlay;
const $ = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector)!;
const overlay = $("#overlay");
const panel = $("#panel");
const chars = $("#chars");
const chip = $("#chip");

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const still = () => reducedMotion.matches;
const transcript = createTranscript(
  { view: $("#view"), roll: $("#roll"), message: $("#message") },
  still,
);
const ring = createRing($<HTMLCanvasElement>("#ring canvas"), still);

let dictation: number | undefined; // номер самой новой Диктовки
let phase: Phase = "recording";
let words: Word[] = [];
let silent = false;
let heard = 0;
let startedAt = 0;
let recorded = 0; // длина Записи после её конца, мс
let visible = false; // Окошко должно быть видно
let onScreen = false; // окно действительно появилось
let hideTimer: number | undefined;
let leaveTimer: number | undefined;
let animation: number | undefined;
let last = 0;
let removedShown = 0;

function setPhase(next: Phase) {
  phase = next;
  overlay.dataset.phase = next;
}

function setSilent(next: boolean) {
  if (silent === next) return;
  silent = next;
  overlay.dataset.silent = String(next);
  transcript.say(next ? SILENT_TEXT : null);
}

function appear() {
  clearTimeout(leaveTimer);
  visible = true;
  bridge.setVisible(true);
  if (onScreen) overlay.classList.remove("idle");
  if (animation === undefined) {
    last = performance.now();
    tick();
  }
}

function disappear() {
  clearTimeout(hideTimer);
  clearTimeout(leaveTimer);
  if (!visible) return;
  visible = false;
  overlay.classList.add("idle");
  leaveTimer = window.setTimeout(() => {
    onScreen = false;
    overlay.dataset.phase = "hidden";
    panel.classList.remove("hovered");
    bridge.setVisible(false);
    cancelAnimationFrame(animation!);
    animation = undefined;
  }, LEAVE_MS);
}

function hideAfter(ms: number) {
  clearTimeout(hideTimer);
  hideTimer = window.setTimeout(disappear, ms);
}

/** Пустое Окошко для Диктовки с этим номером. Всё, что играло для прежней, отменяется. */
function adopt(id: number) {
  clearTimeout(hideTimer);
  dictation = id;
  words = [];
  silent = false;
  heard = 0;
  recorded = 0;
  removedShown = 0;
  overlay.dataset.silent = "false";
  transcript.reset(performance.now());
  ring.reset();
}

function stopRecording() {
  if (phase === "recording") recorded = performance.now() - startedAt;
  setSilent(false);
}

function receive(event: UiEvent) {
  if (event.type === "started") {
    adopt(event.id);
    startedAt = performance.now();
    setPhase("recording");
    appear();
    return;
  }
  if (event.type === "error") {
    if (dictation !== undefined && event.id < dictation) return; // прежняя Диктовка
    const unseen = event.id !== dictation;
    if (unseen) adopt(event.id); // Запись не смогла даже начаться
    else if (phase === "done") transcript.abort(); // не удалась печать
    stopRecording();
    setPhase("error");
    transcript.say(event.message, "bad");
    if (unseen || !visible) appear();
    hideAfter(ERROR_MS);
    return;
  }
  if (event.id !== dictation) return;
  const running = phase === "recording" || phase === "recognizing";
  switch (event.type) {
    case "level":
      if (phase === "recording") heard = clamp(event.level, 0, 1);
      break;
    case "silent":
      if (phase === "recording") setSilent(event.silent);
      break;
    case "draft":
      if (!running) break;
      words = event.words;
      transcript.draft(words, performance.now());
      break;
    case "recognizing":
      if (phase !== "recording") break;
      stopRecording();
      setPhase("recognizing");
      break;
    case "done":
      if (!running) break;
      stopRecording();
      setPhase("done");
      transcript.finish(event.words, performance.now());
      hideAfter(DONE_MS);
      break;
    case "copied": // текст только в буфере обмена: это не ошибка
      if (phase !== "done") break;
      setPhase("done"); // Окошко могло уже уйти
      transcript.say(event.message);
      if (!visible) appear();
      hideAfter(COPIED_MS);
      break;
    case "empty":
      if (running) disappear();
      break;
  }
}

const clock = (ms: number) => {
  const seconds = Math.floor(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
};

function put(element: HTMLElement, text: string) {
  if (element.textContent !== text) element.textContent = text;
}

function showCounters(now: number) {
  const counts = transcript.counts();
  put(chars, String(phase === "error" ? 0 : counts.chars));
  const finished = phase === "done";
  const text = finished ? `−${counts.removed}` : clock(phase === "recording" ? now - startedAt : recorded);
  const turned = chip.dataset.finished !== String(finished);
  const counted = finished && counts.removed > removedShown;
  removedShown = counts.removed;
  chip.dataset.finished = String(finished);
  put(chip, text);
  chip.classList.toggle("lit", finished || phase === "recording");
  if (still()) return;
  if (turned && finished) chip.animate({ opacity: [0.3, 1], scale: [0.94, 1] }, { duration: 120, easing: "cubic-bezier(0.23, 1, 0.32, 1)" });
  else if (counted) chip.animate({ scale: [1.1, 1] }, { duration: 120, easing: "cubic-bezier(0.23, 1, 0.32, 1)" });
}

function tick() {
  const now = performance.now();
  const dt = Math.min(50, now - last);
  last = now;
  transcript.frame(now);
  const mode: RingMode = silent ? "silent" : phase;
  ring.draw(now, dt, mode, heard);
  showCounters(now);
  animation = requestAnimationFrame(tick);
}

bridge.onEvent((event) => {
  receive(event);
  // Цифры меняются вместе с состоянием, а не на кадр позже.
  if (event.type !== "level" && visible) showCounters(performance.now());
});
bridge.onLost(() => {
  // Исход незаконченной Диктовки уже не придёт. Номера после перезапуска начнутся заново.
  if (visible && (phase === "recording" || phase === "recognizing")) disappear();
  dictation = undefined;
});
bridge.onShown(() => {
  onScreen = true;
  if (!visible) return;
  void overlay.offsetWidth; // появление должно начаться из скрытого состояния
  overlay.classList.remove("idle");
});
bridge.onHover((hovered) => panel.classList.toggle("hovered", hovered));
bridge.onTheme((colors) => {
  for (const [name, value] of Object.entries(colors)) document.documentElement.style.setProperty(`--${name}`, value);
  ring.colors(colors);
});

new ResizeObserver(() =>
  bridge.setPanel({
    x: overlay.offsetLeft + panel.offsetLeft,
    y: overlay.offsetTop + panel.offsetTop,
    width: panel.offsetWidth,
    height: panel.offsetHeight,
  }),
).observe(panel);

