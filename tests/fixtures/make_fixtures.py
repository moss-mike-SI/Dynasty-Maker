"""Regenerate the synthetic fixture files. Every player and team here is invented.

uv run python tests/fixtures/make_fixtures.py
"""

import csv
import random
from pathlib import Path

HERE = Path(__file__).parent
SK = {"G": 3, "A": 2, "PPP": 0.5, "SOG": 0.2, "HIT": 0.3, "BLK": 0.6}
GK = {"W": 2, "L": -0.25, "OTL": 0.5, "GA": -1, "SV": 0.2, "SO": 0.5}
NHL = [
    "ANA",
    "BOS",
    "BUF",
    "CGY",
    "CAR",
    "CHI",
    "COL",
    "CBJ",
    "DAL",
    "DET",
    "EDM",
    "FLA",
    "LA",
    "MIN",
    "MTL",
    "NSH",
    "NJ",
    "NYI",
    "NYR",
    "OTT",
    "PHI",
    "PIT",
    "SJ",
    "SEA",
    "STL",
    "TB",
    "TOR",
    "UTA",
    "VAN",
    "VGK",
    "WSH",
    "WPG",
]
FIRST = [
    "Aldo",
    "Brisk",
    "Corin",
    "Dace",
    "Eskil",
    "Fenn",
    "Garo",
    "Haldor",
    "Ivo",
    "Jory",
    "Kesh",
    "Lund",
    "Marek",
    "Noor",
    "Orrin",
    "Pell",
    "Quill",
    "Rast",
    "Soren",
    "Tavi",
    "Ulric",
    "Vesk",
    "Wynn",
    "Yarro",
    "Zev",
]
LAST = [
    "Ashgrove",
    "Blackwood",
    "Crestfall",
    "Dunmere",
    "Eastholm",
    "Frostvik",
    "Greyling",
    "Hollowell",
    "Ironside",
    "Juniper",
    "Kettleby",
    "Larkspur",
    "Moorcroft",
    "Northam",
    "Oakhurst",
    "Pinecrest",
    "Quarry",
    "Ravensworth",
    "Stonebridge",
    "Thornbury",
    "Underhill",
    "Valemont",
    "Westbrook",
]


def main() -> None:
    rnd = random.Random(2027)
    names: set[str] = set()

    def name() -> str:
        while True:
            n = f"{rnd.choice(FIRST)} {rnd.choice(LAST)}"
            if n not in names:
                names.add(n)
                return n

    rows = []
    for pos, n in (("C", 110), ("LW", 70), ("RW", 70), ("D", 130), ("G", 50)):
        for _ in range(n):
            t = rnd.random() ** 1.7
            r = {
                "Player": name(),
                "Team": rnd.choice(NHL),
                "Pos": pos,
                "Eligible_Pos": pos,
                "League_Slot": "G" if pos == "G" else ("D" if pos == "D" else "F"),
            }
            if pos == "G":
                gp = round(25 + 35 * t)
                sa = gp * rnd.uniform(26, 30)
                sv_pct = 0.895 + 0.02 * t
                st = {
                    "W": round(gp * (0.4 + 0.2 * t), 1),
                    "L": round(gp * 0.35, 1),
                    "OTL": round(gp * 0.1, 1),
                    "SA": round(sa, 1),
                    "SV": round(sa * sv_pct, 1),
                    "SO": round(2 * t, 1),
                }
                st["GA"] = round(st["SA"] - st["SV"], 1)
                pts = sum(GK[k] * st[k] for k in GK)
            else:
                d = pos == "D"
                st = {
                    "G": round((4 if d else 8) + (14 if d else 38) * t, 1),
                    "A": round((12 if d else 12) + (45 if d else 55) * t, 1),
                    "SOG": round(90 + 210 * t, 1),
                    "HIT": round(rnd.uniform(15, 170), 1),
                    "BLK": round(rnd.uniform(70, 170) if d else rnd.uniform(10, 60), 1),
                }
                st["PPP"] = round((st["G"] + st["A"]) * rnd.uniform(0.15, 0.35), 1)
                pts = sum(SK[k] * st[k] for k in SK)
            r.update(st)
            r["League_Proj_FPts"] = round(pts, 2)
            rows.append(r)
    cols = [
        "Player",
        "Team",
        "Pos",
        "Eligible_Pos",
        "League_Slot",
        "Injury_Status",
        "ESPN_Rank",
        "Yahoo_Rank",
        "ECR",
        "ESPN_ADP",
        "Yahoo_ADP",
        "Avg_ADP",
        "G",
        "A",
        "PTS",
        "PlusMinus",
        "PIM",
        "PPG",
        "PPA",
        "PPP",
        "SOG",
        "HIT",
        "BLK",
        "W",
        "L",
        "OTL",
        "GAA",
        "SV_PCT",
        "SO",
        "SA",
        "GA",
        "SV",
        "League_Proj_FPts",
    ]
    with open(HERE / "projections_synthetic.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    # 12 teams, snake draft by projected points with roster shape 13F 7D 3G (23 = 22 active + 1 IR)
    order = sorted(rows, key=lambda r: -r["League_Proj_FPts"] + rnd.uniform(-25, 25))
    need = {"F": 13, "D": 7, "G": 3}
    teams = [{"team_id": str(i + 1), "name": f"Fixture Team {i + 1}"} for i in range(12)]
    left = {t["team_id"]: dict(need) for t in teams}
    roster = []
    for rnd_no in range(sum(need.values())):
        seq = teams if rnd_no % 2 == 0 else list(reversed(teams))
        for t in seq:
            for p in order:
                g = p["League_Slot"]
                if left[t["team_id"]][g] > 0:
                    left[t["team_id"]][g] -= 1
                    roster.append(
                        {
                            "team_id": t["team_id"],
                            "player": p["Player"],
                            "pos": p["Pos"],
                            "nhl_team": p["Team"],
                            "slot": "",
                        }
                    )
                    order.remove(p)
                    break
    # one IR player per team: its last forward pick
    for t in teams:
        last_f = [
            r
            for r in roster
            if r["team_id"] == t["team_id"] and r["pos"] != "D" and r["pos"] != "G"
        ][-1]
        last_f["slot"] = "IR"
    for i, t in enumerate(teams):
        t.update(wins=str(5 + (i * 7) % 6), losses=str(5 + (i * 5) % 6), ties="0")
    lg = HERE / "league"
    lg.mkdir(exist_ok=True)
    with open(lg / "teams.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["team_id", "name", "wins", "losses", "ties"])
        w.writeheader()
        w.writerows(teams)
    with open(lg / "rosters.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["team_id", "player", "pos", "nhl_team", "slot"])
        w.writeheader()
        w.writerows(roster)

    # injuries: three rostered players and one free agent
    inj_players = [roster[3], roster[40], roster[100]] + [
        {"player": order[0]["Player"], "pos": order[0]["Pos"], "nhl_team": order[0]["Team"]}
    ]
    with open(HERE / "injuries_synthetic.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "Report_Date",
                "Team",
                "Player",
                "Pos",
                "Status",
                "Est_Return_Date",
                "Note_Date",
                "Note",
            ]
        )
        for i, p in enumerate(inj_players):
            w.writerow(
                [
                    "2026-12-01",
                    p["nhl_team"],
                    p["player"],
                    p["pos"],
                    ["Injured Reserve", "Day-To-Day", "Out", "Injured Reserve"][i],
                    ["2027-01-15", "2026-12-03", "2026-12-20", "2027-02-01"][i],
                    "2026-11-30",
                    "Synthetic note.",
                ]
            )
    print(f"{len(rows)} players, {len(roster)} roster rows")


if __name__ == "__main__":
    main()
