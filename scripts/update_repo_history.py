"""Refresh the README chart from public GitHub data. Requires gh and matplotlib."""
import csv
import io
import json
import subprocess
from collections import Counter, deque
from datetime import date, timedelta, timezone
from email.parser import HeaderParser
from email.utils import parsedate_to_datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
REPO = "lankerr/2026-glados-checkin"


def api(path, pages=False, accept="application/vnd.github+json"):
    flags = ["--paginate", "--slurp"] if pages else []
    raw = subprocess.check_output(["gh", "api", *flags, "-H", "Accept: " + accept, "repos/" + path])
    data = json.loads(raw)
    return [row for page in data for row in page] if pages else data


def csv_text(header, rows):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return output.getvalue()


def main():
    # Date the snapshot by GitHub's response, independent of the machine running gh.
    raw = subprocess.check_output(["gh", "api", "--include", "repos/" + REPO]).decode("utf-8")
    headers, _, body = raw.replace("\r\n", "\n").partition("\n\n")
    stamp = HeaderParser().parsestr(headers.partition("\n")[2])["Date"]
    today = parsedate_to_datetime(stamp).astimezone(timezone.utc).date()
    repository = json.loads(body)
    stars = api(REPO + "/stargazers?per_page=100", True, "application/vnd.github.star+json")
    times = sorted(row["starred_at"] for row in stars)
    forks = {}
    queue = deque([REPO])
    while queue:
        for fork in api(queue.popleft() + "/forks?per_page=100", True):
            if fork["id"] in forks:
                continue
            forks[fork["id"]] = fork["created_at"]
            if fork["forks_count"]:
                queue.append(fork["full_name"])
    daily_stars = Counter(t[:10] for t in times)
    daily_forks = Counter(t[:10] for t in forks.values())
    day = date.fromisoformat(repository["created_at"][:10])
    rows = []
    s = f = 0
    while day <= today:
        s += daily_stars[day.isoformat()]
        f += daily_forks[day.isoformat()]
        rows.append((day, s, f))
        day += timedelta(days=1)
    totals = (repository["stargazers_count"], repository["forks_count"], repository["subscribers_count"])
    path = DOCS / "repo-count-snapshots.csv"
    snapshots = {r[0]: r[1:] for r in list(csv.reader(path.read_text().splitlines()))[1:]}
    snapshots[today.isoformat()] = totals
    plt.rcParams.update({"svg.fonttype": "none", "svg.hashsalt": "glados-history"})
    fig, (ax, counts) = plt.subplots(1, 2, figsize=(11, 4), width_ratios=[3, 1.3], layout="constrained")
    dates, st, fo = zip(*rows)
    ax.step(dates, fo, where="post", color="#176253", label=f"Visible fork network ({f})")
    ax.step(dates, st, where="post", color="#ae6a15", label=f"Current stargazers ({s})")
    ax.set_title(f"GLaDOS repository history   |   {today} UTC", loc="left")
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=8))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.grid(axis="y", alpha=0.2)
    ax.set_ylim(bottom=0)
    ax.legend(loc="upper left", frameon=False)
    for index, (name, color, marker) in enumerate([("Forks","#176253","s"),("Stars","#ae6a15","o"),("Watchers","#62589c","D")]):
        column = (1,0,2)[index]
        points = [(date.fromisoformat(k), int(v[column])) for k,v in sorted(snapshots.items()) if str(v[column]) != ""]
        if points:
            x, y = zip(*points)
            counts.scatter(x, y, color=color, marker=marker, label=name)
    counts.set_title("Official snapshots", loc="left")
    counts.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=2, maxticks=4))
    counts.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
    counts.legend(loc="center left", frameon=False)
    counts.grid(axis="y", alpha=0.2)
    svg = io.StringIO()
    fig.savefig(svg, format="svg", metadata={"Date": None})
    (DOCS / "assets/star-fork-history.svg").write_text("\n".join(line.rstrip() for line in svg.getvalue().splitlines()) + "\n", encoding="utf-8")
    plt.close(fig)
    (DOCS / "star-fork-history.csv").write_text(csv_text(("date","stars","visible_network_forks"), rows), encoding="utf-8")
    (ROOT / "star_history.json").write_text(json.dumps(times) + "\n", encoding="utf-8")
    path.write_text(csv_text(("date_utc","stars","forks","watchers"), sorted((k,*v) for k,v in snapshots.items())), encoding="utf-8")
    readme = ROOT / "README.md"
    contents = readme.read_text(encoding="utf-8")
    start, end = "<!-- repo-counts -->", "<!-- /repo-counts -->"
    left, rest = contents.split(start)
    _, right = rest.split(end)
    caption = f"**GitHub API · {today} UTC · {totals[0]} Stars · {totals[1]} Forks · {totals[2]} Watchers**"
    readme.write_text(left + start + "\n" + caption + "\n" + end + right, encoding="utf-8")
    print(f"{caption}; rebuilt from {s} current stargazers and {f} visible forks")


if __name__ == "__main__":
    main()
