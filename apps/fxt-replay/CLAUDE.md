# fxt-replay: notes for Claude

Read `SPEC.md` first and use its words. Built so far: `trading/`.

```
src/fxtreplay/trading/     no Qt, no files, no charts, no other fxt- package
    model.py    prices, orders, trades, events
    fills.py    what one bar does to an order or trade, without ticks (pure functions)
    engine.py   TradeEngine: commands in, events out; `advance` runs bars, `rewind` undoes
    state.py    orders, trades and balance, built only from events
    account.py  currency conversion, sizes, margin, the two groups of statistics
```

- `trading/` must work without the app: a backtest will drive it. Nothing in it may import from the rest.
- State changes only through events (`_record` then `State.apply`). Saving, undo and history rely on it.
- An event's `time` is when the session's clock knew; a fill's `at` is its time in the market. Rewinding
  uses the first, charts the second.
- Without ticks, assume the worse outcome and set `ambiguous`. Never guess silently.
- `tests/test_against_ticks.py` compares thousands of random trades with a separate tick-by-tick
  simulation. Run it for any change to the fill rules, and don't loosen it to make a change pass.
- Times are UTC milliseconds (fxt-charts' clock is in seconds). Sizes are whole units.
- 4-space indentation.
