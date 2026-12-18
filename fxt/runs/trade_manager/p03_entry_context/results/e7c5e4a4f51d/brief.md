# trade_manager/p03_entry_context `e7c5e4a4f51d`

- entry context on p01 87734867ec27 under breakeven_trail[1R,mid] (gbm)
- context `4725f6d80c6d`

## Reading

- [real] H1 daily trend with vs against: -0.032 vs -0.047 R (diff +0.015, t +0.64: no clear difference; n 14755 / 11241)
- [real] H2 4-hour trend with vs against: -0.036 vs +0.008 R (diff -0.044, t -1.12: no clear difference; n 22191 / 1259)
- [real] H3 hourly trend with vs against: too few proposals in a group
- [real] H4 room to the zone ahead: top vs bottom third: -0.038 vs -0.044 R (diff +0.007, t +0.33: no clear difference; n 13190 / 12373)
- [real] H5 zone behind: strong (>=2) vs weak (<=1): -0.041 vs -0.038 R (diff -0.003, t -0.28: no clear difference; n 23074 / 14044)
- [random] H1 daily trend with vs against: -0.032 vs -0.038 R (diff +0.006, t +0.22: no clear difference; n 39130 / 38990)
- [random] H2 4-hour trend with vs against: -0.013 vs -0.062 R (diff +0.049, t +1.96: no clear difference; n 40494 / 39398)
- [random] H3 hourly trend with vs against: -0.035 vs -0.036 R (diff +0.002, t +0.08: no clear difference; n 40594 / 39799)
- [random] H4 room to the zone ahead: top vs bottom third: -0.039 vs -0.047 R (diff +0.008, t +1.08: no clear difference; n 37004 / 37004)
- [random] H5 zone behind: strong (>=2) vs weak (<=1): -0.042 vs -0.031 R (diff -0.011, t -1.35: no clear difference; n 65930 / 45081)
- [real] filter on entry: accepts 20%, accepted -0.025 (t -1.24) vs declined -0.044 R (gap +0.018, t +0.91: no selection skill; gap positive in 3/8 years)
- [real] filter on entry+context: accepts 19%, accepted -0.023 (t -1.16) vs declined -0.044 R (gap +0.021, t +1.03: no selection skill; gap positive in 5/8 years)
- [real] adding the context features changes the filter's gap by +0.002 R
- [random] filter on entry: accepts 17%, accepted -0.040 (t -2.50) vs declined -0.041 R (gap +0.001, t +0.03: no selection skill; gap positive in 4/8 years)
- [random] filter on entry+context: accepts 16%, accepted -0.052 (t -2.95) vs declined -0.038 R (gap -0.014, t -0.72: no selection skill; gap positive in 2/8 years)
- [random] adding the context features changes the filter's gap by -0.014 R
- H1 came partly from looking at p01's six pairs: on those pairs it's a development result; it counts as evidence only on the confirmation pairs (README)

## Hypotheses

| kind | key | text | n_a | n_b | r_a | r_b | diff | t |
|---|---|---|---|---|---|---|---|---|
| real | H1 | daily trend with vs against | 14755 | 11241 | -0.032 | -0.047 | 0.015 | 0.636 |
| real | H2 | 4-hour trend with vs against | 22191 | 1259 | -0.036 | 0.008 | -0.044 | -1.119 |
| real | H3 | hourly trend with vs against | 34539 | 0 | None | None | None | None |
| real | H4 | room to the zone ahead: top vs bottom third | 13190 | 12373 | -0.038 | -0.044 | 0.007 | 0.332 |
| real | H5 | zone behind: strong (>=2) vs weak (<=1) | 23074 | 14044 | -0.041 | -0.038 | -0.003 | -0.278 |
| random | H1 | daily trend with vs against | 39130 | 38990 | -0.032 | -0.038 | 0.006 | 0.217 |
| random | H2 | 4-hour trend with vs against | 40494 | 39398 | -0.013 | -0.062 | 0.049 | 1.959 |
| random | H3 | hourly trend with vs against | 40594 | 39799 | -0.035 | -0.036 | 0.002 | 0.082 |
| random | H4 | room to the zone ahead: top vs bottom third | 37004 | 37004 | -0.039 | -0.047 | 0.008 | 1.078 |
| random | H5 | zone behind: strong (>=2) vs weak (<=1) | 65930 | 45081 | -0.042 | -0.031 | -0.011 | -1.346 |

## Filter

| feature_set | kind | proposals | accept_rate | r_all | r_accepted | r_declined | t_accepted | gap | t_gap | years_gap_positive |
|---|---|---|---|---|---|---|---|---|---|---|
| entry | random | 83385 | 0.165 | -0.041 | -0.040 | -0.041 | -2.500 | 0.001 | 0.029 | 4/8 |
| entry+context | random | 83385 | 0.161 | -0.041 | -0.052 | -0.038 | -2.948 | -0.014 | -0.723 | 2/8 |
| entry | real | 27840 | 0.202 | -0.040 | -0.025 | -0.044 | -1.243 | 0.018 | 0.913 | 3/8 |
| entry+context | real | 27840 | 0.193 | -0.040 | -0.023 | -0.044 | -1.155 | 0.021 | 1.035 | 5/8 |
