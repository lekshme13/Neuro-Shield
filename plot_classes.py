"""Render a per-class recall chart from the full flow benchmark JSON."""

import argparse
import json
from pathlib import Path
from xml.sax.saxutils import escape


def render(report):
    labels = report["labels"]
    if len(labels) != 10 or len(set(labels)) != 10:
        raise ValueError("Expected ten different labels")
    panels = [report[split][model] for split in ("grouped", "chronological")
              for model in ("without_ports", "with_port_groups")]
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="920" height="680" viewBox="0 0 920 680" '
        'role="img" aria-labelledby="title description">',
        '<title id="title">Correct label rates for all ten classes</title>',
        '<desc id="description">Darker green represents a higher fraction of the actual '
        'examples of the category classified correctly. Two columns per test show the '
        'model without ports and the model with port groups.</desc>',
        '<rect width="920" height="680" rx="16" fill="#f7fafc"/>',
        '<g font-family="Segoe UI,Arial,sans-serif">',
    ]

    def text(x, y, value, size=16, bold=False, color="#153542", anchor="middle"):
        lines.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{600 if bold else 400}" '
                     f'fill="{color}" text-anchor="{anchor}">{escape(value)}</text>')

    text(28, 41, "How often was each label correct?", 25, True, anchor="start")
    text(28, 68, "XGBoost   /   Full UNSW-NB15 flows   /   Correct predictions as a share of each true class",
         16, anchor="start")
    positions = [312, 471, 650, 809]
    text(392, 109, "Grouped test", 18, True)
    text(730, 109, "Later capture", 18, True)
    for j, x in enumerate(positions):
        text(x, 137, "With port groups" if j % 2 else "Without ports", 15)
    text(28, 137, "True label", 15, True, anchor="start")
    for i, label in enumerate(labels):
        y = 165 + 41 * i
        text(28, y + 6, label, anchor="start")
        for j, x in enumerate(positions):
            counts = panels[j]["by_class"][label]
            rate = counts["correct"] / counts["rows"]
            if not 0 <= rate <= 1:
                raise ValueError("Invalid class counts")
            shade = ("#edf2f5", "#cee9e6", "#9bd4c9", "#58b3a3", "#147c70", "#00574f")[int(rate * 5.999)]
            lines.append(f'<rect x="{x-77}" y="{y-18}" width="154" height="36" rx="5" fill="{shade}"/>')
            text(x, y + 6, f"{rate:.1%}", 16, True, "#fff" if shade in ("#147c70", "#00574f") else "#153542")
    for index, (title, key) in enumerate([("Overall accuracy", "accuracy"), ("Mean class recall", "balanced_accuracy")]):
        y = 590 + 36 * index
        text(28, y, title, 16, True, anchor="start")
        for x, panel in zip(positions, panels):
            text(x, y, f"{panel[key]:.2%}", 16, True)
    text(28, 660, "Overall accuracy weights every row equally. Mean class recall weights each of the ten labels equally.",
         15, anchor="start")
    return "\n".join(lines + ["</g>", "</svg>", ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("chart", type=Path)
    args = parser.parse_args()
    svg = render(json.loads(args.report.read_text(encoding="utf-8")))
    with args.chart.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(svg)
