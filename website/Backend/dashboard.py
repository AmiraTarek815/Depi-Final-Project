import sqlite3
import sys
import threading
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from dash import Dash, Input, Output, dcc, html

# ---------------------------------------------------------------- data ----
# Points to <project_root>/database/road_safety.db regardless of cwd.
_BACKEND_DIR = Path(__file__).resolve().parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from database import ensure_database_downloaded

ROOT_DIR = _BACKEND_DIR.parent.parent
DB_PATH = ROOT_DIR / "database" / "road_safety.db"
DASH_ASSETS_DIR = _BACKEND_DIR / "assets"

ensure_database_downloaded(DB_PATH)
if not DB_PATH.exists():
    raise FileNotFoundError(f"Database not found: {DB_PATH}.")

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
AGE_ORDER = ["0 - 5", "6 - 10", "11 - 15", "16 - 20", "21 - 25", "26 - 35",
             "36 - 45", "46 - 55", "56 - 65", "66 - 75", "Over 75"]
SEV_ORDER = ["Fatal", "Serious", "Slight"]
SEV_COLORS = {"Fatal": "#DC2626", "Serious": "#D97706", "Slight": "#059669"}
DAY_GROUP = {"Monday": "Mon-Thu", "Tuesday": "Mon-Thu", "Wednesday": "Mon-Thu",
             "Thursday": "Mon-Thu", "Friday": "Friday", "Saturday": "Saturday",
             "Sunday": "Sunday"}
GROUP_ORDER = ["Mon-Thu", "Friday", "Saturday", "Sunday"]

_DATA_LOCK = threading.Lock()
_DATA_CACHE = {"count": -1, "collision": None, "vehicle": None, "casualty": None}
_HIST_CACHE = {"collision": None, "vehicle": None, "casualty": None}
_RESP_CACHE: dict = {}
_COLLISION_COLS = (
    "collision_index, collision_severity, number_of_vehicles, date, "
    "day_of_week, time, speed_limit, light_conditions, weather_conditions, "
    "urban_or_rural_area"
)


def _enrich_collision_df(col: pd.DataFrame) -> pd.DataFrame:
    if len(col) == 0:
        col["hour"] = pd.Series(dtype="float64")
        col["month"] = pd.Series(dtype="datetime64[ns]")
        col["day_group"] = pd.Series(dtype="object")
        col["is_severe"] = pd.Series(dtype="float64")
        return col
    col["hour"] = pd.to_datetime(col["time"], format="%H:%M", errors="coerce").dt.hour
    col["month"] = col["date"].dt.to_period("M").dt.to_timestamp()
    col["day_group"] = col["day_of_week"].map(DAY_GROUP)
    col["is_severe"] = col["collision_severity"].isin(["Fatal", "Serious"]).astype(float) * 100.0
    return col


def _get_data():
    """
    Return (collision, vehicle, casualty) DataFrames.
    Loads historical data once, then incrementally fetches only LIVE-% rows
    whenever new incidents are inserted into `collision`.
    """
    with _DATA_LOCK:
        conn = sqlite3.connect(DB_PATH, timeout=10.0)
        try:
            conn.execute("PRAGMA cache_size = -64000")
            conn.execute("PRAGMA temp_store = MEMORY")
            conn.execute("PRAGMA mmap_size = 268435456")

            cur_count = conn.execute("SELECT COUNT(*) FROM collision").fetchone()[0]
            if cur_count == _DATA_CACHE["count"] and _DATA_CACHE["collision"] is not None:
                return _DATA_CACHE["collision"], _DATA_CACHE["vehicle"], _DATA_CACHE["casualty"]

            hist_col = _HIST_CACHE["collision"]
            if hist_col is not None and cur_count >= len(hist_col):
                live_col = pd.read_sql(
                    f"SELECT {_COLLISION_COLS} FROM collision WHERE collision_index LIKE 'LIVE-%'",
                    conn, parse_dates=["date"],
                )
                live_veh = pd.read_sql(
                    "SELECT collision_index, vehicle_type FROM vehicle WHERE collision_index LIKE 'LIVE-%'",
                    conn,
                )
                live_cas = pd.read_sql(
                    "SELECT collision_index, casualty_class, sex_of_casualty, "
                    "age_band_of_casualty, casualty_severity FROM casualty WHERE collision_index LIKE 'LIVE-%'",
                    conn,
                )
                live_col = _enrich_collision_df(live_col)
                col = pd.concat([hist_col, live_col], ignore_index=True) if len(live_col) else hist_col
                veh = pd.concat([_HIST_CACHE["vehicle"], live_veh], ignore_index=True) if len(live_veh) else _HIST_CACHE["vehicle"]
                cas = pd.concat([_HIST_CACHE["casualty"], live_cas], ignore_index=True) if len(live_cas) else _HIST_CACHE["casualty"]
            else:
                col = pd.read_sql(f"SELECT {_COLLISION_COLS} FROM collision", conn, parse_dates=["date"])
                veh = pd.read_sql("SELECT collision_index, vehicle_type FROM vehicle", conn)
                cas = pd.read_sql(
                    "SELECT collision_index, casualty_class, sex_of_casualty, "
                    "age_band_of_casualty, casualty_severity FROM casualty",
                    conn,
                )
                col = _enrich_collision_df(col)

                is_live_col = col["collision_index"].astype(str).str.startswith("LIVE-")
                is_live_veh = veh["collision_index"].astype(str).str.startswith("LIVE-")
                is_live_cas = cas["collision_index"].astype(str).str.startswith("LIVE-")
                _HIST_CACHE["collision"] = col[~is_live_col].reset_index(drop=True)
                _HIST_CACHE["vehicle"] = veh[~is_live_veh].reset_index(drop=True)
                _HIST_CACHE["casualty"] = cas[~is_live_cas].reset_index(drop=True)
        finally:
            conn.close()

        _DATA_CACHE["count"] = cur_count
        _DATA_CACHE["collision"] = col
        _DATA_CACHE["vehicle"] = veh
        _DATA_CACHE["casualty"] = cas
        _RESP_CACHE.clear()
        return col, veh, cas


def empty_fig(title):
    f = go.Figure()
    f.update_layout(title=title, annotations=[dict(text="No data for these filters",
                    showarrow=False, font=dict(size=14))],
                    xaxis_visible=False, yaxis_visible=False)
    return f


def card(title, value_id, icon, accent):
    return html.Div(
        [
            html.Div(icon, className=f"kpi-icon {accent}"),
            html.Div(
                [html.Div(title, className="kpi-title"), html.Div(id=value_id, className="kpi-value")],
                className="kpi-copy",
            ),
        ],
        className="kpi",
    )


def graph(graph_id, title, subtitle, icon, span="span-6"):
    section_ids = {"fig-hourly": "patterns", "fig-speed": "road-conditions", "fig-light": "lighting", "fig-age": "casualties", "fig-class": "casualty-types", "fig-vehicle": "vehicles"}
    return html.Section(
        [
            html.Div(
                [
                    html.Div(icon, className="panel-icon"),
                    html.Div([html.H3(title), html.P(subtitle)], className="panel-heading-copy"),
                ],
                className="panel-heading",
            ),
            dcc.Graph(
                id=graph_id,
                config={"displayModeBar": False, "responsive": True},
                className="plot",
                style={"height": "285px"},
            ),
        ],
        className=f"panel {span}",
        id=section_ids.get(graph_id, f"section-{graph_id}"),
    )


def _build_layout():
    collision, _, _ = _get_data()
    min_d = collision["date"].min()
    max_d = collision["date"].max()
    live_n = int(collision["collision_index"].astype(str).str.startswith("LIVE-").sum())
    period_str = f"{min_d.strftime('%d %b %Y')} — {max_d.strftime('%d %b %Y')}"
    if live_n > 0:
        period_str += f" (+{live_n} live)"

    return html.Div(
        [
            html.Main(
                [
                    html.Header(
                        [
                            html.Div(
                                [
                                    html.Div("DATABASE ANALYTICS · HISTORICAL + LIVE INCIDENTS", className="source-kicker"),
                                    html.H2("UK STATS19 Comprehensive Analysis", className="section-heading"),
                                    html.P("Full collision, casualty, and vehicle breakdown from road_safety.db — updates automatically with every new incident"),
                                ],
                                className="page-heading",
                            ),
                            html.Div(
                                [
                                    html.Div("DATASET COVERAGE", className="updated-label"),
                                    html.Div(period_str, className="updated-value"),
                                ],
                                className="updated-pill",
                            ),
                        ],
                        className="topbar",
                        id="overview",
                    ),
                    html.Section(
                        [
                            html.Div(
                                [html.Span("▽", className="filter-symbol"), html.H2("Filters")],
                                className="filter-heading",
                            ),
                            html.Div(
                                [
                                    html.Div(
                                        [
                                            html.Label("Date range"),
                                            dcc.DatePickerRange(
                                                id="date-range",
                                                min_date_allowed=min_d,
                                                max_date_allowed=max_d,
                                                start_date=min_d,
                                                end_date=max_d,
                                                display_format="DD/MM/YYYY",
                                                className="date-filter",
                                                start_date_placeholder_text="Start date",
                                                end_date_placeholder_text="End date",
                                                number_of_months_shown=2,
                                                updatemode="bothdates",
                                            ),
                                        ],
                                        className="filter-control date-control",
                                    ),
                                    html.Div(
                                        [
                                            html.Label("Severity"),
                                            dcc.Dropdown(
                                                id="severity",
                                                options=[{"label": x, "value": x} for x in SEV_ORDER],
                                                multi=True,
                                                placeholder="All severities",
                                                className="dark-dropdown",
                                            ),
                                        ],
                                        className="filter-control",
                                    ),
                                    html.Div(
                                        [
                                            html.Label("Area"),
                                            dcc.Dropdown(
                                                id="area",
                                                options=[{"label": x, "value": x} for x in ["Urban", "Rural"]],
                                                multi=True,
                                                placeholder="All areas",
                                                className="dark-dropdown",
                                            ),
                                        ],
                                        className="filter-control",
                                    ),
                                    html.Div(
                                        [
                                            html.Label("Weather"),
                                            dcc.Dropdown(
                                                id="weather",
                                                options=[
                                                    {"label": x, "value": x}
                                                    for x in sorted(collision["weather_conditions"].dropna().unique())
                                                ],
                                                multi=True,
                                                placeholder="All weather",
                                                className="dark-dropdown",
                                            ),
                                        ],
                                        className="filter-control",
                                    ),
                                ],
                                className="filters-grid",
                            ),
                        ],
                        className="filters-panel",
                    ),
                    html.Div(
                        [
                            card("Total collisions", "kpi-collisions", "▣", "blue"),
                            card("Total casualties", "kpi-casualties", "✚", "violet"),
                            card("Fatal collisions", "kpi-fatal", "⚠", "red"),
                            card("Serious collisions", "kpi-serious", "⚠", "orange"),
                            card("Avg. vehicles / collision", "kpi-vehicles", "↗", "cyan"),
                        ],
                        className="kpis",
                    ),
                    html.Div(
                        [
                            graph("fig-trend", "Monthly collisions", "Collision volume per month, split by severity", "▥", "span-7"),
                            graph("fig-donut", "Severity share", "Share of collisions by severity", "◕", "span-5"),
                            graph("fig-hourly", "Hourly pattern", "Average collisions per day across weekday groups", "◷", "span-6"),
                            graph("fig-speed", "Speed limit impact", "Collision count and fatal / serious share", "↗", "span-3"),
                            graph("fig-light", "Lighting conditions", "Collisions by visibility and severity", "☼", "span-3"),
                            graph("fig-age", "Casualty age & sex", "Distribution of casualties across age groups", "♧", "span-5"),
                            graph("fig-class", "Casualty type", "Casualty class and severity breakdown", "▦", "span-3"),
                            graph("fig-vehicle", "Vehicle risk", "Fatal or serious collision share by vehicle type", "▣", "span-4"),
                        ],
                        className="dashboard-grid",
                    ),
                ],
                className="main-content",
            ),
        ],
        className="app-shell",
    )


def create_dash_app(requests_pathname_prefix: str = "/analytics/") -> Dash:
    """Create and configure the SERS STATS19 Dash application."""
    dash_app = Dash(
        __name__,
        assets_folder=str(DASH_ASSETS_DIR),
        requests_pathname_prefix=requests_pathname_prefix,
        routes_pathname_prefix="/",
    )
    dash_app.title = "SERS — STATS19 Analytics"
    dash_app.layout = _build_layout

    @dash_app.callback(
        Output("kpi-collisions", "children"),
        Output("kpi-casualties", "children"),
        Output("kpi-fatal", "children"),
        Output("kpi-serious", "children"),
        Output("kpi-vehicles", "children"),
        Output("fig-trend", "figure"),
        Output("fig-hourly", "figure"),
        Output("fig-donut", "figure"),
        Output("fig-speed", "figure"),
        Output("fig-light", "figure"),
        Output("fig-age", "figure"),
        Output("fig-class", "figure"),
        Output("fig-vehicle", "figure"),
        Input("date-range", "start_date"),
        Input("date-range", "end_date"),
        Input("severity", "value"),
        Input("area", "value"),
        Input("weather", "value"),
    )
    def _compute_figures(start, end, severity, area, weather):
        collision, vehicle, casualty = _get_data()
        cur_count = _DATA_CACHE["count"]
        start_dt = pd.to_datetime(start) if start else collision["date"].min()
        end_dt = pd.to_datetime(end) if end else collision["date"].max()

        cache_key = (
            cur_count,
            start_dt.strftime("%Y-%m-%d"),
            end_dt.strftime("%Y-%m-%d"),
            tuple(sorted(severity)) if severity else (),
            tuple(sorted(area)) if area else (),
            tuple(sorted(weather)) if weather else (),
        )
        if cache_key in _RESP_CACHE:
            return _RESP_CACHE[cache_key]

        df = collision[(collision["date"] >= start_dt) & (collision["date"] <= end_dt)]
        if severity:
            df = df[df["collision_severity"].isin(severity)]
        if area:
            df = df[df["urban_or_rural_area"].isin(area)]
        if weather:
            df = df[df["weather_conditions"].isin(weather)]

        if len(df) == len(collision):
            veh = vehicle
            cas = casualty
        else:
            ids = set(df["collision_index"])
            veh = vehicle[vehicle["collision_index"].isin(ids)]
            cas = casualty[casualty["collision_index"].isin(ids)]

        # KPIs
        k_col = f"{len(df):,}"
        k_cas = f"{len(cas):,}"
        k_fatal = f"{(df['collision_severity'] == 'Fatal').sum():,}"
        k_serious = f"{(df['collision_severity'] == 'Serious').sum():,}"
        k_veh = f"{df['number_of_vehicles'].mean():.2f}" if len(df) else "-"

        # 1. stacked area: monthly trend by severity
        trend = df.groupby(["month", "collision_severity"]).size().reset_index(name="collisions")
        f_trend = px.area(
            trend, x="month", y="collisions", color="collision_severity",
            category_orders={"collision_severity": SEV_ORDER},
            color_discrete_map=SEV_COLORS, title="Collisions per month (stacked by severity)",
        ) if len(df) else empty_fig("Collisions per month")

        # 2. hourly profile per day group: avg collisions per day
        n_days = (pd.Series(pd.date_range(start_dt, end_dt)).dt.day_name().map(DAY_GROUP)
                    .value_counts())
        hr = df.groupby(["day_group", "hour"]).size().reset_index(name="n")
        hr["avg_per_day"] = hr["n"] / hr["day_group"].map(n_days)
        f_hourly = px.line(
            hr, x="hour", y="avg_per_day", color="day_group", markers=True,
            category_orders={"day_group": GROUP_ORDER},
            color_discrete_sequence=["#615FFF", "#3B82F6", "#D97706", "#DC2626"],
            labels={"hour": "Hour of day", "avg_per_day": "Avg collisions per day", "day_group": ""},
            title="Hourly pattern by day of week",
        ) if len(df) else empty_fig("Hourly pattern by day of week")
        f_hourly.update_xaxes(dtick=2)

        # 3. donut: severity share
        sev = df["collision_severity"].value_counts().reindex(SEV_ORDER).dropna().reset_index()
        sev.columns = ["severity", "n"]
        f_donut = px.pie(
            sev, names="severity", values="n", hole=0.58, color="severity",
            color_discrete_map=SEV_COLORS, title="Severity share",
        ) if len(df) else empty_fig("Severity share")

        # 4. dual axis: collisions (bars) + % fatal or serious (line)
        sp = df.groupby("speed_limit").agg(
            collisions=("collision_index", "count"),
            severe=("is_severe", "mean"),
        ).reset_index()
        if len(sp):
            sp["speed_limit"] = sp["speed_limit"].astype(int).astype(str) + " mph"
            f_speed = make_subplots(specs=[[{"secondary_y": True}]])
            f_speed.add_bar(x=sp["speed_limit"], y=sp["collisions"], name="Collisions",
                            marker_color="#615FFF", secondary_y=False)
            f_speed.add_scatter(x=sp["speed_limit"], y=sp["severe"], name="% fatal or serious",
                                mode="lines+markers", line=dict(color="#DC2626", width=3),
                                secondary_y=True)
            f_speed.update_yaxes(title_text="Collisions", secondary_y=False)
            f_speed.update_yaxes(title_text="% fatal or serious", ticksuffix="%",
                                 rangemode="tozero", showgrid=False, secondary_y=True)
            f_speed.update_xaxes(type="category")
            f_speed.update_layout(title="Speed limit: collisions vs severity",
                                  legend=dict(orientation="h", y=1.1, x=0))
        else:
            f_speed = empty_fig("Speed limit: collisions vs severity")

        # 5. light conditions (stacked horizontal bars)
        light = df.groupby(["light_conditions", "collision_severity"]).size().reset_index(name="collisions")
        f_light = px.bar(
            light, x="collisions", y="light_conditions", color="collision_severity",
            orientation="h", category_orders={"collision_severity": SEV_ORDER},
            color_discrete_map=SEV_COLORS, title="Light conditions",
        ) if len(df) else empty_fig("Light conditions")
        f_light.update_yaxes(categoryorder="total ascending", title="")

        # 6. population pyramid: casualties by age band and sex
        age = (cas[cas["sex_of_casualty"].isin(["Male", "Female"])]
               .groupby(["age_band_of_casualty", "sex_of_casualty"]).size()
               .reset_index(name="n")
               .pivot(index="age_band_of_casualty", columns="sex_of_casualty", values="n")
               .reindex(index=AGE_ORDER, columns=["Male", "Female"]).fillna(0))
        f_age = go.Figure()
        if age.to_numpy().sum() > 0:
            top = age.to_numpy().max()
            f_age.add_bar(y=age.index, x=-age["Male"], name="Male", orientation="h",
                          marker_color="#615FFF", customdata=age["Male"],
                          hovertemplate="Male %{y}: %{customdata:,.0f}<extra></extra>")
            f_age.add_bar(y=age.index, x=age["Female"], name="Female", orientation="h",
                          marker_color="#38BDF8", customdata=age["Female"],
                          hovertemplate="Female %{y}: %{customdata:,.0f}<extra></extra>")
            ticks = [-top, -top / 2, 0, top / 2, top]
            f_age.update_layout(
                barmode="relative", title="Casualties by age and sex",
                xaxis=dict(tickvals=ticks, ticktext=[f"{abs(t):,.0f}" for t in ticks]),
                yaxis=dict(categoryorder="array", categoryarray=AGE_ORDER),
            )
        else:
            f_age = empty_fig("Casualties by age and sex")

        # 7. treemap: casualty type -> severity
        cc = cas.groupby(["casualty_class", "casualty_severity"]).size().reset_index(name="casualties")
        f_class = px.treemap(
            cc, path=["casualty_class", "casualty_severity"], values="casualties",
            color="casualty_severity",
            color_discrete_map={**SEV_COLORS, "(?)": "#F3F4F6"},
            title="Casualty type and severity",
        ) if len(cc) else empty_fig("Casualty type and severity")
        f_class.update_traces(textinfo="label+value")

        # 8. % fatal or serious per vehicle type
        sev_map = df.set_index("collision_index")["is_severe"]
        vs = veh.assign(sev=veh["collision_index"].map(sev_map))
        vt = vs.groupby("vehicle_type").agg(
            vehicles=("sev", "size"),
            severe=("sev", "mean"),
        ).reset_index()
        vt = vt[vt["vehicles"] >= 100].sort_values("severe")   # ignore tiny groups
        f_vehicle = px.bar(
            vt, x="severe", y="vehicle_type", orientation="h", color="severe",
            color_continuous_scale=[[0, "#059669"], [0.5, "#D97706"], [1, "#DC2626"]],
            text=vt["severe"].round(1).astype(str) + "%",
            custom_data=["vehicles"],
            labels={"severe": "% fatal or serious", "vehicle_type": ""},
            title="Share of collisions that are fatal or serious, by vehicle type (min. 100 vehicles)",
        ) if len(vt) else empty_fig("Fatal or serious share by vehicle type")
        f_vehicle.update_traces(hovertemplate="%{y}<br>%{x:.1f}% fatal or serious<br>"
                                "%{customdata[0]:,} vehicles<extra></extra>"
                                if len(vt) else None)
        f_vehicle.update_coloraxes(showscale=False)

        for f in (f_trend, f_hourly, f_donut, f_speed, f_light, f_age, f_class, f_vehicle):
            f.update_layout(margin=dict(l=10, r=10, t=50, b=10), legend_title_text="",
                            template="plotly_white",
                            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                            font=dict(family="Geist, system-ui, sans-serif", color="#364153", size=11),
                            title_font=dict(size=13, color="#101828"),
                            xaxis=dict(showgrid=True, gridcolor="#F3F4F6", zerolinecolor="#E5E7EB"),
                            yaxis=dict(showgrid=True, gridcolor="#F3F4F6", zerolinecolor="#E5E7EB"))

        res = (k_col, k_cas, k_fatal, k_serious, k_veh,
               f_trend, f_hourly, f_donut, f_speed, f_light, f_age, f_class, f_vehicle)
        if len(_RESP_CACHE) >= 16:
            _RESP_CACHE.clear()
        _RESP_CACHE[cache_key] = res
        return res

    @dash_app.callback(
        Output("kpi-collisions", "children"),
        Output("kpi-casualties", "children"),
        Output("kpi-fatal", "children"),
        Output("kpi-serious", "children"),
        Output("kpi-vehicles", "children"),
        Output("fig-trend", "figure"),
        Output("fig-hourly", "figure"),
        Output("fig-donut", "figure"),
        Output("fig-speed", "figure"),
        Output("fig-light", "figure"),
        Output("fig-age", "figure"),
        Output("fig-class", "figure"),
        Output("fig-vehicle", "figure"),
        Input("date-range", "start_date"),
        Input("date-range", "end_date"),
        Input("severity", "value"),
        Input("area", "value"),
        Input("weather", "value"),
    )
    def update(start, end, severity, area, weather):
        return _compute_figures(start, end, severity, area, weather)

    # Warm default Dash figures asynchronously so server startup isn't blocked
    threading.Thread(
        target=_compute_figures,
        args=(None, None, None, None, None),
        daemon=True,
    ).start()

    return dash_app


if __name__ == "__main__":
    create_dash_app(requests_pathname_prefix="/").run(debug=True)