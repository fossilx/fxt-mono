# trade_manager/p03_entry_context `48f68bf1f388`

- entry context on p01 7ae4f1c9538f under breakeven_trail[1R,mid] (gbm)
- context `4725f6d80c6d`

## Reading

- [real] H1 daily trend with vs against: -0.030 vs -0.071 R (diff +0.041, t +1.69: no clear difference; n 10846 / 9963)
- [real] H2 4-hour trend with vs against: -0.043 vs -0.057 R (diff +0.014, t +0.60: no clear difference; n 12547 / 8444)
- [real] H3 hourly trend with vs against: -0.045 vs -0.084 R (diff +0.038, t +1.08: no clear difference; n 16955 / 1334)
- [real] H4 room to the zone ahead: top vs bottom third: -0.060 vs -0.036 R (diff -0.024, t -1.34: no clear difference; n 9788 / 9788)
- [real] H5 zone behind: strong (>=2) vs weak (<=1): -0.030 vs -0.067 R (diff +0.037, t +2.35: supported; n 17704 / 11658)
- [random] H1 daily trend with vs against: -0.033 vs -0.045 R (diff +0.011, t +0.48: no clear difference; n 30921 / 30678)
- [random] H2 4-hour trend with vs against: -0.035 vs -0.044 R (diff +0.010, t +0.42: no clear difference; n 31490 / 30924)
- [random] H3 hourly trend with vs against: -0.031 vs -0.052 R (diff +0.021, t +1.00: no clear difference; n 31992 / 31730)
- [random] H4 room to the zone ahead: top vs bottom third: -0.040 vs -0.042 R (diff +0.002, t +0.17: no clear difference; n 28981 / 28981)
- [random] H5 zone behind: strong (>=2) vs weak (<=1): -0.037 vs -0.041 R (diff +0.003, t +0.32: no clear difference; n 50545 / 36397)
- [real] filter on entry: accepts 25%, accepted -0.004 vs declined -0.051 R (gap +0.046, t +2.13: selection skill; gap positive in 7/8 years)
- [real] filter on entry+context: accepts 23%, accepted -0.002 vs declined -0.051 R (gap +0.048, t +2.23: selection skill; gap positive in 5/8 years)
- [real] adding the context features changes the filter's gap by +0.002 R
- [random] filter on entry: accepts 19%, accepted -0.035 vs declined -0.044 R (gap +0.008, t +0.51: no selection skill; gap positive in 4/8 years)
- [random] filter on entry+context: accepts 17%, accepted -0.039 vs declined -0.043 R (gap +0.004, t +0.20: no selection skill; gap positive in 6/8 years)
- [random] adding the context features changes the filter's gap by -0.005 R
- H1 came partly from looking at p01's six pairs: on those pairs it's a development result; it counts as evidence only on the confirmation pairs (README)

## Hypotheses

| kind | key | text | n_a | n_b | r_a | r_b | diff | t |
|---|---|---|---|---|---|---|---|---|
| real | H1 | daily trend with vs against | 10846 | 9963 | -0.030 | -0.071 | 0.041 | 1.689 |
| real | H2 | 4-hour trend with vs against | 12547 | 8444 | -0.043 | -0.057 | 0.014 | 0.600 |
| real | H3 | hourly trend with vs against | 16955 | 1334 | -0.045 | -0.084 | 0.038 | 1.077 |
| real | H4 | room to the zone ahead: top vs bottom third | 9788 | 9788 | -0.060 | -0.036 | -0.024 | -1.343 |
| real | H5 | zone behind: strong (>=2) vs weak (<=1) | 17704 | 11658 | -0.030 | -0.067 | 0.037 | 2.347 |
| random | H1 | daily trend with vs against | 30921 | 30678 | -0.033 | -0.045 | 0.011 | 0.478 |
| random | H2 | 4-hour trend with vs against | 31490 | 30924 | -0.035 | -0.044 | 0.010 | 0.417 |
| random | H3 | hourly trend with vs against | 31992 | 31730 | -0.031 | -0.052 | 0.021 | 1.003 |
| random | H4 | room to the zone ahead: top vs bottom third | 28981 | 28981 | -0.040 | -0.042 | 0.002 | 0.165 |
| random | H5 | zone behind: strong (>=2) vs weak (<=1) | 50545 | 36397 | -0.037 | -0.041 | 0.003 | 0.320 |

## Filter

| feature_set | kind | proposals | accept_rate | r_all | r_accepted | r_declined | gap | t_gap | years_gap_positive |
|---|---|---|---|---|---|---|---|---|---|
| entry | random | 64584 | 0.190 | -0.042 | -0.035 | -0.044 | 0.008 | 0.511 | 4/8 |
| entry+context | random | 64584 | 0.168 | -0.042 | -0.039 | -0.043 | 0.004 | 0.205 | 6/8 |
| entry | real | 22071 | 0.245 | -0.039 | -0.004 | -0.051 | 0.046 | 2.127 | 7/8 |
| entry+context | real | 22071 | 0.235 | -0.039 | -0.002 | -0.051 | 0.048 | 2.230 | 5/8 |
