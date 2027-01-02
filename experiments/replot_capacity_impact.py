"""Recreate the proposal's capacity-impact illustration as a vector figure."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from scipy.interpolate import PchipInterpolator


CAPACITY = np.arange(0.0, 7.01, 0.5)

# Approximate values digitized visually from the supplied source plot.
DG_LOSS = np.array(
    [0.20, 0.17, 0.15, 0.132, 0.120, 0.113, 0.114, 0.121, 0.137,
     0.157, 0.182, 0.215, 0.255, 0.301, 0.350]
)
DG_VOLTAGE_DEVIATION = np.array(
    [0.130, 0.108, 0.091, 0.075, 0.060, 0.047, 0.036, 0.026, 0.018,
     0.012, 0.008, 0.0055, 0.005, 0.007, 0.013]
)
SCB_LOSS = np.array(
    [0.20, 0.175, 0.161, 0.154, 0.158, 0.180, 0.220, 0.280, 0.370,
     0.480, 0.610, 0.740, 0.860, 0.980, 1.100]
)
SCB_VOLTAGE_DEVIATION = np.array(
    [0.130, 0.110, 0.095, 0.080, 0.066, 0.054, 0.045, 0.038, 0.033,
     0.030, 0.028, 0.027, 0.027, 0.029, 0.032]
)


def plot_curve(ax, x, y, color, y_limit, y_step, title, xlabel, ylabel):
    x_smooth = np.linspace(x.min(), x.max(), 300)
    y_smooth = PchipInterpolator(x, y)(x_smooth)
    minimum = int(np.argmin(y))

    ax.plot(x_smooth, y_smooth, color=color, linewidth=2.0)
    ax.scatter(
        [x[minimum]],
        [y[minimum]],
        s=24,
        facecolor="white",
        edgecolor=color,
        linewidth=1.2,
        zorder=3,
    )
    ax.set(
        title=title,
        xlabel=xlabel,
        ylabel=ylabel,
        xlim=(0, 7),
        ylim=(0, y_limit),
    )
    ax.set_xticks(np.arange(0, 7.1, 1))
    ax.set_yticks(np.arange(0, y_limit + y_step / 2, y_step))
    ax.grid(axis="y", color="#d9e0e5", linewidth=0.65)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color("#63717b")
    ax.tick_params(colors="#34434d", labelsize=8)
    ax.title.set_fontsize(9)
    ax.title.set_color("#1d2b34")
    ax.xaxis.label.set_size(8)
    ax.yaxis.label.set_size(8)


def main():
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
        }
    )
    fig, axes = plt.subplots(2, 2, figsize=(7.1, 4.3))

    plot_curve(
        axes[0, 0], CAPACITY, DG_LOSS, "#246b8e", 0.4, 0.1,
        "A. DG size - active loss", "DG size (MW)", "Active power loss (MW)"
    )
    plot_curve(
        axes[0, 1], CAPACITY, DG_VOLTAGE_DEVIATION, "#c65f16", 0.14, 0.02,
        "B. DG size - voltage deviation", "DG size (MW)", "Voltage deviation (p.u.)"
    )
    plot_curve(
        axes[1, 0], CAPACITY, SCB_LOSS, "#246b8e", 1.2, 0.2,
        "C. SCB capacity - active loss", "SCB capacity (MVAr)", "Active power loss (MW)"
    )
    plot_curve(
        axes[1, 1], CAPACITY, SCB_VOLTAGE_DEVIATION, "#c65f16", 0.14, 0.02,
        "D. SCB capacity - voltage deviation", "SCB capacity (MVAr)", "Voltage deviation (p.u.)"
    )

    fig.tight_layout(h_pad=1.5, w_pad=1.3)

    output = Path(__file__).resolve().parents[1] / "images" / "figure2_capacity_impact.pdf"
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        output,
        format="pdf",
        bbox_inches="tight",
        metadata={"Title": "Illustrative DG and SCB capacity impact"},
    )
    plt.close(fig)
    print(f"Wrote {output}")


if __name__ == "__main__":
    main()
