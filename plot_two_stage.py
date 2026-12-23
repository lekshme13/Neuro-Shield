"""Compare per-attack recall for the earlier model and two-stage candidate."""

import argparse
import json
from pathlib import Path
from xml.sax.saxutils import escape


def render(report):
    split = report["chronological"]
    baseline = split["baseline"]["by_class"]
    candidate = split["test"]["expanded"]["strict_90"]["by_class"]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="940" height="590" viewBox="0 0 940 590" '
        'role="img" aria-labelledby="title desc">',
        '<title id="title">Attack recall on the February UNSW-NB15 capture</title>',
        '<desc id="desc">Percentage of each attack type correctly named. The two-stage model '
        'improves seven types and loses recall on Exploits and Fuzzers.</desc>',
        '<rect width="940" height="590" rx="16" fill="#f7fafc"/>',
        '<g font-family="Segoe UI,Arial,sans-serif">',
    ]

    def text(x, y, value, size=16, color="#153542", bold=False, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{700 if bold else 400}" '
                   f'fill="{color}" text-anchor="{anchor}">{escape(value)}</text>')

    text(24, 40, "Which attacks did the model name correctly?", 26, bold=True)
    text(24, 69, "UNSW-NB15   /   February capture   /   Recall by attack type   /   Detector cutoff 0.90")
    old, new = "#64748b", "#006b66"
    text(24, 110, "Attack type", bold=True)
    for tick in range(0, 101, 25):
        x = 201 + tick * 4
        text(x, 110, f"{tick}%", 14, anchor="middle")
        svg.append(f'<path d="M{x} 122 v384" stroke="#cddce3"/>')
    for x, label, color in ((702, "One stage", old), (808, "Two stages", new), (915, "Change", "#153542")):
        text(x, 110, label, 15, color, True, "end")
    for i, label in enumerate(report["labels"][1:]):
        y = 141 + 43 * i
        a, b = (100 * m[label]["recall"] for m in (baseline, candidate))
        text(24, y + 6, label)
        for value, offset, color, x in ((a, -10, old, 702), (b, 2, new, 808)):
            svg.append(f'<rect x="201" y="{y+offset}" width="{4*value:.2f}" height="9" rx="2" fill="{color}"/>')
            text(x, y + 6, f"{value:.2f}%", 16, color, True, "end")
        text(915, y + 6, f"{b-a:+.2f}", 16, new if b >= a else "#ab3f21", True, "end")
    text(24, 543, "Change is in percentage points. Missed attacks and wrong names both count as errors.", 15)
    text(24, 568, "The cutoff was explored after reviewing earlier results. See the report for counts and limitations.", 15)
    return "\n".join(svg + ["</g>", "</svg>", ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("chart", type=Path)
    args = parser.parse_args()
    content = render(json.loads(args.report.read_text(encoding="utf-8")))
    with args.chart.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)
