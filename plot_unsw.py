"""Render the comparison chart using only the saved aggregate results."""

import argparse
import json
from pathlib import Path
from xml.sax.saxutils import escape


def render(report):
    limit = report["validation_limit_per_1000"]
    models = report["models"]
    height = 172 + 42 * len(models)
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{height}" '
        f'viewBox="0 0 960 {height}" role="img" aria-labelledby="title desc">',
        '<title id="title">Attack detection and correct classification on UNSW-NB15</title>',
        '<desc id="desc">Each bar shows the percent of attacks flagged. The dark segment '
        'shows the subset also given the right attack type. Rates on the right count false '
        'alerts for every thousand normal flows.</desc>',
        f'<rect width="960" height="{height}" rx="16" fill="#f7fafc"/>',
        '<g font-family="Segoe UI, Arial, sans-serif" fill="#153542">',
    ]

    def label(x, y, value, size=15, bold=False, color="#153542", anchor="start"):
        lines.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{600 if bold else 400}" '
                     f'fill="{color}" text-anchor="{anchor}">{escape(str(value))}</text>')

    label(28, 38, "Which attacks did the models catch?", 25, True)
    label(28, 65, f'UNSW-NB15  /  {report["partitions"]["test"]:,} held-out flows', 16)
    label(28, 105, "Model", bold=True)
    label(310, 105, "Share of all attacks", bold=True)
    label(678, 105, "Flagged", bold=True, anchor="end")
    label(790, 105, "Right type", bold=True, color="#006258", anchor="end")
    label(930, 85, "False alerts", bold=True, anchor="end")
    label(930, 105, "per 1,000 normal", 14, anchor="end")
    for i, (name, model) in enumerate(models.items()):
        result = model["test"]
        recall = result["recall"]
        typed = result.get("correct_type_fraction_of_all_attacks")
        rate = result["false_alerts_per_1000_normal"]
        y = 138 + i * 42
        lines.append(f'<path d="M28 {y-24} H932" stroke="#d9e4eb"/>')
        label(28, y+2, name.replace(" / multiclass", " · 10 classes").replace(" / binary", " · binary"))
        for frac, color in ((1, "#e1e9ee"), (recall, "#73b3df"), (typed, "#007569")):
            if frac is not None:
                lines.append(f'<rect x="310" y="{y-12}" width="{280*frac:.2f}" height="16" fill="{color}"/>')
        if "cutoff" in model and model["cutoff"] is None:
            label(320, y+1, "No usable cutoff", 14, True, "#90382a")
        label(678, y+2, f"{recall:.2%}", anchor="end", bold=True)
        label(790, y+2, "—" if typed is None else f"{typed:.2%}", color="#006258", anchor="end")
        label(930, y+2, f"{rate:.2f}", color="#9f3b12" if rate > limit else "#153542",
              bold=rate > limit, anchor="end")
    label(28, height-24, f"Orange rates exceed the validation target of {limit} per 1,000. "
          "Binary models do not name attack types.", 15)
    return "\n".join(lines + ["</g>", "</svg>", ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    chart = render(json.loads(args.report.read_text(encoding="utf-8")))
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(chart)
