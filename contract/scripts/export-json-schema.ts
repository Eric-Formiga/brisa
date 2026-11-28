// Gera o JSON Schema do contrato a partir dos schemas zod.
// O backend Python valida, nos testes, que os eventos que emite batem com estes arquivos.
// Rode `npm run build:schema` sempre que mudar contract/src/events.ts.

import { writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { z } from "zod";
import { ChatEventSchema, ChatRequestSchema, WeatherReportSchema } from "../src/events.ts";

const outDir = resolve(import.meta.dirname, "../schema");

const targets = {
  "chat-event.schema.json": ChatEventSchema,
  "chat-request.schema.json": ChatRequestSchema,
  "weather-report.schema.json": WeatherReportSchema,
};

for (const [file, schema] of Object.entries(targets)) {
  const json = z.toJSONSchema(schema, { target: "draft-2020-12" });
  writeFileSync(resolve(outDir, file), `${JSON.stringify(json, null, 2)}\n`);
  console.log(`schema/${file}`);
}
