/** То, что preload отдаёт странице. */
import type { Palette } from "./main/theme.js";
import type { UiEvent } from "./protocol.js";

export type PanelRect = { x: number; y: number; width: number; height: number };

export type Bridge = {
  onEvent(listener: (event: UiEvent) => void): void;
  /** Соединение с фоновым процессом оборвалось. */
  onLost(listener: () => void): void;
  onTheme(listener: (colors: Palette) => void): void;
  /** Окно появилось на экране после setVisible(true). */
  onShown(listener: () => void): void;
  onHover(listener: (hovered: boolean) => void): void;
  setVisible(visible: boolean): void;
  /** Где внутри окна лежит видимая часть: по ней определяется наведение. */
  setPanel(rect: PanelRect): void;
};
