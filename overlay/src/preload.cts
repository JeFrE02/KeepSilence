import electron = require("electron");

const { contextBridge, ipcRenderer } = electron;

type Listener = (payload: never) => void;

const on = (channel: string) => (listener: Listener) => {
  ipcRenderer.on(channel, (_event, payload) => listener(payload as never));
};

contextBridge.exposeInMainWorld("overlay", {
  onEvent: on("event"),
  onLost: on("lost"),
  onTheme: on("theme"),
  onShown: on("shown"),
  onHover: on("hover"),
  setVisible: (visible: boolean) => ipcRenderer.send("visible", visible),
  setPanel: (rect: { x: number; y: number; width: number; height: number }) => ipcRenderer.send("panel", rect),
});
