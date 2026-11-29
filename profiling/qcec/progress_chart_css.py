"""Shared CSS for progress_chart.py and bench_chart.py (light/dark tokens, cells, legend, tooltip, table)."""
CSS = r""".viz-root {
  color-scheme: light;
  --page: #f9f9f7; --surface-1: #fcfcfb; --cell-empty: #f0efec;
  --text-primary: #0b0b0b; --text-secondary: #52514e; --text-muted: #898781;
  --gridline: #e1e0d9; --border: rgba(11,11,11,0.10);
  --critical: #d03b3b; --accent: #2a78d6;
  --b0: #cde2fb; --b1: #9ec5f4; --b2: #6da7ec; --b3: #3987e5; --b4: #256abf; --b5: #184f95; --b6: #0d366b;
  --t0: #0b0b0b; --t1: #0b0b0b; --t2: #0b0b0b; --t3: #fff; --t4: #fff; --t5: #fff; --t6: #fff;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) .viz-root {
    color-scheme: dark;
    --page: #0d0d0d; --surface-1: #1a1a19; --cell-empty: #2c2c2a;
    --text-primary: #f0efec; --text-secondary: #c3c2b7; --text-muted: #898781;
    --gridline: #2c2c2a; --border: rgba(255,255,255,0.10);
    --accent: #3987e5;
    --b0: #0d366b; --b1: #184f95; --b2: #256abf; --b3: #3987e5; --b4: #6da7ec; --b5: #9ec5f4; --b6: #cde2fb;
    --t0: #fff; --t1: #fff; --t2: #fff; --t3: #fff; --t4: #0b0b0b; --t5: #0b0b0b; --t6: #0b0b0b;
  }
}
:root[data-theme="dark"] .viz-root {
  color-scheme: dark;
  --page: #0d0d0d; --surface-1: #1a1a19; --cell-empty: #2c2c2a;
  --text-primary: #f0efec; --text-secondary: #c3c2b7; --text-muted: #898781;
  --gridline: #2c2c2a; --border: rgba(255,255,255,0.10);
  --accent: #3987e5;
  --b0: #0d366b; --b1: #184f95; --b2: #256abf; --b3: #3987e5; --b4: #6da7ec; --b5: #9ec5f4; --b6: #cde2fb;
  --t0: #fff; --t1: #fff; --t2: #fff; --t3: #fff; --t4: #0b0b0b; --t5: #0b0b0b; --t6: #0b0b0b;
}
html, body { margin: 0; }
.viz-root {
  background: var(--page); color: var(--text-primary); min-height: 100vh; box-sizing: border-box;
  font-family: system-ui, -apple-system, "Segoe UI", sans-serif; padding: 24px;
}
figure { margin: 0 auto; max-width: 860px; background: var(--surface-1); border: 1px solid var(--border);
  border-radius: 12px; padding: 24px 28px; }
h1 { font-size: 18px; font-weight: 600; margin: 0 0 4px; }
.sub { font-size: 13px; color: var(--text-secondary); margin: 0 0 16px; line-height: 1.45; }
.toolbar { display: flex; justify-content: flex-end; margin-bottom: 8px; }
button { font: inherit; font-size: 13px; color: var(--text-primary); background: var(--surface-1);
  border: 1px solid var(--border); border-radius: 6px; padding: 4px 10px; cursor: pointer; }
button:hover { background: var(--cell-empty); }
.plot { display: grid; grid-template-columns: auto 1fr; gap: 0 10px; align-items: center; }
.ylab { writing-mode: vertical-rl; transform: rotate(180deg); font-size: 12px; color: var(--text-secondary); }
.grid { display: grid; gap: 2px; background: var(--surface-1); }
.hdr { font-size: 12px; color: var(--text-muted); font-variant-numeric: tabular-nums; }
.colhdr { text-align: center; padding-bottom: 6px; }
.rowhdr { text-align: right; padding-right: 8px; align-self: center; }
.cell { height: 52px; border-radius: 4px; display: flex; flex-direction: column; align-items: center;
  justify-content: center; font-size: 13px; line-height: 1.25; cursor: default; outline-offset: 1px; }
.cell .v { font-weight: 600; }
.cell .s { font-size: 11px; opacity: 0.85; }
.cell:hover, .cell:focus-visible { filter: brightness(1.08); outline: 2px solid var(--text-secondary); }
.cell.empty { background: var(--cell-empty); color: var(--text-secondary); }
.cell.pending { color: var(--text-muted); }
.icon-oom { color: var(--critical); font-weight: 700; }
.icon-run { color: var(--accent); }
.xlab { text-align: center; font-size: 12px; color: var(--text-secondary); margin-top: 8px; grid-column: 2; }
.legend { display: flex; flex-wrap: wrap; gap: 18px 28px; margin-top: 18px; font-size: 12px; color: var(--text-secondary); }
.scale { display: flex; flex-direction: column; gap: 4px; }
.scale .bar { display: flex; gap: 2px; }
.scale .sw { width: 64px; height: 10px; border-radius: 2px; }
.scale .ticks { display: flex; gap: 2px; }
.scale .ticks span { width: 64px; white-space: nowrap; text-align: center; font-size: 11px; color: var(--text-muted); }
.keys { display: flex; flex-direction: column; gap: 4px; justify-content: center; }
.note { font-size: 12px; color: var(--text-muted); margin: 14px 0 0; line-height: 1.45; }
.tip { position: fixed; pointer-events: none; background: var(--surface-1); color: var(--text-primary);
  border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; font-size: 12px;
  box-shadow: 0 4px 16px rgba(0,0,0,0.12); display: none; z-index: 10; min-width: 190px; }
.tip .t { color: var(--text-secondary); margin-bottom: 4px; }
.tip .row { display: flex; justify-content: space-between; gap: 16px; }
.tip .row b { font-variant-numeric: tabular-nums; }
.tip .row span { color: var(--text-secondary); }
table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 16px; }
th, td { padding: 5px 8px; border-bottom: 1px solid var(--gridline); text-align: right; font-variant-numeric: tabular-nums; }
th { color: var(--text-secondary); font-weight: 600; }
th:nth-child(3), td:nth-child(3) { text-align: left; }
[hidden] { display: none !important; }
"""
