import type { WeatherReport } from "@chat/contract";

const ICONS: Record<WeatherReport["condition"], string> = {
  sunny: "☀️",
  partly_cloudy: "⛅",
  cloudy: "☁️",
  rain: "🌧️",
  storm: "⛈️",
};

/** Renderizado a partir do JSON da ferramenta, não do texto do modelo. */
export function WeatherCard({ report }: { report: WeatherReport }) {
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
