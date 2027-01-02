import hmac
import json
import os
from datetime import datetime, timezone
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from data_sources import DataSourceError, fetch_nasa_power_temperature, fetch_nasa_power_temperature_points, fetch_open_meteo_forecast, fetch_open_meteo_recent_weather, calculate_mushroom_conditions, calculate_mushroom_history, fetch_noaa_cdo_station_data
from regions import CENTRAL_EASTERN_EUROPE, POLISH_VOIVODESHIPS
from cities import VOIVODESHIP_CAPITALS
from security_guard import inspect_request, security_summary
from security_audit import record_security_event, recent_security_events, security_audit_summary
from security_controls import rate_limiter
from request_body_limit import RequestBodyLimitMiddleware
from planet_journal import build_planet_journal, render_weekly_journal_markdown
from analysis.trends import build_signal_summary



app = FastAPI(
    title="OurPlanetAnalyzing API",
    version="1.6.0",
    description="Analiza klimatu, srodowiska i danych geofizycznych z weryfikowalnym zrodlem danych.",
)


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest_webmanifest():
    return FileResponse("manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse("sw.js", media_type="application/javascript")

@app.middleware("http")
async def security_guard_middleware(request: Request, call_next):
    """Apply request checks and record redacted security events."""
    if request.method != "OPTIONS":
        client_key = request.client.host if request.client else "unknown"
        findings = inspect_request(request.url.path, request.url.query, request.method)
        blocking = [finding for finding in findings if finding.action == "block"]
        if blocking:
            finding = blocking[0]
            record_security_event(finding.category, finding.severity, "blocked", request.method, request.url.path, 403, client_key)
            return JSONResponse(status_code=403, content={"detail": "Request blocked by Security Guard",
                "event_id": finding.event_id, "category": finding.category, "severity": finding.severity})

        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > 262144:
                    record_security_event("request_too_large", "medium", "rejected", request.method, request.url.path, 413, client_key)
                    return JSONResponse(status_code=413, content={"detail": "Request body too large"})
            except ValueError:
                record_security_event("invalid_content_length", "medium", "rejected", request.method, request.url.path, 400, client_key)
                return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length"})

        allowed, retry_after = rate_limiter.check(client_key, request.url.path)
        if not allowed:
            record_security_event("rate_limit", "medium", "throttled", request.method, request.url.path, 429, client_key)
            return JSONResponse(status_code=429, headers={"Retry-After": str(retry_after)},
                                content={"detail": "Rate limit exceeded; retry later"})

        body = ""
        if request.method in {"POST", "PUT", "PATCH"} and request.headers.get("content-type", "").lower().startswith(
            ("application/json", "application/x-www-form-urlencoded", "text/plain")
        ):
            raw_body = await request.body()
            if len(raw_body) > 16 * 1024:
                record_security_event("request_too_large", "medium", "rejected", request.method, request.url.path, 413, client_key)
                return JSONResponse(status_code=413, content={"detail": "Request body too large"})
            body = raw_body.decode("utf-8", errors="ignore")

        findings = inspect_request(request.url.path, request.url.query, request.method, body)
        blocking = [finding for finding in findings if finding.action == "block"]
        if blocking:
            finding = blocking[0]
            record_security_event(finding.category, finding.severity, "blocked", request.method, request.url.path, 403, client_key)
            return JSONResponse(status_code=403, content={"detail": "Request blocked by Security Guard",
                "event_id": finding.event_id, "category": finding.category, "severity": finding.severity})
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


app.add_middleware(RequestBodyLimitMiddleware, max_body_bytes=16 * 1024)


class AnalyzeRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=4000, examples=["Jak zmieniala sie temperatura w Polsce i wojewodztwach?"], description="Pytanie lub temat analizy dotyczacy stanu planety.")
    output_format: Literal["json", "markdown"] = Field("json")


class AgentRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=4000, description="Pytanie dla Planet Agenta.")


class AgentResponse(BaseModel):
    answer: str


class AnalyzeResponse(BaseModel):
    response: str
    risk_level: Literal["brak_oceny", "niski", "umiarkowany", "wysoki"]
    recommendations: list[str]
    sources: list[str]
    data: dict
    generated_at: datetime


class ReportResponse(BaseModel):
    report_id: str
    format: Literal["json", "markdown"]
    status: Literal["generated"]
    summary: str
    content: str
    generated_at: datetime


class StatusResponse(BaseModel):
    status: Literal["ok"]
    app_name: str
    version: str
    generated_at: datetime


KEYWORD_SIGNALS = {
    "co2": "emisje gazow cieplarnianych",
    "klimat": "zmiany klimatyczne",
    "lodowiec": "topnienie lodowcow",
    "ocean": "wzrost poziomu oceanow",
    "wulkan": "aktywnosc wulkaniczna",
    "sejs": "aktywnosc sejsmiczna",
    "temperatura": "temperatura powietrza",
    "susza": "ryzyko suszy",
}


def summarize_series(values_map: dict) -> dict:
    values = [
        float(v)
        for v in values_map.values()
        if isinstance(v, (int, float)) and float(v) != -999.0
    ]
    years: dict[int, list[float]] = {}
    for key, value in values_map.items():
        if not isinstance(value, (int, float)) or float(value) == -999.0:
            continue
        text = str(key)
        try:
            year = int(text[:4])
        except ValueError:
            continue
        years.setdefault(year, []).append(float(value))

    yearly_mean = {str(year): round(sum(vals) / len(vals), 2) for year, vals in sorted(years.items()) if vals}
    trend = None
    if len(yearly_mean) >= 2:
        first_year, last_year = list(yearly_mean)[0], list(yearly_mean)[-1]
        trend = {
            "from_year": int(first_year),
            "to_year": int(last_year),
            "change_degC": round(yearly_mean[last_year] - yearly_mean[first_year], 2),
            "direction": "wzrost" if yearly_mean[last_year] > yearly_mean[first_year] else "spadek" if yearly_mean[last_year] < yearly_mean[first_year] else "bez zmiany",
        }

    return {
        "observations": len(values),
        "min": round(min(values), 2) if values else None,
        "max": round(max(values), 2) if values else None,
        "mean": round(sum(values) / len(values), 2) if values else None,
        "yearly_mean": yearly_mean,
        "trend": trend,
    }


async def build_regional_temperature(points: dict, region_name: str) -> dict:
    regional = await fetch_nasa_power_temperature_points(points, 2019, 2025)
    output = {
        "live_data": True,
        "provider": regional["provider"],
        "region": region_name,
        "period": regional["period"],
        "method": "one representative NASA POWER point per region; not an area-weighted polygon average",
        "points": {},
        "retrieved_at": regional["retrieved_at"],
    }
    for key, result in regional["points"].items():
        if "error" in result:
            output["points"][key] = result
            continue
        summary = summarize_series(result["data"])
        yearly_records = [{"date": year, "temperature_avg": value} for year, value in summary["yearly_mean"].items()]
        signals = build_signal_summary(yearly_records, anomaly_threshold=2.0)
        output["points"][key] = {
            "name": points[key].get("name", key),
            "location": result["location"],
            "source_url": result["source_url"],
            "data_quality": result.get("data_quality"),
            **summary,
            "anomalies": signals["anomalies"],
            "signal_summary": signals,
        }
    return output


async def build_analysis(question: str) -> tuple[str, str, list[str], dict, list[str]]:
    normalized = question.lower()
    detected = [label for keyword, label in KEYWORD_SIGNALS.items() if keyword in normalized]
    risk_level: Literal["brak_oceny", "niski", "umiarkowany", "wysoki"] = "brak_oceny"
    recommendations = [
        "Porownaj dane z co najmniej dwoch niezaleznych zrodel.",
        "Sprawdz trend w czasie, a nie tylko pojedynczy odczyt.",
        "Oznacz niepewnosc pomiaru i date ostatniej aktualizacji danych.",
    ]
    data: dict = {"live_data": False}
    sources: list[str] = []

    is_poland = any(word in normalized for word in ("województw", "wojewodztw", "polska", "polsce")) and "temperatur" in normalized
    is_central_eastern = any(word in normalized for word in ("europa srodkowa", "europa środkowa", "europa wschodnia", "europie srodkowej", "europie wschodniej")) and "temperatur" in normalized

    if is_poland:
        data = await build_regional_temperature(POLISH_VOIVODESHIPS, "Polska")
        data["method"] = "one representative NASA POWER point per voivodeship; not an area-weighted polygon average"
        sources = ["NASA POWER"]
    elif is_central_eastern:
        data = await build_regional_temperature(CENTRAL_EASTERN_EUROPE, "Europa Środkowa i Wschodnia")
        sources = ["NASA POWER"]
    elif any(word in normalized for word in ("temperatura", "klimat", "europ", "pogod")):
        try:
            nasa = await fetch_nasa_power_temperature(latitude=50.0, longitude=15.0, start_year=2019, end_year=2025)
            summary = summarize_series(nasa["data"])
            if summary["observations"]:
                data = {
                    "live_data": True, "provider": nasa["provider"], "parameter": nasa["parameter"], "unit": nasa["unit"],
                    "location": nasa["location"], "period": nasa["period"], "data_quality": nasa.get("data_quality"), **summary,
                    "retrieved_at": nasa["retrieved_at"], "source_url": nasa["source_url"],
                    "method": "single representative point; not a regional spatial average",
                }
                sources.append("NASA POWER")
        except DataSourceError as exc:
            data = {"live_data": False, "error": str(exc)}

    if not sources:
        sources = ["NASA POWER"]

    if data.get("live_data") and data.get("region") == "Polska":
        valid = [v for v in data["points"].values() if v.get("mean") is not None]
        response = f"Analiza temperatury Polski dla 16 wojewodztw. Pobrano rzeczywiste dane z NASA POWER za okres 2019-2025. Zastosowano po jednym punkcie reprezentatywnym na wojewodztwo; wynik nie jest jeszcze srednia powierzchniowa. Liczba poprawnie pobranych wojewodztw: {len(valid)}/16."
    elif data.get("live_data") and data.get("region") == "Europa Środkowa i Wschodnia":
        valid = [v for v in data["points"].values() if v.get("mean") is not None]
        response = f"Analiza temperatury Europy Środkowej i Wschodniej. Pobrano rzeczywiste dane z NASA POWER dla {len(valid)}/{len(CENTRAL_EASTERN_EUROPE)} punktów reprezentatywnych za okres 2019-2025. Trendy są liczone z rocznych średnich dla każdego punktu. Wynik nie jest jeszcze średnią powierzchniową regionu."
    elif data.get("live_data"):
        response = f"Analiza tematu: {question}. Pobrano rzeczywiste dane z {data['provider']} dla punktu referencyjnego {data['location']['latitude']}, {data['location']['longitude']}. Zakres danych: {data['period']['start']}-{data['period']['end']}. Średnia temperatura: {data['mean']} {data['unit']}, minimum: {data['min']} {data['unit']}, maksimum: {data['max']} {data['unit']}."
    else:
        response = f"Analiza tematu: {question}. Wykryte obszary: {', '.join(detected) if detected else 'ogolny stan srodowiska'}. Dla tego typu pytania nie ma jeszcze podlaczonego dedykowanego zrodla danych."

    return response, risk_level, recommendations, data, sources


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def home() -> str:
    return """<!doctype html><html lang="pl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#10201d"><link rel="manifest" href="/manifest.webmanifest"><title>OurPlanetAnalyzing</title><style>body{margin:0;font-family:system-ui,sans-serif;background:#eef4f2;color:#17211f}main{max-width:920px;margin:auto;padding:28px 18px}h1{margin:0}.sub{color:#50635e}.card{background:white;border:1px solid #d6e0dd;border-radius:16px;padding:18px;margin:14px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}.metric{padding:14px;background:#f5f8f7;border-radius:12px}.metric b{display:block;font-size:22px;margin-top:4px}button{font:inherit;padding:11px 14px;border:0;border-radius:10px;background:#205c50;color:white;font-weight:700}pre{white-space:pre-wrap;overflow:auto}</style></head><body><main><h1>🌍 OurPlanetAnalyzing</h1><p class="sub">Dziennik Planety · dane, trendy i anomalie</p><section class="card"><h2>📖 Dziennik Planety</h2><p id="status">Pobieram najnowsze dane…</p><div id="journal"></div></section><section class="card"><h2>📍 Legnica</h2><p id="legnica-status">Pobieram lokalny profil środowiskowy…</p><div id="legnica"></div></section><section class="card"><h2>🍄 Warunki grzybowe</h2><p id="mushroom-status">Pobieram indeks…</p><div id="mushroom"></div></section><section class="card"><h2>🔎 Analiza</h2><form id="analysis-form"><textarea id="question" required minlength="3" style="width:100%;min-height:90px;box-sizing:border-box">Jak zmieniala sie temperatura w Polsce i województwach?</textarea><br><button type="submit">Analizuj</button></form><pre id="result"></pre></section></main><script>
const j=document.getElementById("journal"),s=document.getElementById("status");
const esc=x=>String(x).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));
async function load(){try{const r=await fetch("/planet-journal");if(!r.ok)throw 0;const d=await r.json();s.textContent="Źródło: "+d.provider+" · okres: "+d.period.start+"–"+d.period.end;j.innerHTML="<div class='grid'><div class='metric'>Punkty<b>"+d.coverage.valid_points+"/"+d.coverage.total_points+"</b></div><div class='metric'>Kompletne serie<b>"+d.coverage.complete_points+"</b></div><div class='metric'>Anomalie<b>"+d.anomalies.count+"</b></div></div><p>"+d.observations.map(esc).join("<br>")+"</p><h3>Ograniczenia</h3><ul>"+d.limitations.map(x=>"<li>"+esc(x)+"</li>").join("")+"</ul><h3>Źródła</h3><p>"+d.source_urls.map(esc).join("<br>")+"</p>"}catch(e){s.textContent="Nie udało się pobrać Dziennika Planety."}}
async function loadMushrooms(){const el=document.getElementById("mushroom"),st=document.getElementById("mushroom-status");try{const r=await fetch("/legnica/mushrooms/history");if(!r.ok)throw 0;const d=await r.json();const h=d.history||[];const bars=h.map(x=>"<div style=\"display:flex;align-items:center;gap:8px;margin:5px 0\"><small style=\"width:78px\">"+esc(x.date.slice(5))+"</small><div style=\"height:12px;border-radius:8px;background:#dfe8e4;flex:1;overflow:hidden\"><div style=\"height:100%;width:"+x.score+"% ;background:#39735d\"></div></div><b style=\"width:28px\">"+x.score+"</b></div>").join("");st.textContent="Open-Meteo · ostatnie "+h.length+" dni";el.innerHTML=bars+"<p><small>Indeks orientacyjny oparty na pogodzie; nie potwierdza występowania grzybów.</small></p>"}catch(e){st.textContent="Nie udało się pobrać historii warunków grzybowych."}};loadMushrooms();async function loadLegnica(){const el=document.getElementById("legnica"),st=document.getElementById("legnica-status");try{const r=await fetch("/legnica/environment");if(!r.ok)throw 0;const d=await r.json();const q=d.data_quality||{};st.textContent="NASA POWER · "+d.period.start+"–"+d.period.end;el.innerHTML="<div class=\"grid\"><div class=\"metric\">Średnia<b>"+esc(d.summary.mean)+" °C</b></div><div class=\"metric\">Min<b>"+esc(d.summary.min)+" °C</b></div><div class=\"metric\">Max<b>"+esc(d.summary.max)+" °C</b></div><div class=\"metric\">Jakość<b>"+esc(q.quality||"brak")+"</b></div></div><p>To profil klimatyczny punktu NASA POWER, a nie prognoza pogody.</p>"}catch(e){st.textContent="Nie udało się pobrać danych Legnicy."}};loadLegnica();document.getElementById("analysis-form").addEventListener("submit",async e=>{e.preventDefault();const r=document.getElementById("result");r.textContent="Analizuję…";try{const x=await fetch("/analyze",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:document.getElementById("question").value,output_format:"json"})});r.textContent=JSON.stringify(await x.json(),null,2)}catch(e){r.textContent="Błąd połączenia z API."}});load();</script><script>if("serviceWorker" in navigator){navigator.serviceWorker.register("/sw.js").catch(()=>{});}</script></body></html>"""

@app.post("/analyze", response_model=AnalyzeResponse)
async def analyze(request: AnalyzeRequest) -> AnalyzeResponse:
    response, risk_level, recommendations, data, sources = await build_analysis(request.question)
    return AnalyzeResponse(response=response, risk_level=risk_level, recommendations=recommendations, sources=sources, data=data, generated_at=datetime.now(timezone.utc))


@app.post("/agent/analyze", response_model=AgentResponse)
async def agent_analyze(
    payload: AgentRequest,
    http_request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> AgentResponse:
    """Run the paid Planet Agent only for callers with the configured API token."""
    expected_token = os.getenv("PLANET_AGENT_API_TOKEN")
    if not expected_token or len(expected_token) < 32:
        record_security_event("auth_misconfigured", "high", "denied", "POST", "/agent/analyze", 503,
                              http_request.client.host if http_request.client else None)
        raise HTTPException(status_code=503, detail="Planet Agent authentication is not configured securely")
    supplied = x_api_key.encode("utf-8") if x_api_key else b""
    if not hmac.compare_digest(supplied, expected_token.encode("utf-8")):
        record_security_event("auth_failure", "medium", "denied", "POST", "/agent/analyze", 401,
                              http_request.client.host if http_request.client else None)
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    record_security_event("auth_success", "info", "allowed", "POST", "/agent/analyze", 200,
                          http_request.client.host if http_request.client else None)

    from planet_agent import run_planet_agent

    try:
        answer = await run_planet_agent(payload.question)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return AgentResponse(answer=answer)


@app.get("/legnica/mushrooms/history")
async def legnica_mushroom_history() -> dict:
    """Return the recent daily mushroom-condition signal for Legnica."""
    try:
        recent = await fetch_open_meteo_recent_weather(51.2070, 16.1619, 14)
    except DataSourceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    history = calculate_mushroom_history(recent)
    return {
        "place": "Legnica",
        "period": recent["period"],
        "provider": recent["provider"],
        "history": history,
        "method": "daily indicative signal from archived weather; not an observation of mushroom fruiting",
        "source_url": recent["source_url"],
        "retrieved_at": recent["retrieved_at"],
    }


@app.get("/legnica/mushrooms")
async def legnica_mushrooms() -> dict:
    """Return an indicative mushroom-condition score for Legnica."""
    try:
        weather = await fetch_open_meteo_forecast(51.2070, 16.1619, 7)
        recent = await fetch_open_meteo_recent_weather(51.2070, 16.1619, 7)
    except DataSourceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "place": "Legnica",
        "provider": weather["provider"],
        "period_days": 7,
        "conditions": calculate_mushroom_conditions(weather, recent),
        "weather": weather,
        "recent_weather": recent,
    }


@app.get("/legnica/weather")
async def legnica_weather() -> dict:
    """Return current weather and a seven-day forecast for Legnica."""
    try:
        forecast = await fetch_open_meteo_forecast(51.2070, 16.1619, 7)
    except DataSourceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {
        "place": "Legnica",
        **forecast,
        "method": "Open-Meteo forecast for the Legnica reference point; not a local station measurement",
    }


@app.get("/legnica/environment")
async def legnica_environment() -> dict:
    """Return a transparent NASA POWER temperature profile for Legnica."""
    nasa = await fetch_nasa_power_temperature(latitude=51.2070, longitude=16.1619, start_year=2019, end_year=2025)
    summary = summarize_series(nasa["data"])
    return {
        "place": "Legnica",
        "location": nasa["location"],
        "provider": nasa["provider"],
        "parameter": nasa["parameter"],
        "unit": nasa["unit"],
        "period": nasa["period"],
        "data_quality": nasa["data_quality"],
        "summary": summary,
        "source_url": nasa["source_url"],
        "method": "single NASA POWER point near Legnica; climate profile, not a live weather forecast",
        "retrieved_at": nasa["retrieved_at"],
    }


@app.get("/planet-journal")
async def planet_journal() -> dict:
    """Return a deterministic, source-aware Planet Journal entry for Poland."""
    analysis = await build_regional_temperature(POLISH_VOIVODESHIPS, "Polska")
    analysis["method"] = "one representative NASA POWER point per voivodeship; not an area-weighted polygon average"
    journal = build_planet_journal(analysis, title="Dziennik Planety — Polska")
    journal["markdown"] = render_weekly_journal_markdown(journal)
    return journal


@app.get("/security/status")
def security_status() -> dict:
    """Return non-sensitive Security Guard and audit telemetry."""
    return {**security_summary(), "audit": security_audit_summary()}


@app.get("/security/events")
def security_events(request: Request, limit: int = 50, x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> dict:
    """Return recent redacted security events to an authenticated operator."""
    expected_token = os.getenv("PLANET_AGENT_API_TOKEN")
    supplied = x_api_key.encode("utf-8") if x_api_key else b""
    client_host = request.client.host if request.client else None
    if not expected_token or len(expected_token) < 32:
        record_security_event("security_events_auth_misconfigured", "high", "denied", "GET", "/security/events", 503, client_host)
        raise HTTPException(status_code=503, detail="Security event access is not configured securely")
    if not hmac.compare_digest(supplied, expected_token.encode("utf-8")):
        record_security_event("security_events_auth_failure", "medium", "denied", "GET", "/security/events", 401, client_host)
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    record_security_event("security_events_auth_success", "info", "allowed", "GET", "/security/events", 200, client_host)
    return {"events": recent_security_events(limit), "audit": security_audit_summary()}


@app.post("/generate-report", response_model=ReportResponse)
async def generate_report(request: AnalyzeRequest) -> ReportResponse:
    response, risk_level, recommendations, data, sources = await build_analysis(request.question)
    generated_at = datetime.now(timezone.utc)
    report = {"question": request.question, "risk_level": risk_level, "analysis": response, "recommendations": recommendations, "sources": sources, "data": data}
    content = json.dumps(report, ensure_ascii=False, indent=2) if request.output_format == "json" else "# Raport OurPlanetAnalyzing\n\n" + json.dumps(report, ensure_ascii=False, indent=2)
    return ReportResponse(report_id=f"ourplanet-{generated_at.strftime('%Y%m%d%H%M%S')}", format=request.output_format, status="generated", summary=f"Raport wygenerowany dla pytania: {request.question}", content=content, generated_at=generated_at)


@app.get("/poland/voivodeships/temperature")
async def poland_voivodeships_temperature() -> dict:
    """Return live NASA POWER temperature summaries for all 16 Polish voivodeships."""
    result = await build_regional_temperature(POLISH_VOIVODESHIPS, "Polska")
    result["method"] = "one representative point per voivodeship"
    return result


@app.get("/poland/voivodeship-capitals/temperature")
async def voivodeship_capitals_temperature() -> dict:
    """Return live NASA POWER temperature summaries for 18 Polish voivodeship-capital cities."""
    result = await build_regional_temperature(VOIVODESHIP_CAPITALS, "Miasta wojewódzkie Polski")
    result["method"] = "one representative NASA POWER point per voivodeship-capital city"
    result["city_count"] = len(VOIVODESHIP_CAPITALS)
    return result


@app.get("/central-eastern-europe/temperature")
async def central_eastern_europe_temperature() -> dict:
    """Return live NASA POWER temperature summaries for Central and Eastern Europe."""
    return await build_regional_temperature(CENTRAL_EASTERN_EUROPE, "Europa Środkowa i Wschodnia")


@app.get("/sources")
def data_sources_status() -> dict:
    """Describe configured data providers without exposing credentials."""
    import os

    return {
        "generated_at": datetime.now(timezone.utc),
        "sources": [
            {
                "id": "nasa-power",
                "name": "NASA POWER",
                "status": "available",
                "coverage": "Global gridded meteorological and solar data",
                "authentication_required": False,
                "role": "Historical climate reference series",
            },
            {
                "id": "open-meteo",
                "name": "Open-Meteo",
                "status": "available",
                "coverage": "Forecast and recent weather for supported coordinates",
                "authentication_required": False,
                "role": "Weather context and local indicative signals",
            },
            {
                "id": "noaa-cdo",
                "name": "NOAA NCEI Climate Data Online",
                "status": "configured" if bool(os.getenv("NOAA_CDO_TOKEN")) else "needs_token",
                "coverage": "Station-based observations; availability depends on station and dataset",
                "authentication_required": True,
                "role": "Independent station-observation comparison",
                "documentation": "https://www.ncei.noaa.gov/cdo-web/webservices/v2",
            },
            {
                "id": "copernicus-cds",
                "name": "Copernicus Climate Data Store",
                "status": "planned",
                "coverage": "Climate reanalysis and satellite-derived products",
                "authentication_required": True,
                "role": "Future gridded climate and reanalysis integration",
                "documentation": "https://cds.climate.copernicus.eu/",
            },
            {
                "id": "usgs-water",
                "name": "USGS Water Data",
                "status": "planned",
                "coverage": "US monitoring sites and water datasets",
                "authentication_required": False,
                "role": "Future hydrology integration; not a Poland-wide monitoring source",
                "documentation": "https://api.water.usgs.gov/docs/",
            },
        ],
        "policy": "A provider marked available or configured is not proof that every requested location or date has observations. Check each response's provenance and quality metadata.",
    }


@app.get("/sources/noaa/station-data")
async def noaa_station_data(
    station_id: str,
    start_date: str,
    end_date: str,
    dataset_id: str = "GHCND",
    limit: int = 1000,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> dict:
    """Fetch NOAA CDO records for an authenticated caller-selected station."""
    access_token = os.getenv("NOAA_CDO_ACCESS_TOKEN")
    if not access_token or len(access_token) < 32:
        record_security_event("noaa_access_misconfigured", "high", "denied", "GET", "/sources/noaa/station-data", 503)
        raise HTTPException(status_code=503, detail="NOAA station API access is not configured securely")
    supplied = x_api_key.encode("utf-8") if x_api_key else b""
    if not hmac.compare_digest(supplied, access_token.encode("utf-8")):
        record_security_event("noaa_access_failure", "medium", "denied", "GET", "/sources/noaa/station-data", 401)
        raise HTTPException(status_code=401, detail="Invalid or missing API key")
    try:
        return await fetch_noaa_cdo_station_data(
            station_id=station_id,
            start_date=start_date,
            end_date=end_date,
            dataset_id=dataset_id,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except DataSourceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/status", response_model=StatusResponse)
def status() -> StatusResponse:
    return StatusResponse(status="ok", app_name="OurPlanetAnalyzing", version=app.version, generated_at=datetime.now(timezone.utc))
