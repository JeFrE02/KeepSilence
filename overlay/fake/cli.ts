/**
 * Поддельный фоновый процесс для просмотра Окошка вживую.
 * npm run fake -- cycle long    проиграть сценарии по очереди
 * npm run fake                  выбирать сценарии с клавиатуры
 */
import { createInterface } from "node:readline/promises";
import { FakeBackend } from "./backend.ts";
import { SCENARIOS } from "./speech.ts";

const names = Object.keys(SCENARIOS);
const asked = process.argv.slice(2);
const unknown = asked.filter((name) => !SCENARIOS[name]);
if (unknown.length) {
  console.error(`нет сценария: ${unknown.join(", ")}. Есть: ${names.join(", ")}`);
  process.exit(1);
}

const backend = await FakeBackend.listen();
console.log(`слушаю ${backend.path}, жду Окошко (npm start)`);
await backend.client();

for (const name of asked) await SCENARIOS[name]!.run(backend);

if (!asked.length) {
  const terminal = createInterface({ input: process.stdin, output: process.stdout });
  terminal.on("close", () => void backend.close().then(() => process.exit(0)));
  names.forEach((name, i) => console.log(`  ${i + 1}  ${name.padEnd(8)} ${SCENARIOS[name]!.about}`));
  for (;;) {
    const answer = (await terminal.question("сценарий (номер или имя, q — выход): ")).trim();
    if (answer === "q") break;
    const name = names[Number(answer) - 1] ?? answer;
    // Не ждём конца: так можно начать новую Диктовку поверх идущей.
    if (SCENARIOS[name]) void SCENARIOS[name].run(backend);
  }
  terminal.close();
} else {
  await backend.close();
}
