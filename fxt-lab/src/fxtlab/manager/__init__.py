#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.manager`: trade management, developed independently of the entry pipeline

A proposal source says "there may be a trade here" (symbol, side, time, optional
stop / take-profit / confidence / target). The manager decides whether to take
it and manages the open trade bar by bar. The only contract between the two
sides is the proposals table (contract.py).

    fxtlab/manager/
    ├── contract.py         PROPOSAL_SCHEMA, check_proposals, proposal_id
    ├── market.py           MarketData: bid/ask 1MIN bars + hourly ATR + the weekend window
    ├── broker.py           BrokerConfig, Action, TradeState, simulate_episode, run_policy
    ├── policies.py         rule policies (the baselines an agent has to beat), SessionExit for session rules
    ├── clock.py            local clock times ("02:00 New York") for session rules
    ├── metrics.py          summary tables per policy / year, week-clustered t
    ├── features.py         entry + context features (point-in-time, side-aligned) for filters / bandits / agents
    ├── indicators.py       4h / daily bars from hourly, trend state, swing pivots, support / resistance zones
    ├── testing.py          synthetic bid/ask minute bars for tests and demos
    ╰── sources/
        ├── donchian.py     Donchian channel breakout (Turtle-style), ATR stop, no take-profit
        ├── session_box.py  session box breakout (Asian range / London open), from 1MIN bars
        ╰── random_entry.py random proposals at a matched rate: the control

Quick use:

    md    = MarketData.load(get_lake(), "EURJPY", years=(2020, 2021))
    props = donchian_proposals(md.hours, DonchianConfig(), "EURJPY")
    res   = run_policy(props, md, TrailOnly(trail="mid"), BrokerConfig())
    summarize(res.episodes)

Spec: claude/2026-12-07-trade-manager-spec.md (project docs).
"""
