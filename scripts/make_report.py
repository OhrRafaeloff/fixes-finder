"""Build docs/img/*.png and docs/fixes-finder-report.pdf from results/summary-*.json.

    uv run --group report python scripts/make_report.py

Reads only committed summary files, so anyone can rebuild the report from the repo.
"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER  # noqa: E402
from reportlab.lib.pagesizes import letter  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import inch  # noqa: E402
from reportlab.platypus import (  # noqa: E402
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# Fill these in before sending the PDF out. Left empty, they are not printed.
AUTHOR = "OhrRafaeloff"
REPO_URL = "github.com/OhrRafaeloff/fixes-finder"

AGENT = "agent-gemini-3.5-flash-lite+blame"
AGENT_NO_HINT = "agent-gemini-3.5-flash-lite"
MODEL = "Gemini 3.5 Flash-Lite"

# Palette (validated categorical slots 1-2 + neutral inks).
SZZ_C, AGENT_C = "#257de0", "#f47230"
INK, INK2, GRID, BASE = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
NEUTRAL, NEUTRAL_LIGHT = "#8a8a8a", "#d4d4d4"

RESULTS, DOCS = Path("results"), Path("docs")
IMG = DOCS / "img"

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.edgecolor": BASE,
        "axes.labelcolor": INK2,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.titlecolor": INK,
        "axes.titlesize": 11,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "savefig.dpi": 200,
        "savefig.bbox": "tight",
    }
)


def load(split: str) -> dict | None:
    path = RESULTS / f"summary-{split}.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else None


def pct(x: float) -> str:
    return f"{x:.0%}"


# --- charts -------------------------------------------------------------------


def accuracy_chart(summaries: dict[str, dict], out: Path) -> None:
    """Small multiples: one panel per split, top-1 / top-3, SZZ vs agent on the SAME cases."""
    fig, axes = plt.subplots(1, len(summaries), figsize=(7.2, 2.8), sharey=True, squeeze=False)
    for ax, (split, s) in zip(axes[0], summaries.items(), strict=True):
        h = s["head_to_head"][AGENT]
        szz, agent, n = h["szz"], h["agent"], h["cases"]
        x = [0, 1]
        w = 0.36
        for offset, m, color, label in (
            (-w / 2, szz, SZZ_C, "SZZ (git blame)"),
            (w / 2, agent, AGENT_C, "Agent"),
        ):
            if not m:
                continue
            vals = [m["top1"], m["top3"]]
            bars = ax.bar(
                [i + offset for i in x], vals, w * 0.92, color=color, label=label, zorder=3
            )
            for b, v in zip(bars, vals, strict=True):
                ax.text(
                    b.get_x() + b.get_width() / 2,
                    v + 0.02,
                    pct(v),
                    ha="center",
                    va="bottom",
                    fontsize=9,
                    color=INK,
                )
        ax.set_xticks(x, ["top-1", "top-3"])
        ax.set_ylim(0, 1.05)
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
        ax.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
        ax.tick_params(length=0)
        ax.set_title(f"{split} split ({n} cases)")
    axes[0][0].legend(frameon=False, loc="upper left", fontsize=9)
    fig.savefig(out)
    plt.close(fig)


def head_to_head_chart(summaries: dict[str, dict], out: Path) -> None:
    """Stacked bar per split: who got top-1 right on the same cases."""
    order = [
        ("both", "Both right", NEUTRAL),
        ("only agent", "Only agent", AGENT_C),
        ("only szz", "Only SZZ", SZZ_C),
        ("neither", "Neither", NEUTRAL_LIGHT),
    ]
    rows = [
        (split, s["head_to_head"][AGENT])
        for split, s in summaries.items()
        if AGENT in s["head_to_head"]
    ]
    fig, ax = plt.subplots(figsize=(7.2, 0.55 + 0.55 * len(rows)))
    for y, (_split, h) in enumerate(rows):
        left = 0
        for key, _, color in order:
            v = h.get(key, 0)
            if v:
                ax.barh(y, v, left=left, color=color, height=0.6, edgecolor="white", linewidth=2)
                text = "#0b0b0b" if color == NEUTRAL_LIGHT else "white"
                ax.text(
                    left + v / 2,
                    y,
                    str(v),
                    ha="center",
                    va="center",
                    color=text,
                    fontsize=9,
                    fontweight="bold",
                )
            left += v
    ax.set_yticks(range(len(rows)), [f"{split} ({h['cases']})" for split, h in rows])
    ax.invert_yaxis()
    ax.set_xticks([])
    ax.spines[["bottom", "left"]].set_visible(False)
    ax.tick_params(length=0)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for _, _, c in order]
    ax.legend(
        handles,
        [lbl for _, lbl, _ in order],
        ncol=4,
        frameon=False,
        fontsize=9,
        loc="lower left",
        bbox_to_anchor=(0, 1.0),
    )
    fig.savefig(out)
    plt.close(fig)


def misses_chart(s: dict, out: Path) -> None:
    """Why top-1 misses missed, SZZ vs agent (counts)."""
    cats = ["culprit was a suspect, picked another", "culprit not in blame at all", "no answer"]
    labels = [
        "Culprit was a blame suspect,\nbut another was ranked first",
        "Culprit not in blame at all",
        "No usable answer",
    ]
    h = s["head_to_head"][AGENT]  # same cases for both methods
    szz, agent = h["szz"]["misses"], h["agent"]["misses"]
    # Drop categories neither method hit, so an all-zero row doesn't take up space.
    keep = [i for i, c in enumerate(cats) if szz.get(c, 0) or agent.get(c, 0)]
    cats, labels = [cats[i] for i in keep], [labels[i] for i in keep]
    fig, ax = plt.subplots(figsize=(7.2, 0.7 * len(cats) + 0.4))
    h = 0.36
    for offset, m, color, name in ((-h / 2, szz, SZZ_C, "SZZ"), (h / 2, agent, AGENT_C, "Agent")):
        vals = [m.get(c, 0) for c in cats]
        bars = ax.barh(
            [i + offset for i in range(len(cats))],
            vals,
            h * 0.92,
            color=color,
            label=name,
            zorder=3,
        )
        for b, v in zip(bars, vals, strict=True):
            ax.text(
                v + 0.2, b.get_y() + b.get_height() / 2, str(v), va="center", fontsize=9, color=INK
            )
    ax.set_yticks(range(len(cats)), labels)
    ax.invert_yaxis()
    ax.grid(axis="x", color=GRID, linewidth=0.8, zorder=0)
    ax.tick_params(length=0)
    ax.set_xlabel("top-1 misses (cases)")
    ax.legend(frameon=False, fontsize=9, loc="upper right")
    fig.savefig(out)
    plt.close(fig)


def pipeline_chart(out: Path) -> None:
    steps = [
        ("Bug fix", "Fixes: tag\nremoved"),
        ("git blame", "last touchers of\nchanged lines"),
        ("LLM agent", "read-only\ngit tools"),
        ("Top 3", "checked: real,\nolder commits"),
        ("Score", "vs. the real\nFixes: tag"),
    ]
    fig, ax = plt.subplots(figsize=(8.2, 1.4))
    ax.set_xlim(0, len(steps))
    ax.set_ylim(0, 1)
    ax.axis("off")
    for i, (title, sub) in enumerate(steps):
        accent = AGENT_C if title == "LLM agent" else SZZ_C if title == "git blame" else BASE
        box = FancyBboxPatch(
            (i + 0.06, 0.08),
            0.82,
            0.84,
            boxstyle="round,pad=0,rounding_size=0.08",
            facecolor="#f7f7f7",
            edgecolor=accent,
            linewidth=1.6,
        )
        ax.add_patch(box)
        ax.text(
            i + 0.47,
            0.7,
            title,
            ha="center",
            va="center",
            fontsize=9.5,
            fontweight="bold",
            color=INK,
        )
        ax.text(i + 0.47, 0.34, sub, ha="center", va="center", fontsize=7.5, color=INK2)
        if i < len(steps) - 1:
            ax.annotate(
                "",
                xy=(i + 1.06, 0.5),
                xytext=(i + 0.88, 0.5),
                arrowprops={"arrowstyle": "-|>", "color": INK2, "lw": 1.2},
            )
    fig.savefig(out)
    plt.close(fig)


# --- PDF ----------------------------------------------------------------------

styles = getSampleStyleSheet()
H1 = ParagraphStyle(
    "H1",
    parent=styles["Title"],
    fontName="Helvetica-Bold",
    fontSize=24,
    leading=28,
    textColor=INK,
    alignment=0,
    spaceAfter=4,
)
SUB = ParagraphStyle(
    "Sub", parent=styles["Normal"], fontSize=12.5, leading=16, textColor=INK2, spaceAfter=10
)
H2 = ParagraphStyle(
    "H2",
    parent=styles["Heading2"],
    fontName="Helvetica-Bold",
    fontSize=14,
    leading=18,
    textColor=INK,
    spaceBefore=10,
    spaceAfter=6,
)
BODY = ParagraphStyle(
    "Body", parent=styles["Normal"], fontSize=10, leading=14.2, textColor=INK, spaceAfter=6
)
SMALL = ParagraphStyle("Small", parent=BODY, fontSize=8.5, leading=11.5, textColor=INK2)
BULLET = ParagraphStyle("Bullet", parent=BODY, leftIndent=12, bulletIndent=2, spaceAfter=3)
TILE_NUM = ParagraphStyle(
    "TileNum", parent=BODY, fontName="Helvetica-Bold", fontSize=22, leading=26, alignment=TA_CENTER
)
TILE_LBL = ParagraphStyle("TileLbl", parent=SMALL, alignment=TA_CENTER)


def img(path: Path, width: float) -> Image:
    from reportlab.lib.utils import ImageReader

    w, h = ImageReader(str(path)).getSize()
    return Image(str(path), width=width, height=width * h / w)


def tiles(items: list[tuple[str, str, str]]) -> Table:
    """Stat tiles: (number, label, color)."""
    cells = [
        [Paragraph(f'<font color="{c}">{num}</font>', TILE_NUM), Paragraph(lbl, TILE_LBL)]
        for num, lbl, c in items
    ]
    t = Table(
        [[c[0] for c in cells], [c[1] for c in cells]],
        colWidths=[7.0 * inch / len(items)] * len(items),
    )
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f7f7f7")),
                ("LINEAFTER", (0, 0), (-2, -1), 2, colors.white),
                ("TOPPADDING", (0, 0), (-1, 0), 10),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    return t


def table(rows: list[list[str]], widths: list[float]) -> Table:
    data = [
        [
            Paragraph(
                c,
                SMALL
                if r
                else ParagraphStyle("th", parent=SMALL, textColor=INK, fontName="Helvetica-Bold"),
            )
            for c in row
        ]
        for r, row in enumerate(rows)
    ]
    t = Table(data, colWidths=[w * inch for w in widths], repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor(BASE)),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor(GRID)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return t


def footer(canvas, doc) -> None:  # noqa: ANN001
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor(INK2))
    canvas.drawString(
        0.75 * inch, 0.5 * inch, "fixes-finder" + (f"  ·  {REPO_URL}" if REPO_URL else "")
    )
    canvas.drawRightString(7.75 * inch, 0.5 * inch, f"{doc.page}")
    canvas.restoreState()


def build_pdf(summaries: dict[str, dict], narrative: dict[str, list[str]], out: Path) -> None:
    final = summaries.get("test") or summaries["dev"]
    fsplit = "test" if "test" in summaries else "dev"
    h = final["head_to_head"][AGENT]
    a, z = h["agent"], h["szz"]  # same cases for both
    cost = final["methods"][AGENT]["cost"] or {}

    story: list = [Paragraph("fixes-finder", H1)]
    story.append(
        Paragraph(
            "Can an LLM agent find the commit that introduced a Linux kernel "
            "bug, given only the fix?",
            SUB,
        )
    )
    if AUTHOR:
        story.append(Paragraph(AUTHOR, SMALL))
    story.append(
        tiles(
            [
                (
                    pct(a["top1"]),
                    "agent top-1 on the held-out test set"
                    if fsplit == "test"
                    else "agent top-1 (dev set)",
                    AGENT_C,
                ),
                (pct(z["top1"]), "SZZ baseline (git blame) top-1, same cases", SZZ_C),
                (pct(a["top3"]), "agent top-3", AGENT_C),
                (f"{cost.get('median_seconds', 0):.0f}s", "median time per bug", INK),
            ]
        )
    )
    story.append(Spacer(1, 10))
    for p in narrative["intro"]:
        story.append(Paragraph(p, BODY))
    story.append(Paragraph("How it works", H2))
    story.append(img(IMG / "pipeline.png", 7.0 * inch))
    story.append(Spacer(1, 4))
    for p in narrative["how"]:
        story.append(Paragraph(p, BULLET, bulletText="•"))

    story.append(PageBreak())
    story.append(Paragraph("Results", H2))
    story.append(img(IMG / "accuracy.png", 5.6 * inch))
    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            "Same cases, head to head (top-1)",
            ParagraphStyle("h3", parent=BODY, fontName="Helvetica-Bold"),
        )
    )
    story.append(img(IMG / "head_to_head.png", 5.8 * inch))
    story.append(Spacer(1, 6))
    for p in narrative["results"]:
        story.append(Paragraph(p, BODY))

    story.append(Paragraph(f"Why misses happen ({fsplit} set)", H2))
    story.append(img(IMG / "misses.png", 6.6 * inch))
    for p in narrative["misses"]:
        story.append(Paragraph(p, BODY))

    story.append(PageBreak())
    story.append(Paragraph("Engineering highlights", H2))
    for p in narrative["engineering"]:
        story.append(Paragraph(p, BULLET, bulletText="•"))
    story.append(Paragraph("Limitations and next steps", H2))
    for p in narrative["limits"]:
        story.append(Paragraph(p, BULLET, bulletText="•"))
    story.append(Paragraph("Numbers at a glance", H2))
    rows = [["Split", "Method", "Cases", "Top-1", "Top-3", "Median tokens", "Median time"]]
    names = {
        "szz": "SZZ, whole split",
        AGENT: f"Agent ({MODEL}) + blame evidence",
        AGENT_NO_HINT: f"Agent ({MODEL}), no blame evidence",
    }
    for split, s in summaries.items():
        entries = [(names.get(k, k), m, m["cost"]) for k, m in s["methods"].items()]
        if AGENT in s["head_to_head"]:
            same = s["head_to_head"][AGENT]["szz"]
            if same["cases"] != s["methods"]["szz"]["cases"]:  # else it repeats the row above
                entries.append((f"SZZ, on the agent's {same['cases']} cases", same, None))
        for name, m, c in entries:
            rows.append(
                [
                    split,
                    name,
                    str(m["cases"]),
                    pct(m["top1"]),
                    pct(m["top3"]),
                    f"{c['median_tokens'] / 1000:.0f}k" if c else "-",
                    f"{c['median_seconds']:.0f}s" if c else "&lt;1s",
                ]
            )
    story.append(table(rows, [0.5, 2.6, 0.6, 0.6, 0.6, 1.1, 1.0]))

    doc = SimpleDocTemplate(
        str(out),
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.7 * inch,
        bottomMargin=0.75 * inch,
        title="fixes-finder report",
        author=AUTHOR or "fixes-finder",
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)


def results_text(summaries: dict[str, dict]) -> list[str]:
    """One sentence per split, straight from the numbers (no hand-typed results)."""
    out = []
    for split, s in summaries.items():
        h = s["head_to_head"].get(AGENT)
        if not h:
            continue
        a_hits = h.get("both", 0) + h.get("only agent", 0)
        z_hits = h.get("both", 0) + h.get("only szz", 0)
        out.append(
            f"<b>{split.capitalize()}</b> ({h['cases']} cases): the agent's first guess was "
            f"right {a_hits} times, SZZ's {z_hits} times. The agent alone was right on "
            f"{h.get('only agent', 0)}, SZZ alone on {h.get('only szz', 0)}."
        )
    pilot = summaries.get("dev", {}).get("methods", {}).get(AGENT_NO_HINT)
    if pilot:
        out.append(
            f"<b>Ablation:</b> in a {pilot['cases']}-case pilot without the blame evidence the "
            f"agent scored {pct(pilot['top1'])} top-1. It rarely called git blame on its own "
            "and guessed from commit titles instead, so blame evidence now seeds the first "
            "message."
        )
    return out


def misses_text(s: dict) -> list[str]:
    a = s["methods"][AGENT]["misses"]
    beyond = a.get("culprit not in blame at all", 0)
    total = sum(a.values())
    return [
        f"{beyond} of the agent's {total} top-1 misses were cases where the real culprit is "
        "<b>not among the commits git blame names</b> for the changed lines, typically "
        "because the fix only adds code (a missing check has no old line to blame) or a later "
        "refactor rewrote the buggy lines. That is the ceiling of any blame-based method, and "
        "the clearest place to improve: following code back through refactors."
    ]


def update_readme(summaries: dict[str, dict], path: Path = Path("README.md")) -> None:
    """Rewrite the table between the results markers in README.md."""
    lines = [
        "| Split | Cases | Agent top-1 | Agent top-3 | SZZ top-1 | SZZ top-3 | "
        "Agent only right | SZZ only right | Median tokens / time |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for split, s in summaries.items():
        h = s["head_to_head"].get(AGENT)
        if not h:
            continue
        c = s["methods"][AGENT]["cost"] or {}
        lines.append(
            f"| {split} | {h['cases']} | **{pct(h['agent']['top1'])}** | {pct(h['agent']['top3'])} "
            f"| {pct(h['szz']['top1'])} | {pct(h['szz']['top3'])} | {h.get('only agent', 0)} "
            f"| {h.get('only szz', 0)} | {c.get('median_tokens', 0) / 1000:.0f}k / "
            f"{c.get('median_seconds', 0):.0f}s |"
        )
    lines.append("")
    lines.append(
        f"Agent = {MODEL} (free tier) + blame evidence. Both methods scored on the same cases."
    )
    text = path.read_text("utf-8")
    start, end = "<!-- results:start -->", "<!-- results:end -->"
    head, rest = text.split(start)
    _, tail = rest.split(end)
    path.write_text(f"{head}{start}\n" + "\n".join(lines) + f"\n{end}{tail}", "utf-8", newline="\n")


def main() -> None:
    from narrative import NARRATIVE  # scripts/narrative.py: the prose, kept apart from layout

    IMG.mkdir(parents=True, exist_ok=True)
    summaries = {s: d for s in ("dev", "test") if (d := load(s))}
    final = summaries.get("test") or summaries["dev"]
    NARRATIVE["results"] = results_text(summaries)
    NARRATIVE["misses"] = misses_text(final)
    pipeline_chart(IMG / "pipeline.png")
    accuracy_chart(summaries, IMG / "accuracy.png")
    head_to_head_chart(summaries, IMG / "head_to_head.png")
    misses_chart(final, IMG / "misses.png")
    build_pdf(summaries, NARRATIVE, DOCS / "fixes-finder-report.pdf")
    update_readme(summaries)
    print("wrote", DOCS / "fixes-finder-report.pdf")


if __name__ == "__main__":
    main()
