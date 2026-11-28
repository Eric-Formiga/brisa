// Tudo o que é específico de `get_weather`: o título do card, a validação da saída e o visual.

import { WeatherReportSchema, type WeatherReport } from "@chat/contract";
import type { ToolPart } from "@/state/chat-reducer";
import { ToolJson } from "./ToolJson";

const ICONS: Record<WeatherReport["condition"], string> = {
  sunny: "☀️",
  partly_cloudy: "⛅",
  cloudy: "☁️",
  rain: "🌧️",
  storm: "⛈️",
};

export function weatherTitle(status: ToolPart["status"], input: ToolPart["input"]): string {
  const city = typeof input.city === "string" ? ` em ${input.city}` : "";
  if (status === "running") return `Consultando o clima${city}…`;
  if (status === "success") return `Clima${city}`;
  return `Não foi possível consultar o clima${city}`;
}

/** A saída chega como `unknown`; se não bater com o contrato, mostra o JSON como qualquer ferramenta. */
export function WeatherResult({ output }: { output: unknown }) {
  const report = WeatherReportSchema.safeParse(output);
  if (!report.success) return <ToolJson value={output} />;
  return <WeatherCard report={report.data} />;
}

/** Renderizado a partir do JSON da ferramenta, não do texto do modelo. */
function WeatherCard({ report }: { report: WeatherReport }) {
  return (
    <div className="weather">
      <div className="weather__main">
        <span className="weather__icon" aria-hidden>
          {ICONS[report.condition]}
        </span>
        <div className="weather__place">
          <p className="weather__city">{report.city}</p>
          <p className="weather__condition">{report.conditionLabel}</p>
        </div>
        <p className="weather__temp">{Math.round(report.temperatureC)}°C</p>
      </div>
      <dl className="weather__details">
        <div>
          <dt>Sensação</dt>
          <dd>{Math.round(report.feelsLikeC)}°C</dd>
        </div>
        <div>
          <dt>Umidade</dt>
          <dd>{report.humidityPct}%</dd>
        </div>
        <div>
          <dt>Vento</dt>
          <dd>{Math.round(report.windKmh)} km/h</dd>
        </div>
      </dl>
      {report.simulated && <p className="weather__note">Dados simulados</p>}
    </div>
  );
}
