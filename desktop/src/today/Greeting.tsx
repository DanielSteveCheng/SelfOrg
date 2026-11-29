// Greeting, weather and radar header (the TUI's screens/greeting.py).
import { useCallback, useEffect, useState } from "react";
import { api, blobUrl, desktop, errorText } from "../api";
import { useApp } from "../context";
import type { Weather } from "../types";
import { useInterval, useLoad } from "../util";
import WeatherAnimation from "./WeatherAnimation";

// (start hour, greeting, subtitle): the latest entry whose start <= hour wins (same as the TUI).
const PERIODS: [number, string, string][] = [
  [0, "Burning the midnight oil", "Don't forget to get some rest."],
  [5, "Good morning", "Let's make today count."],
  [12, "Good afternoon", "Keep the momentum going."],
  [17, "Good evening", "Time to wrap up and wind down."],
  [22, "Good night", "Plan tomorrow, then get some sleep."],
];

const RADAR_EVERY = 10 * 60_000;

/** A request's answer, or its error message (the card shows either). */
async function getOrError<T>(request: Promise<T>): Promise<{ value: T | null; error: string }> {
  try {
    return { value: await request, error: "" };
  } catch (err) {
    return { value: null, error: errorText(err) };
  }
}

export default function Greeting({ showRadar, active }: { showRadar: boolean; active: boolean }) {
  const { config } = useApp();
  const [now, setNow] = useState(new Date());
  useInterval(() => setNow(new Date()), 30_000);

  // Weather: the URL names the location and units it's for, so changing them in Settings is a new
  // request (the engine ignores `for`; it reads both from the settings itself).
  const weatherUrl = `/weather?for=${encodeURIComponent(`${config.weather_location}|${config.temperature_unit}`)}`;
  const fetchWeather = useCallback(() => getOrError(api.get<Weather>(weatherUrl)), [weatherUrl]);
  const { data: weatherLoad, setData: setWeatherLoad } = useLoad(fetchWeather);
  const weather = weatherLoad?.value ?? null;
  const weatherError = weatherLoad?.error ?? "";
  const refreshWeather = async () => {
    const r = await getOrError(api.get<Weather>(`${weatherUrl}&refresh=true`));
    setWeatherLoad((old) => (r.value ? r : { value: old?.value ?? null, error: r.error })); // keep the last good weather
  };
  useInterval(() => active && void refreshWeather(), config.weather_refresh_minutes * 60_000);

  // Radar around the weather's location, while it's shown.
  const lat = weather?.lat, lon = weather?.lon;
  const fetchRadar = useCallback(() => getOrError(
    blobUrl(`/weather/radar.png?lat=${lat}&lon=${lon}&size=512`).then(({ url, headers }) => ({ url, time: headers.get("X-Radar-Time") ?? "" }))),
  [lat, lon]);
  const { data: radarLoad, reload: loadRadar } = useLoad(showRadar && lat != null && lon != null ? fetchRadar : null);
  const radar = radarLoad?.value ?? null;
  const radarError = radarLoad?.error ?? "";
  useEffect(() => () => {
    if (radar) URL.revokeObjectURL(radar.url); // free each image once it's replaced
  }, [radar]);
  useInterval(() => active && showRadar && void loadRadar(), RADAR_EVERY);

  const period = [...PERIODS].reverse().find((p) => now.getHours() >= p[0])!;
  const title = config.name ? `${period[1]}, ${config.name}` : period[1];
  const unit = weather?.unit ?? "F";

  return (
    <header className="flex items-stretch gap-3">
      <div className="flex min-w-0 flex-1 items-center gap-4 rounded-panel border border-line bg-panel px-5 py-3">
        <div className="min-w-0 shrink-0">
          <h1 className="truncate text-2xl font-semibold">{title}</h1>
          <p className="text-muted">
            {now.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })} · {period[2]}
          </p>
        </div>
        {/* The weather scene fills the rest of the card (the TUI's weather animation). */}
        <WeatherAnimation code={weather?.error ? null : weather?.code ?? null} isDay={weather?.is_day ?? true} active={active} />
      </div>

      <button
        onClick={() => void refreshWeather()}
        title="Refresh the weather"
        className="flex w-72 shrink-0 items-center gap-3 rounded-panel border border-line bg-panel px-4 py-3 text-left hover:border-accent"
      >
        {weatherError || weather?.error ? (
          <span className="text-[0.85rem] text-muted">☁ {weatherError || weather?.error} · click to retry</span>
        ) : weather ? (
          <>
            <span className="text-4xl leading-none" aria-hidden>
              {weather.symbol}
            </span>
            <span className="min-w-0">
              <span className="block text-xl font-semibold">
                {Math.round(weather.temp ?? 0)}°{unit}
                <span className="ml-2 text-[0.85rem] font-normal text-muted">
                  {weather.description}
                  {weather.feels_like != null && weather.temp != null && Math.abs(weather.feels_like - weather.temp) >= 3 &&
                    ` · feels ${Math.round(weather.feels_like)}°`}
                </span>
              </span>
              <span className="block truncate text-[0.8rem] text-muted">
                H {Math.round(weather.high ?? 0)}° · L {Math.round(weather.low ?? 0)}°
                {weather.rain_chance != null && ` · ${weather.rain_chance}% rain`}
              </span>
              <span className="block truncate text-[0.8rem] text-muted">{weather.place}</span>
            </span>
          </>
        ) : (
          <span className="text-muted">Loading weather…</span>
        )}
      </button>

      {showRadar && (
        // Hidden in narrow windows so the panels keep their room (like the TUI).
        <button
          onClick={() => lat != null && lon != null && desktop.openExternal(
            `https://www.rainviewer.com/map.html?loc=${lat.toFixed(4)},${lon.toFixed(4)},7&layer=radar`)}
          title="Open the full, animated radar map in your browser  ·  w hides the radar"
          className="relative hidden w-56 shrink-0 overflow-hidden rounded-panel border border-line bg-panel hover:border-accent xl:block"
        >
          {radar ? (
            <img src={radar.url} alt="Weather radar around your location" className="h-full w-full object-cover" />
          ) : (
            <div className="flex h-full items-center justify-center p-2 text-center text-[0.8rem] text-muted">
              {radarError || "Loading radar…"}
            </div>
          )}
          <span className="absolute inset-x-0 bottom-0 bg-black/50 px-2 py-0.5 text-[0.65rem] text-white/80">
            {radar?.time && `${new Date(radar.time).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })} · `}
            Radar: RainViewer · Map: Esri
          </span>
          <span className="absolute top-1/2 left-1/2 h-2 w-2 -translate-1/2 rounded-full bg-accent ring-2 ring-white/70" aria-hidden />
        </button>
      )}
    </header>
  );
}
