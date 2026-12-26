#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.harness`

Evaluating a strategy: assemble a Dataset (labels + weights + features + quotes),
split it with a `cv` component, fit a `model` per fold, size with a `sizer`,
cost with a `backtest`. In memory; works the same from previews or stored artifacts.

    ds = make_dataset(labels, weights, [features], quotes=hourly)
    ev = evaluate(ds, cv=WalkForward(), model=GBMModel(), sizer=AbovePriorSizer(),
                  backtest=SimpleBacktest())
    ev.summary()
"""

from .dataset import QUOTE_COLUMNS, Dataset, concat_datasets, load_dataset, make_dataset, quote_costs
from .evaluate import Evaluation, check_compatible, evaluate
from .metrics import classifier_metrics, daily_pnl, trading_metrics, weighted_auc

__all__ = ["QUOTE_COLUMNS", "Dataset", "concat_datasets", "Evaluation", "check_compatible", "classifier_metrics", "daily_pnl",
           "evaluate", "load_dataset", "make_dataset", "quote_costs", "trading_metrics", "weighted_auc"]
