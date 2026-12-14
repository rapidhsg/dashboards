"""VIBE Board: builds vibe-board/data.json for the office VIBE screen (a game-show style slideshow).

Every count and dollar comes from the locked rr-metrics rules (rules/rr_metrics.py masks and metrics).
This file only picks the windows, ranks things and finds the fun facts (records, streaks, review shoutouts).
Who is on the sales team: rr-metrics settings.json. Names and roles shown: sales-scoreboard/config.json repDisplay.
Long Island only on the map (Long Island box). Photos, nicknames and the People slide: vibe-board/config.json. Quarterly goals: thermometer/goals.json.
Customer names, phones and addresses are never written: towns, zip codes and amounts only.
On any failure nothing is written (the board keeps the last good numbers) and an alert is emailed.
"""
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "shared"))
import dashlib  # noqa: E402

NAME = "VIBE Board"
CONFIG = json.loads((HERE / "config.json").read_text())
SCOREBOARD = json.loads((HERE.parent / "sales-scoreboard" / "config.json").read_text())
QGOALS = json.loads((HERE.parent / "thermometer" / "goals.json").read_text())
EPOCH = "2000-01-01"


def money(x):
    return round(float(x))


def first_last_initial(name):
    parts = str(name).split()
    if not parts:
        return "Rapid Team"
    return parts[0].title() if len(parts) == 1 else f"{parts[0].title()} {parts[-1][0].upper()}."


def town(x):
    return re.sub(r"\s*-\s*", "-", str(x).strip()).title() if isinstance(x, str) and x.strip() else None


def main():
    rr, df, data_dir, run_iso, run_dt = dashlib.load(NAME)
    today = pd.Timestamp(dashlib.report_day(run_dt))
    t_ymd = today.date().isoformat()
    year = today.year
    y0 = pd.Timestamp(year, 1, 1)
    q = dashlib.quarter_for(today.date())
    q0, q1 = pd.Timestamp(q["startDate"]), pd.Timestamp(q["endDate"])
    mon = today - pd.Timedelta(days=today.weekday())
    m0 = today.replace(day=1)
    ca, sp = df["Contract Amount"], df["Primary Salesperson"]

    # ---------- The Climb: year and quarter vs goal ----------
    ym = rr.metrics(df, y0, today)
    qm = rr.metrics(df, q0, today)
    ygoal = rr.S.get("goals", {}).get("yearly_sales_goal_by_year", {}).get(str(year))
    qg = QGOALS.get(q["label"], {})
    year_end = pd.Timestamp(year, 12, 31)
    climb = {
        "year": year, "sales": money(ym["sales"]), "goal": ygoal, "revenue": money(ym["revenue"]),
        "daysLeft": int((year_end - today).days), "yearShare": round(((today - y0).days + 1) / ((year_end - y0).days + 1), 4),
        "quarter": q["label"], "qSales": money(qm["sales"]), "qSalesGoal": qg.get("sales"),
        "qRevenue": money(qm["revenue"]), "qRevenueGoal": qg.get("revenue"),
        "qSits": qm["sits"], "qSitsGoal": qg.get("sits"),
        "qShare": round(((today - q0).days + 1) / ((q1 - q0).days + 1), 4), "qDaysLeft": int((q1 - today).days),
    }

    # ---------- Reps (fighters) ----------
    display = {r["fullName"]: r for r in SCOREBOARD.get("repDisplay", []) if r["fullName"] in rr.SALES_TEAM}
    roster = [r["fullName"] for r in SCOREBOARD.get("repDisplay", []) if r["fullName"] in display]
    roster += [n for n in rr.SALES_TEAM if n not in display]
    MQ = rr.masks(df, q0, today, reps=roster)
    MM = rr.masks(df, m0, today, reps=roster)
    MW = rr.masks(df, mon, today, reps=roster)
    MY = rr.masks(df, y0, today, reps=roster)
    MALL = rr.masks(df, EPOCH, today, reps=roster)
    appr = df["Approved Milestone Date"]
    week_start = appr - pd.to_timedelta(appr.dt.weekday, unit="D")
    qstart = appr.dt.to_period("Q").dt.start_time
    photos, nicks = CONFIG.get("photos", {}), CONFIG.get("nicknames", {})
    q_elapsed = climb["qShare"]

    reps = []
    for n in roster:
        r = sp == n
        sold_q, sits_q = int((MQ["close_sold_team"] & r).sum()), int((MQ["close_sits_team"] & r).sum())
        jq = MQ["jobs_sold"] & r
        # Streak: weeks in a row (Mon-Sun) with at least one sale, counting back from this week
        # (or from last week, so a Monday morning does not break it).
        weeks = set(week_start[MALL["jobs_sold"] & r].dropna())
        streak, wk = 0, mon if mon in weeks else mon - pd.Timedelta(days=7)
        while wk in weeks:
            streak += 1
            wk -= pd.Timedelta(days=7)
        # Best quarter ever before this one, by Sales $.
        past = ca[MALL["sales"] & r & (qstart < q0)].groupby(qstart[MALL["sales"] & r & (qstart < q0)]).sum()
        best_past = money(past.max()) if len(past) else 0
        qs = money(ca[MQ["sales"] & r].sum())
        pace = money(qs / q_elapsed) if q_elapsed else qs
        big = df.loc[jq].sort_values("Contract Amount", ascending=False).head(1)
        d = display.get(n, {})
        reps.append({
            "name": n, "short": d.get("short", n.upper()), "first": n.split()[0].title(),
            "role": d.get("role", "OUTSIDE SALES"), "photo": photos.get(n), "nickname": nicks.get(n),
            "week": {"amount": money(ca[MW["sales"] & r].sum()), "count": int((MW["jobs_sold"] & r).sum())},
            "month": {"amount": money(ca[MM["sales"] & r].sum()), "count": int((MM["jobs_sold"] & r).sum())},
            "quarter": {"amount": qs, "count": int(jq.sum())},
            "year": {"amount": money(ca[MY["sales"] & r].sum()), "count": int((MY["jobs_sold"] & r).sum())},
            "record": {"wins": sold_q, "losses": max(0, sits_q - sold_q)},
            "closeRate": round(sold_q / sits_q, 4) if sits_q else 0,
            "sits": int((MQ["sits"] & r).sum()),
            "avgTicket": money(ca[jq].sum() / jq.sum()) if jq.sum() else 0,
            "biggest": money(big["Contract Amount"].iloc[0]) if len(big) else 0,
            "streakWeeks": streak,
            "bestPastQuarter": best_past, "quarterPace": pace,
            "onPaceForBest": bool(best_past and pace > best_past and qs > 0),
        })
    # Data-driven titles, used when config.json has no nickname for a rep.
    def give(title, key):
        cands = [x for x in reps if key(x) > 0]
        if cands:
            best = max(cands, key=key)
            best.setdefault("titles", []).append(title)
    give("THE CLOSER", lambda x: x["closeRate"] if x["record"]["wins"] >= 3 else 0)
    give("BIG TICKET", lambda x: x["avgTicket"] if x["quarter"]["count"] >= 3 else 0)
    give("THE MACHINE", lambda x: x["quarter"]["count"])
    give("ON FIRE", lambda x: x["streakWeeks"] if x["streakWeeks"] >= 2 else 0)
    give("MONEY MAKER", lambda x: x["quarter"]["amount"])
    open_seats = max(0, SCOREBOARD.get("targetSlots", len(reps)) - len(reps))

    # ---------- Just Sold ticker (last 30 days, newest first) ----------
    ms = rr.masks(df, today - pd.Timedelta(days=30), today)["sales"]
    recent = df.loc[ms].sort_values(["Approved Milestone Date", "Job Number"], ascending=False).head(12)
    just_sold = []
    for _, x in recent.iterrows():
        who = x["Primary Salesperson"]
        # Only current reps are named; office accounts ("Marketing ...") and anyone else show as Rapid Team.
        shown = first_last_initial(display.get(who, {}).get("short", who)) if who in roster else "Rapid Team"
        just_sold.append({"rep": shown, "town": town(x["Job: Location City"]), "amount": money(x["Contract Amount"]),
                          "date": x["Approved Milestone Date"].date().isoformat(),
                          "trade": str(x["Job Trade Type"]) if isinstance(x["Job Trade Type"], str) else None,
                          "upgrade": x["Work Type"] == "Upgrade"})

    # ---------- Records and wins (this year, whole company) ----------
    my = rr.masks(df, y0, today)
    ys, yj = my["sales"], my["jobs_sold"]
    wk_tot = ca[ys].groupby(week_start[ys]).sum()
    mo_tot = ca[ys].groupby(appr[ys].dt.to_period("M")).sum()
    day_cnt = yj.groupby(appr[yj]).sum() if yj.any() else pd.Series(dtype=int)
    bigrow = df.loc[yj].sort_values("Contract Amount", ascending=False).head(1)
    mm_ = rr.masks(df, m0, today)
    same_day = int((mm_["jobs_sold"] & (df["Lead/Prospect to Approved (Days)"] == 0)).sum()) if "Lead/Prospect to Approved (Days)" in df else 0
    records = {
        "bestWeek": {"amount": money(wk_tot.max()), "week": wk_tot.idxmax().date().isoformat(),
                     "isThisWeek": wk_tot.idxmax() == mon} if len(wk_tot) else None,
        "thisWeek": money(wk_tot.get(mon, 0)),
        "bestMonth": {"amount": money(mo_tot.max()), "month": mo_tot.idxmax().strftime("%B")} if len(mo_tot) else None,
        "biggestSale": {"amount": money(bigrow["Contract Amount"].iloc[0]), "town": town(bigrow["Job: Location City"].iloc[0]),
                        "rep": first_last_initial(display.get(bigrow["Primary Salesperson"].iloc[0], {}).get("short", bigrow["Primary Salesperson"].iloc[0]))
                        if bigrow["Primary Salesperson"].iloc[0] in roster else "Rapid Team",
                        "date": bigrow["Approved Milestone Date"].iloc[0].date().isoformat()} if len(bigrow) else None,
        "mostJobsOneDay": {"count": int(day_cnt.max()), "date": day_cnt.idxmax().date().isoformat()} if len(day_cnt) else None,
        "sameDayClosesThisMonth": same_day,
        "jobsSoldThisYear": int(yj.sum()),
    }

    # ---------- Towns map (jobs sold, by zip: all time and this quarter) ----------
    try:
        import zipcodes
    except ImportError:
        zipcodes = None
    mall = rr.masks(df, EPOCH, today)["jobs_sold"]
    zc = df["Job: Location Zip Code"].astype(str).str.extract(r"(\d{5})")[0]
    all_z = zc[mall].value_counts()
    q_z = zc[MQ["jobs_sold"] | rr.masks(df, q0, today)["jobs_sold"]].value_counts()
    points = []
    for z, n in all_z.items():
        if zipcodes is None:
            break
        hit = zipcodes.matching(z)
        if hit and hit[0].get("lat") and 40.5 <= float(hit[0]["lat"]) <= 41.2 and -74.05 <= float(hit[0]["long"]) <= -71.8:
            points.append({"zip": z, "lat": round(float(hit[0]["lat"]), 4), "lng": round(float(hit[0]["long"]), 4),
                           "all": int(n), "q": int(q_z.get(z, 0))})
    towns_y = df.loc[yj, "Job: Location City"].map(town).dropna().value_counts().head(8)
    towns = {"points": points, "topYear": [{"town": k, "jobs": int(v)} for k, v in towns_y.items()],
             "townsAllTime": int(df.loc[mall, "Job: Location City"].map(town).dropna().nunique()),
             "townsThisQuarter": int(df.loc[rr.masks(df, q0, today)["jobs_sold"], "Job: Location City"].map(town).dropna().nunique())}

    # ---------- Reviews ----------
    rv = pd.read_csv(data_dir / "google_reviews_latest.csv")
    rv["d"] = pd.to_datetime(rv["created_utc"], utc=True).dt.tz_convert(dashlib.ET).dt.tz_localize(None)
    rv = rv[rv["d"] <= today + pd.Timedelta(days=1)]
    five = rv[rv["stars"] == 5]
    txt = five["text"].fillna("").astype(str).str.replace(r"\s+", " ", regex=True).str.strip()
    good = five[(txt.str.len() >= 50) & (txt.str.len() <= 340) & (five["d"] >= today - pd.Timedelta(days=150))].copy()
    good["t"] = txt[good.index]
    quotes = [{"text": x.t, "name": first_last_initial(x.reviewer), "location": x.location, "date": x.d.date().isoformat()}
              for x in good.sort_values("d", ascending=False).head(14).itertuples()]
    low = rv[rv["stars"] <= 3]
    # Shoutouts: team members named in 5-star reviews in the last 90 days. Reps match on first name + chat nicknames;
    # other people come from config.json shoutoutNames.
    people = {}
    for n in roster:
        alias = [n.split()[0]] + [a for a in (rr.S["sales_team"].get(n) or []) if isinstance(a, str)]
        people[display.get(n, {}).get("short", n).title()] = alias
    for k, v in CONFIG.get("shoutoutNames", {}).items():
        if not k.startswith("_"):
            people[k] = v
    recent5 = txt[five["d"] >= today - pd.Timedelta(days=90)]
    shout = []
    for who, alias in people.items():
        pat = r"\b(?:" + "|".join(re.escape(a) for a in set(alias) if len(a) >= 3) + r")\b"
        c = int(recent5.str.contains(pat, case=False, regex=True).sum()) if pat != r"\b(?:)\b" else 0
        if c:
            shout.append({"name": who, "mentions": c})
    shout.sort(key=lambda x: -x["mentions"])
    reviews = {
        "quotes": quotes,
        "fiveStarWeek": int((five["d"] >= mon).sum()), "fiveStarMonth": int((five["d"] >= m0).sum()),
        "fiveStarYear": int((five["d"] >= y0).sum()), "fiveStarAllTime": int(len(five)),
        "allTime": int(len(rv)), "avg": round(float(rv["stars"].mean()), 2) if len(rv) else None,
        "daysSinceBad": int((today - low["d"].max().normalize()).days) if len(low) else None,
        "byLocationYear": {k: int(v) for k, v in five[five["d"] >= y0]["location"].value_counts().items()},
        "shoutouts": shout[:6], "weeklyGoal": CONFIG.get("reviewsWeeklyGoal", 5),
    }

    # ---------- Fun numbers ----------
    mall_rev = rr.masks(df, EPOCH, today)
    year_bills_ft = ym["sales"] / 100 * 0.0043 / 12  # a $100 bill is about 0.0043 inches thick
    fun = {
        "homesProtected": int(mall_rev["jobs_installed"].sum()),
        "salesAllTime": money(ca[mall_rev["sales"]].sum()),
        "billStackFeet": round(year_bills_ft, 1),
        "sitsThisYear": ym["sits"], "leadsThisYear": ym["leads"],
        "avgTicketYear": money(ym["sales"] / ym["jobs_sold"]) if ym["jobs_sold"] else 0,
        "jobsInstalledThisYear": ym["jobs_installed"],
    }

    # ---------- Crew: every person on the team, tied to the numbers their seat owns ----------
    # Stat ids are chosen per person in config.json team[].stats. Every number comes from rr_metrics
    # (masks / metrics / scorecard): nothing is defined here.
    sc_vals = {}
    try:
        ex = rr.load_expenses(str(data_dir / "job_expenses_latest.csv"))
        sc = rr.scorecard(df, ex, str(data_dir / "Revenue_In_Progress_latest.csv"), report_date=today, data_date=run_iso,
                          reviews_path=str(data_dir / "google_reviews_latest.csv"))
        sc_vals = {r.Metric: r.Actual for r in sc.itertuples()}
        sc_week = sc.attrs.get("week", "")
    except Exception as e:  # a scorecard problem must not take the whole board down
        print("scorecard skipped:", e)
        sc_week = ""
    r30 = rr.masks(df, today - pd.Timedelta(days=30), today)
    t30 = rr.metrics(df, today - pd.Timedelta(days=30), today)
    team_q = ca[MQ["sales"] & sp.isin(roster)].sum()
    my_all = rr.masks(df, y0, today)
    five_y = int(((rv["stars"].astype(str) == "5") & (rv["d"] >= y0)).sum())
    def pct(a, b):
        return round(a / b * 100, 1) if b else None
    STATS = {
        "yearSales": (money(ym["sales"]), "M", f"Sold in {year}"),
        "yearPctGoal": (pct(ym["sales"], ygoal), "%", f"Of the {year} goal"),
        "homesProtected": (fun["homesProtected"], "N", "Homes protected, all time"),
        "fiveStarAllTime": (reviews["fiveStarAllTime"], "N", "5-star Google reviews"),
        "fiveStarYear": (five_y, "N", f"5-star reviews in {year}"),
        "teamSalesQ": (money(team_q), "M", f"Sales team, {q['label']}"),
        "closeRateR30": (pct(t30["close_sold_company"], t30["close_sits_company"]), "%", "Close rate, last 30 days"),
        "sitRateR30": (pct(t30["sits"], t30["appointments"]), "%", "Sit rate, last 30 days"),
        "revenueYear": (money(ym["revenue"]), "M", f"Revenue installed in {year}"),
        "gpR30": (sc_vals.get("GP% (R30)"), "%", "Gross profit, last 30 days"),
        "backlog": (sc_vals.get("Backlog $"), "M", "Backlog lined up"),
        "ar30": (sc_vals.get("A/R 30+"), "M", "A/R 30+ days"),
        "avgTicketR30": (sc_vals.get("AVG Ticket (R30)"), "M", "Avg ticket, last 30 days"),
        "scheduledWeek": (sc_vals.get("Scheduled This Week $"), "M", "On the schedule this week"),
        "jobsInstalledYear": (ym["jobs_installed"], "N", f"Roofs installed in {year}"),
        "jobsInstalledQ": (qm["jobs_installed"], "N", f"Roofs installed, {q['label']}"),
        "upgradesYear": (money(ym["upgrades"]), "M", f"Upgrades installed in {year}"),
        "leadsYear": (ym["leads"], "N", f"Leads in {year}"),
        "apptsYear": (ym["appointments"], "N", f"Appointments set in {year}"),
        "sitsYear": (ym["sits"], "N", f"Homeowners sat in {year}"),
        "jobsSoldYear": (ym["jobs_sold"], "N", f"Jobs sold in {year}"),
    }
    by_rep = {r["name"]: r for r in reps}
    crew = []
    for t in CONFIG.get("team", []):
        if not t.get("name"):
            continue
        photo = t.get("photo") if t.get("photo") and (HERE / t["photo"]).exists() else None
        stats = []
        rep = by_rep.get(t.get("rep"))
        if rep:  # sales reps: their own numbers this quarter and year
            stats = [{"v": rep["year"]["amount"], "f": "M", "l": f"Sold in {year}"},
                     {"v": rep["year"]["count"], "f": "N", "l": f"Homeowners signed in {year}"},
                     {"v": rep["quarter"]["amount"], "f": "M", "l": f"Sold, {q['label']}"}]
            if rep["quarter"]["amount"] == rep["year"]["amount"] and rep.get("avgTicket"):  # new this quarter: show average ticket instead of a repeat
                stats[2] = {"v": rep["avgTicket"], "f": "M", "l": f"Average ticket, {q['label']}"}
        for sid in t.get("stats", []):
            if sid.startswith("soldBy:"):
                who = sid.split(":", 1)[1]
                v = money(ca[my_all["sales"] & (sp == who)].sum())
                stats.append({"v": v, "f": "M", "l": f"Sold personally in {year}"})
            elif sid in STATS and STATS[sid][0] is not None:
                v, f, l = STATS[sid]
                stats.append({"v": v, "f": f, "l": l})
        crew.append({"name": t["name"], "role": t.get("role", ""), "photo": photo, "does": t.get("does", [])[:4],
                     "stats": stats[:3], "rep": bool(rep), "tag": t.get("tag", ""),
                     "group": t.get("group") or ("Sales" if rep else "Team")})

    data = {
        "updated": run_dt.isoformat(timespec="seconds"), "reportDate": t_ymd,
        "freshness": dashlib.freshness(run_iso),
        "climb": climb, "reps": reps, "openSeats": open_seats, "justSold": just_sold, "records": records,
        "towns": towns, "reviews": reviews, "fun": fun, "crew": crew,
        "people": {k: v for k, v in CONFIG.get("people", {}).items() if not k.startswith("_")},
        "values": CONFIG.get("values", []), "tagline": CONFIG.get("tagline"),
        "team": [t for t in CONFIG.get("team", []) if t.get("photo") and (HERE / t["photo"]).exists()],
        "slideSeconds": CONFIG.get("slideSeconds", 15), "weather": CONFIG.get("weather"),
    }
    bad = []
    if not reps:
        bad.append("no reps on the board")
    if climb["sales"] <= 0 and today.dayofyear > 7:
        bad.append("year sales is $0")
    if bad:
        dashlib.fail(NAME, "BLOCKED by validation gate", bad)
    out = dashlib.write(HERE, data)
    print(f"OK {NAME} -> {out}: {t_ymd} (AccuLynx run {run_iso}): year sales {climb['sales']:,}, reps {len(reps)}, "
          f"just sold {len(just_sold)}, quotes {len(quotes)}, map points {len(points)}")


if __name__ == "__main__":
    main()
