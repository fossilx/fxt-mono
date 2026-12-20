# trade_manager/p03_entry_context `3ea28864c790`

- entry context on p01 e68a7634fee0 under breakeven_trail[1R,mid] (gbm)
- context `4725f6d80c6d`

## Reading

- [real] H1 daily trend with vs against: -0.095 vs -0.114 R (diff +0.019, t +1.28: no clear difference; n 40693 / 38676)
- [real] H2 4-hour trend with vs against: -0.097 vs -0.118 R (diff +0.021, t +1.40: no clear difference; n 48625 / 31808)
- [real] H3 hourly trend with vs against: -0.107 vs -0.112 R (diff +0.004, t +0.19: no clear difference; n 65101 / 4769)
- [real] H4 room to the zone ahead: top vs bottom third: -0.101 vs -0.108 R (diff +0.007, t +0.68: no clear difference; n 37633 / 37633)
- [real] H5 zone behind: strong (>=2) vs weak (<=1): -0.108 vs -0.104 R (diff -0.004, t -0.48: no clear difference; n 69787 / 43110)
- [random] H1 daily trend with vs against: -0.070 vs -0.098 R (diff +0.028, t +0.89: no clear difference; n 117370 / 117092)
- [random] H2 4-hour trend with vs against: -0.059 vs -0.118 R (diff +0.059, t +1.80: no clear difference; n 120607 / 120355)
- [random] H3 hourly trend with vs against: -0.099 vs -0.092 R (diff -0.008, t -0.52: no clear difference; n 121306 / 120611)
- [random] H4 room to the zone ahead: top vs bottom third: -0.091 vs -0.093 R (diff +0.002, t +0.39: no clear difference; n 111346 / 111346)
- [random] H5 zone behind: strong (>=2) vs weak (<=1): -0.091 vs -0.093 R (diff +0.002, t +0.25: no clear difference; n 198398 / 135639)
- [real] filter on entry: accepts 4%, accepted -0.000 vs declined -0.113 R (gap +0.113, t +3.85: selection skill; gap positive in 7/8 years)
- [real] filter on entry+context: accepts 4%, accepted -0.003 vs declined -0.113 R (gap +0.110, t +3.59: selection skill; gap positive in 5/8 years)
- [real] adding the context features changes the filter's gap by -0.003 R
- [random] filter on entry: accepts 1%, accepted -0.112 vs declined -0.107 R (gap -0.005, t -0.15: no selection skill; gap positive in 3/8 years)
- [random] filter on entry+context: accepts 1%, accepted -0.098 vs declined -0.107 R (gap +0.009, t +0.24: no selection skill; gap positive in 4/8 years)
- [random] adding the context features changes the filter's gap by +0.014 R
- H1 came partly from looking at p01's six pairs: on those pairs it's a development result; it counts as evidence only on the confirmation pairs (README)

## Hypotheses

| kind | key | text | n_a | n_b | r_a | r_b | diff | t |
|---|---|---|---|---|---|---|---|---|
| real | H1 | daily trend with vs against | 40693 | 38676 | -0.095 | -0.114 | 0.019 | 1.283 |
| real | H2 | 4-hour trend with vs against | 48625 | 31808 | -0.097 | -0.118 | 0.021 | 1.402 |
| real | H3 | hourly trend with vs against | 65101 | 4769 | -0.107 | -0.112 | 0.004 | 0.191 |
| real | H4 | room to the zone ahead: top vs bottom third | 37633 | 37633 | -0.101 | -0.108 | 0.007 | 0.683 |
| real | H5 | zone behind: strong (>=2) vs weak (<=1) | 69787 | 43110 | -0.108 | -0.104 | -0.004 | -0.476 |
| random | H1 | daily trend with vs against | 117370 | 117092 | -0.070 | -0.098 | 0.028 | 0.892 |
| random | H2 | 4-hour trend with vs against | 120607 | 120355 | -0.059 | -0.118 | 0.059 | 1.797 |
| random | H3 | hourly trend with vs against | 121306 | 120611 | -0.099 | -0.092 | -0.008 | -0.519 |
| random | H4 | room to the zone ahead: top vs bottom third | 111346 | 111346 | -0.091 | -0.093 | 0.002 | 0.386 |
| random | H5 | zone behind: strong (>=2) vs weak (<=1) | 198398 | 135639 | -0.091 | -0.093 | 0.002 | 0.249 |

## Filter

| feature_set | kind | proposals | accept_rate | r_all | r_accepted | r_declined | gap | t_gap | years_gap_positive |
|---|---|---|---|---|---|---|---|---|---|
| entry | random | 248009 | 0.009 | -0.107 | -0.112 | -0.107 | -0.005 | -0.152 | 3/8 |
| entry+context | random | 248009 | 0.008 | -0.107 | -0.098 | -0.107 | 0.009 | 0.235 | 4/8 |
| entry | real | 84985 | 0.040 | -0.109 | -0.000 | -0.113 | 0.113 | 3.847 | 7/8 |
| entry+context | real | 84985 | 0.038 | -0.109 | -0.003 | -0.113 | 0.110 | 3.595 | 5/8 |
