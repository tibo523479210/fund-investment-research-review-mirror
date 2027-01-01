# penetration recompute: coverage = w_etf * top10_pct
for d,w,t in [("2025-12-31",92.84,22.88),("2026-06-30",92.50,23.64),("2026-09-30",92.58,22.72)]:
    print(d, round(w*t/100,2))
