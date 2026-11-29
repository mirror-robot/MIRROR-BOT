"""Plot the simulated follower_arm run (CSV from `test_motion --csv`)
and render an animated arm view.  Usage: python plot_sim.py sim.csv out_dir"""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter

PWM_FREQ, PULSE_MIN, PULSE_MAX = 50.0, 600.0, 2400.0
NAMES = ["0 base", "1 shoulder", "2 elbow", "3 wrist pitch", "4 wrist roll", "5 gripper"]


def ticks_to_angle(ticks):
    us = ticks / (4096.0 * PWM_FREQ / 1e6)
    return (us - PULSE_MIN) / (PULSE_MAX - PULSE_MIN) * 180.0


def load(path):
    series = {c: ([], []) for c in range(6)}
    with open(path) as f:
        for row in csv.DictReader(f):
            t, ch, tk = int(row["t_ms"]) / 1000.0, int(row["channel"]), int(row["ticks"])
            series[ch][0].append(t)
            series[ch][1].append(ticks_to_angle(tk))
    return series


def plot(series, out):
    fig, axes = plt.subplots(6, 1, figsize=(11, 9), sharex=True)
    for ch, ax in enumerate(axes):
        t, a = series[ch]
        ax.step(t, a, where="post", lw=1.6)
        ax.set_ylim(85, 115)
        ax.set_yticks([90, 110])
        ax.set_ylabel(NAMES[ch], rotation=0, ha="right", va="center", fontsize=9)
        ax.grid(alpha=0.3)
    axes[-1].set_xlabel("time (s)   - each joint moves 90 -> 110 -> 90, one at a time")
    fig.suptitle("Follower v1 wiggle - simulated servo angle per joint")
    fig.tight_layout()
    fig.savefig(out / "wiggle_timeline.png", dpi=110)
    plt.close(fig)


def zoom(series, out):
    t, a = series[2]
    n0 = next(i for i, v in enumerate(a) if i and v != a[0]) - 1
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(t[n0:n0 + 32], a[n0:n0 + 32], "o-", ms=4)
    ax.set_title("One smoothMove (90 -> 110, 600 ms, 50 Hz): ease in / ease out")
    ax.set_xlabel("time (s)")
    ax.set_ylabel("angle (deg)")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out / "smoothmove_zoom.png", dpi=110)
    plt.close(fig)


def animate(series, out):
    dt = 0.04
    end = max(s[0][-1] for s in series.values())
    times = [i * dt for i in range(int(end / dt) + 1)]

    def angle_at(ch, tt):
        ts, an = series[ch]
        v = an[0]
        for x, y in zip(ts, an):
            if x <= tt:
                v = y
            else:
                break
        return v

    fig, ax = plt.subplots(figsize=(7, 4))
    bars = ax.bar(range(6), [90] * 6, color="#3b82f6")
    ax.axhline(90, color="gray", lw=0.8)
    ax.set_ylim(80, 120)
    ax.set_xticks(range(6))
    ax.set_xticklabels([n.replace(" ", "\n", 1) for n in NAMES], fontsize=8)
    ax.set_ylabel("servo angle (deg)")
    title = ax.set_title("")

    def update(k):
        tt = times[k]
        for ch, b in enumerate(bars):
            v = angle_at(ch, tt)
            b.set_height(v)
            b.set_color("#ef4444" if abs(v - 90) > 0.5 else "#3b82f6")
        title.set_text(f"Follower v1 wiggle   t = {tt:5.2f} s")
        return list(bars) + [title]

    anim = FuncAnimation(fig, update, frames=len(times), blit=False)
    anim.save(out / "wiggle_animation.gif", writer=PillowWriter(fps=25))
    plt.close(fig)


if __name__ == "__main__":
    csv_path, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    data = load(csv_path)
    plot(data, out_dir)
    zoom(data, out_dir)
    animate(data, out_dir)
    print("wrote plots to", out_dir)
