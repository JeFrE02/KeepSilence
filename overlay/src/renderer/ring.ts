/** Кольцо из точек: дышит от голоса, вращается при распознавании, в конце рисует галочку. */
import type { Palette } from "../main/theme.js";
import { approach, clamp, easeOut } from "./motion.js";

export type RingMode = "recording" | "silent" | "recognizing" | "done" | "error";

const RINGS = [
  { radius: 6, dots: 8 },
  { radius: 10.5, dots: 14 },
  { radius: 15, dots: 22 },
];
const SIZE = 44;
const MIDDLE = SIZE / 2;
const TURN = Math.PI * 2;
const PULSE_MS = 250;
const CHECK: [number, number][] = [
  [-5, 0],
  [-1, 4],
  [6, -4],
];

type Rgb = [number, number, number];
const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) as Rgb;
const css = (c: Rgb) => `rgb(${c.map(Math.round).join(",")})`;

export function createRing(canvas: HTMLCanvasElement, still: () => boolean) {
  const context = canvas.getContext("2d")!;
  let colors = { accent: "#7d82d9", core: "#ffe6d6", warn: "#e9bb4f", bad: "#ed5b5a" };
  let main: Rgb | undefined;
  let core: Rgb | undefined;
  const activity = RINGS.map(() => 0.45);
  let level = 0;
  let angle = 0;
  let spin = 0;
  let doneAt: number | undefined;

  const blend = (from: Rgb | undefined, to: string, dt: number) =>
    from ? (from.map((v, i) => approach(v, rgb(to)[i]!, dt, 70)) as Rgb) : rgb(to);

  return {
    colors(next: Palette) {
      colors = next;
    },

    reset() {
      level = 0;
      angle = 0;
      spin = 0;
      doneAt = undefined;
      main = core = undefined;
      activity.fill(0.45);
    },

    draw(now: number, dt: number, mode: RingMode, heard: number) {
      const quiet = still();
      // Вверх быстро, вниз медленнее: так кольцо отзывается на слог и не дрожит.
      level = approach(level, mode === "recording" ? heard : 0, dt, heard > level ? 24 : 110);
      spin = approach(spin, mode === "recognizing" && !quiet ? 1 : 0, dt, 80);
      angle += (dt / 600) * spin;
      if (mode !== "done") doneAt = undefined;
      else doneAt ??= now;
      const since = doneAt === undefined ? 0 : now - doneAt;
      const pulse = doneAt !== undefined && !quiet && since < PULSE_MS ? Math.sin((since / PULSE_MS) * Math.PI) : 0;

      const alarm = mode === "silent" ? colors.warn : mode === "error" ? colors.bad : undefined;
      main = blend(main, alarm ?? colors.accent, dt);
      core = blend(core, alarm ?? colors.core, dt);

      const ratio = devicePixelRatio || 1;
      if (canvas.width !== Math.round(SIZE * ratio)) canvas.width = canvas.height = Math.round(SIZE * ratio);
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.clearRect(0, 0, SIZE, SIZE);

      context.fillStyle = context.shadowColor = css(main);
      RINGS.forEach(({ radius, dots }, ring) => {
        const aim =
          mode === "recording"
            ? Math.min(1, level * (1.7 - ring * 0.3))
            : mode === "recognizing"
              ? 0.5 + 0.5 * Math.sin(now / (quiet ? 320 : 100) - ring)
              : 0.45;
        activity[ring] = approach(activity[ring]!, aim, dt, 40);
        const power = Math.max(activity[ring]!, pulse);
        context.shadowBlur = 6 * power * ratio;
        const reach = radius * (quiet ? 1 : 0.92 + 0.1 * power + 0.12 * pulse);
        for (let dot = 0; dot < dots; dot++) {
          const turn = (dot / dots) * TURN + angle * (ring % 2 ? -1 : 1);
          const flicker = quiet ? 1 : 0.75 + 0.25 * Math.sin(now / 120 + dot * 2.7 + ring);
          context.globalAlpha = mode === "silent" ? 0.3 : 0.18 + 0.82 * power * flicker;
          context.fillRect(MIDDLE + Math.cos(turn) * reach - 1, MIDDLE + Math.sin(turn) * reach - 1, 2, 2);
        }
      });

      context.fillStyle = context.strokeStyle = context.shadowColor = css(core);
      context.shadowBlur = 8 * ratio;
      context.globalAlpha = 1;
      const square = (quiet ? 3 : 2.2 + 2.2 * level) * (doneAt === undefined ? 1 : 1 - easeOut(clamp(since / 140, 0, 1)));
      if (square > 0.1) context.fillRect(MIDDLE - square, MIDDLE - square, square * 2, square * 2);
      if (doneAt === undefined) return;

      // Галочка прорисовывается одним росчерком.
      const drawn = easeOut(clamp((since - 60) / 280, 0, 1));
      if (drawn === 0) return;
      const lengths = CHECK.slice(1).map(([x, y], i) => Math.hypot(x - CHECK[i]![0], y - CHECK[i]![1]));
      let left = (quiet ? 1 : drawn) * lengths.reduce((a, b) => a + b);
      context.globalAlpha = quiet ? drawn : 1;
      context.lineWidth = 2.5;
      context.lineCap = context.lineJoin = "round";
      context.beginPath();
      context.moveTo(MIDDLE + CHECK[0]![0], MIDDLE + CHECK[0]![1]);
      for (let i = 0; i < lengths.length && left > 0; i++) {
        const [ax, ay] = CHECK[i]!;
        const [bx, by] = CHECK[i + 1]!;
        const share = Math.min(1, left / lengths[i]!);
        context.lineTo(MIDDLE + ax + (bx - ax) * share, MIDDLE + ay + (by - ay) * share);
        left -= lengths[i]!;
      }
      context.stroke();
    },
  };
}
