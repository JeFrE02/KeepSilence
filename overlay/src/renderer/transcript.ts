/** Две строки Черновика. В конце те же две строки: Звуки-паразиты загораются и исчезают на месте. */
import type { Word } from "../protocol.js";
import { createTween } from "./motion.js";

const LINE = 19;
const TAIL_LINES = 2;

const SCROLL_MS = 120;
const SWEEP_DELAY_MS = 100;
const MARKED_MS = 250;
const COLLAPSE_MS = 200; // как переходы .filler в overlay.css
const SOFT_PX = 8;

type Filler = { element: HTMLElement; markedAt?: number; goneAt?: number };
type Sweep = { startsAt: number; fillers: Filler[] };

export type Transcript = ReturnType<typeof createTranscript>;

export function createTranscript(
  elements: { view: HTMLElement; roll: HTMLElement; message: HTMLElement },
  /** Включено уменьшение движения: остаются только плавные появления и исчезновения. */
  still: () => boolean,
) {
  const { view, roll, message } = elements;
  view.style.height = `${TAIL_LINES * LINE}px`;
  const scroll = createTween(0);
  let sweep: Sweep | undefined;
  let removed = 0;

  const tail = () => Math.max(0, roll.offsetHeight - TAIL_LINES * LINE);

  function write(span: HTMLElement, word: Word, filler: boolean) {
    span.className = filler ? "word filler" : "word";
    if (filler) {
      const plate = document.createElement("i");
      plate.textContent = word.text;
      span.replaceChildren(plate, " ");
    } else {
      span.textContent = `${word.text} `;
    }
    span.dataset.text = word.text;
  }

  /** Меняет только то, что изменилось: уже показанные слова не мигают. Новые появляются сразу. */
  function render(words: Word[], ending: boolean) {
    words.forEach((word, index) => {
      const filler = ending && word.filler;
      const old = roll.children[index] as HTMLElement | undefined;
      if (!old) {
        const span = document.createElement("span");
        write(span, word, filler);
        roll.append(span);
      } else if (old.dataset.text !== word.text || old.classList.contains("filler") !== filler) {
        write(old, word, filler);
      }
    });
    while (roll.children.length > words.length) roll.lastElementChild!.remove();
  }

  function place(now: number) {
    const at = scroll.value(now);
    roll.style.transform = `translateY(${-at}px)`;
    // Пока текст едет, края мягкие: строки уходят и приходят без обреза. На месте они чёткие.
    view.style.setProperty("--soft", `${Math.min(SOFT_PX, Math.abs(scroll.target - at))}px`);
  }

  function mark(filler: Filler, now: number) {
    filler.markedAt = now;
    filler.element.classList.add("marked");
    removed++;
  }

  function collapse(filler: Filler, now: number) {
    filler.goneAt = now;
    const { element } = filler;
    if (!still()) {
      element.style.maxWidth = `${element.offsetWidth}px`;
      void element.offsetWidth; // переход должен начаться с настоящей ширины
    }
    element.classList.add("gone");
  }

  function runSweep(now: number, current: Sweep) {
    const quiet = still();
    for (const filler of current.fillers) {
      if (filler.markedAt === undefined && now >= current.startsAt) mark(filler, now);
      if (filler.markedAt !== undefined && filler.goneAt === undefined && now - filler.markedAt >= MARKED_MS) {
        collapse(filler, now);
      }
      if (quiet && filler.goneAt !== undefined && now - filler.goneAt >= COLLAPSE_MS) filler.element.hidden = true;
    }
    // Текст ужимается, а видны по-прежнему две последние строки.
    if (quiet) scroll.jump(tail());
    else scroll.go(tail(), SCROLL_MS, now);
  }

  const transcript = {
    /** Пустые две строки для новой Записи. */
    reset(now: number) {
      sweep = undefined;
      removed = 0;
      roll.replaceChildren();
      transcript.say(null);
      scroll.jump(0);
      place(now);
    },

    draft(words: Word[], now: number) {
      render(words, false);
      if (still()) scroll.jump(tail());
      else scroll.go(tail(), SCROLL_MS, now);
      place(now);
    },

    /** Надпись вместо текста: «микрофон молчит» или ошибка. null возвращает текст. */
    say(text: string | null, tone: "warn" | "bad" = "warn") {
      const changed = message.hidden !== (text === null) || (text !== null && message.textContent !== text);
      message.hidden = text === null;
      message.textContent = text ?? "";
      message.dataset.tone = tone;
      roll.classList.toggle("covered", text !== null);
      if (changed) (text === null ? roll : message).animate({ opacity: [0, 1] }, { duration: 100, easing: "ease-out" });
    },

    /** Останавливает исчезновение звуков, например когда после Расшифровки пришла ошибка печати. */
    abort() {
      sweep = undefined;
    },

    finish(words: Word[], now: number) {
      transcript.say(null);
      removed = 0;
      render(words, true);
      if (still()) scroll.jump(tail());
      else scroll.go(tail(), SCROLL_MS, now);
      sweep = {
        startsAt: now + SWEEP_DELAY_MS,
        fillers: [...roll.querySelectorAll<HTMLElement>(".filler")].map((element) => ({ element })),
      };
      place(now);
    },

    frame(now: number) {
      if (sweep) runSweep(now, sweep);
      place(now);
    },

    counts() {
      const left = [...roll.children]
        .filter((span) => !span.classList.contains("gone"))
        .map((span) => (span as HTMLElement).dataset.text!);
      return { chars: [...left.join(" ")].length, removed };
    },
  };
  return transcript;
}
