#=================================================================================(80)
#
#   fxt ;D
#
#=================================================================================(80)
"""
fxtlab.apps: research

One entry point for every research project. Projects are found by package
layout, so adding a project needs no registration here:

    fxtlab/apps/research/<group>/<project>/cli.py     must define a click command `cli`

    pixi run research list
    pixi run research <group> <project> [ARGS...]
    pixi run research examples p00_template --help

Declared experiments (fxtlab.research.pipeline), for any project:

    pixi run research experiment plan SPEC.toml --project <group>/<project>
    pixi run research experiment run  SPEC.toml --project <group>/<project> [--lockbox] [--notes ...]
    pixi run research experiment runs --project <group>/<project> [--experiment NAME]
"""


#!================================================================================(80)
#! imports/exports
#!--------------------------------------------------------------------------------(80)
from __future__ import annotations

import importlib
import pkgutil
from types import ModuleType

import click
from rich.console import Console
from rich.table import Table

from fxtlab.research.scopes import APPS_PACKAGE, RESERVED_GROUPS, RESERVED_PROJECTS, SLUG_RE

__all__ = ["cli", "discover", "main"]

console = Console()


#!================================================================================(80)
#! discovery
#!--------------------------------------------------------------------------------(80)
def _subpackages(pkg: ModuleType, reserved: frozenset[str]) -> list[str]:
    return sorted(
        m.name for m in pkgutil.iter_modules(pkg.__path__)
        if m.ispkg and m.name not in reserved and SLUG_RE.match(m.name)
    )


def discover() -> dict[str, list[str]]:
    """ {group: [project, ...]} from the package tree; doesn't import project code. """
    root = importlib.import_module(APPS_PACKAGE)
    found: dict[str, list[str]] = {}
    for group in _subpackages(root, RESERVED_GROUPS):
        gpkg = importlib.import_module(f"{APPS_PACKAGE}.{group}")
        found[group] = _subpackages(gpkg, RESERVED_PROJECTS)
    return found


def _load_project_cli(group: str, project: str) -> click.Command:
    mod = importlib.import_module(f"{APPS_PACKAGE}.{group}.{project}.cli")
    cmd = getattr(mod, "cli", None)
    if not isinstance(cmd, click.Command):
        raise click.ClickException(f"{mod.__name__} has no click command named `cli`")
    return cmd


#!================================================================================(80)
#! cli
#!--------------------------------------------------------------------------------(80)
class _GroupCommands(click.Group):
    """ `research <group> <project> ...`: projects load only when invoked. """

    def __init__(self, group: str, projects: list[str]):
        super().__init__(name=group, help=f"Projects in group `{group}`.")
        self._group = group
        self._projects = projects

    def list_commands(self, ctx):
        return list(self._projects)

    def get_command(self, ctx, name):
        if name not in self._projects:
            return None
        return _load_project_cli(self._group, name)


class _ResearchCommands(click.Group):
    def list_commands(self, ctx):
        return [*super().list_commands(ctx), *discover().keys()]

    def get_command(self, ctx, name):
        if (cmd := super().get_command(ctx, name)) is not None:
            return cmd
        projects = discover().get(name)
        return _GroupCommands(name, projects) if projects is not None else None


@click.group(cls=_ResearchCommands)
def cli():
    """ Research projects: `research <group> <project> ...` """


@cli.command("list")
def list_projects():
    """ Every group/project and where its data goes. """
    from fxtlab.research.scopes import Project

    table = Table(title="research projects", title_justify="left")
    table.add_column("group", style="cyan")
    table.add_column("project", style="green")
    table.add_column("data")
    for group, projects in discover().items():
        if not projects:
            table.add_row(group, "[dim](none)[/]", "")
        for pid in projects:
            table.add_row(group, pid, str(Project(group, pid).paths().root))
    console.print(table)


#!================================================================================(80)
#! experiments
#!--------------------------------------------------------------------------------(80)
def _project_paths(project: str):
    from fxtlab.research.scopes import Project
    group, _, pid = project.partition("/")
    if not pid:
        raise click.BadParameter("use <group>/<project>", param_hint="--project")
    return Project(group, pid).paths()


def _print_frame(df, title: str) -> None:
    table = Table(title=title, title_justify="left")
    for c in df.columns:
        table.add_column(c)
    for row in df.iter_rows():
        table.add_row(*[f"{v:.4g}" if isinstance(v, float) else str(v) for v in row])
    console.print(table)


@cli.group("experiment")
def experiment():
    """ Declared experiments: plan, run (recorded as a trial), list runs. """


_spec_arg = click.argument("spec", type=click.Path(exists=True, dir_okay=False))
_project_opt = click.option("--project", required=True, help="<group>/<project>: where the run is recorded")


@experiment.command("plan")
@_spec_arg
@_project_opt
def experiment_plan(spec, project):
    """ What the experiment would build (and what's already built). Builds nothing. """
    from fxtlab.research.core import Research
    from fxtlab.research.pipeline import ExperimentSpec, plan
    from fxtlab.research.sources import LakeSource
    from fxtlake.services import get_lake

    s = ExperimentSpec.from_toml(spec)
    paths = _project_paths(project)
    p = plan(s, Research(paths.research), LakeSource(get_lake()))
    _print_frame(p.table().drop("upstream"), f"{s.name} · {s.strategy_id} · spec {s.spec_hash()}")
    console.print(f"{len(p.missing())} of {len(p.steps)} artifacts to build, into {paths.research}")


@experiment.command("run")
@_spec_arg
@_project_opt
@click.option("--lockbox", is_flag=True, help="evaluate on the lockbox year: one look per strategy, ever")
@click.option("--notes", default="", help="stored with the run")
def experiment_run(spec, project, lockbox, notes):
    """ Build what's missing, evaluate, record the run (a trial). """
    from fxtlab.research.pipeline import ExperimentSpec, run_experiment

    s = ExperimentSpec.from_toml(spec)
    paths = _project_paths(project)
    if lockbox and not click.confirm(f"Use {s.strategy_id}'s one lockbox look?", default=False):
        raise SystemExit(1)
    r = run_experiment(s, paths, lockbox=lockbox, notes=notes)
    built = sum(b.status != "reused" for b in r.builds)
    console.print(f"run [bold]{r.run_id}[/] · built {built}, reused {len(r.builds) - built}")
    cols = [c for c in ("label", "clf_auc", "n_trades", "gross_bp", "cost_bp", "net_bp", "sharpe_ann")
            if c in r.evaluation.summary().columns]
    _print_frame(r.evaluation.summary().select(cols), s.name)
    console.print(", ".join(f"{k} {v:.4g}" for k, v in r.stats.items()))


@experiment.command("runs")
@_project_opt
@click.option("--experiment", "name", default=None, help="only this experiment")
def experiment_runs(project, name):
    """ Recorded runs of a project, with headline metrics. """
    from fxtlab.research.registry import Registry
    paths = _project_paths(project)
    cols = ["run_id", "experiment", "status", "purpose", "is_lockbox", "n_trades", "net_bp", "sharpe_ann",
            "clf_auc", "dsr", "n_trials"]
    _print_frame(Registry(paths.experiments_db).runs(name).select(cols), f"runs · {project}")


#!================================================================================(80)
#! gogogogog
#!--------------------------------------------------------------------------------(80)
def main() -> None:
    try:
        cli()
    except KeyboardInterrupt:
        console.print("\n[orchid2]KeyboardInterrupt[/]: canceled.")
        raise SystemExit(130) from None


if __name__ == "__main__":
    main()
