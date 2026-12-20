#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
`fxtlab.research.pipeline`

Declared experiments, run and recorded.

    spec   = ExperimentSpec.from_toml("experiments/cusum_gbm.toml")
    p      = plan(spec, Research(paths.research), LakeSource(get_lake()))     # what exists / what's missing
    result = run_experiment(spec, paths)                                     # build, evaluate, record
    load_run(paths, result.run_id)
"""

from .plan import Plan, PlanStep, plan
from .run import LoadedRun, RunResult, load_run, run_experiment, trades_hash
from .spec import ROLE_KINDS, ComponentRef, ExperimentSpec

__all__ = ["ROLE_KINDS", "ComponentRef", "ExperimentSpec", "LoadedRun", "Plan", "PlanStep", "RunResult", "load_run",
           "plan", "run_experiment", "trades_hash"]
