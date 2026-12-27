"""``vidgen lint``: automatic checks of a rendered video's layout and timing.

Layout rules read the layout dumps of the beat-end stills (:mod:`vidgen.introspect`), timing
rules each scene's activity file (:mod:`vidgen.activity`); both report
:class:`Finding` objects; thresholds and severities come from the config's ``lint:`` section,
per-scene ``lint_ignore`` entries skip findings. Modules: :mod:`.rules` (framework),
:mod:`.layout_rules`, :mod:`.cartoon_rules`, :mod:`.timing_rules`, :mod:`.readback_rule`, :mod:`.term_rule`, :mod:`.narration_rule`, :mod:`.iso_rule`, :mod:`.music_rule`, :mod:`.science_rule`, :mod:`.genetics_rule`, :mod:`.calc_rule`, :mod:`.plot_rule`, :mod:`.orbit_rule`, :mod:`.particle_rule`, :mod:`.shorts_rule`, :mod:`.generated_rule`, :mod:`.three_d_rule`, :mod:`.web_rule`, :mod:`.space_rule` and :mod:`.quiz_rule` (the rules), :mod:`.color` (WCAG contrast), :mod:`.run`
(:func:`lint_project`), :mod:`.findings`, :mod:`.report` (human output).
"""

from __future__ import annotations

from vidgen.lint import layout_rules as _layout_rules  # noqa: F401 - registers the rules
from vidgen.lint import cartoon_rules as _cartoon_rules  # noqa: F401, I001 - registers the rules (after the layout ones, as in LINT_RULES)
from vidgen.lint import timing_rules as _timing_rules  # noqa: F401 - registers the rules
from vidgen.lint import readback_rule as _readback_rule  # noqa: F401, I001 - registers the rules (as in LINT_RULES)
from vidgen.lint import term_rule as _term_rule  # noqa: F401, I001 - registers the rule (as in LINT_RULES)
from vidgen.lint import narration_rule as _narration_rule  # noqa: F401, I001 - registers the rules (as in LINT_RULES)
from vidgen.lint import iso_rule as _iso_rule  # noqa: F401, I001 - registers the rule (as in LINT_RULES)
from vidgen.lint import music_rule as _music_rule  # noqa: F401, I001 - registers the rule (as in LINT_RULES)
from vidgen.lint import science_rule as _science_rule  # noqa: F401, I001 - registers the science rules (as in LINT_RULES)
from vidgen.lint import genetics_rule as _genetics_rule  # noqa: F401, I001 - registers the genetics rules (as in LINT_RULES)
from vidgen.lint import calc_rule as _calc_rule  # noqa: F401, I001 - registers the calculation rules (as in LINT_RULES)
from vidgen.lint import plot_rule as _plot_rule  # noqa: F401, I001 - registers the plot rules (as in LINT_RULES)
from vidgen.lint import orbit_rule as _orbit_rule  # noqa: F401, I001 - registers the orbital rules (as in LINT_RULES)
from vidgen.lint import particle_rule as _particle_rule  # noqa: F401, I001 - registers the particle-physics rules (as in LINT_RULES)
from vidgen.lint import shorts_rule as _shorts_rule  # noqa: F401, I001 - registers the Shorts rules (as in LINT_RULES)
from vidgen.lint import generated_rule as _generated_rule  # noqa: F401, I001 - registers generated_footage (as in LINT_RULES)
from vidgen.lint import three_d_rule as _three_d_rule  # noqa: F401, I001 - registers the 3d rules (as in LINT_RULES)
from vidgen.lint import web_rule as _web_rule  # noqa: F401, I001 - registers web_clipped (as in LINT_RULES)
from vidgen.lint import space_rule as _space_rule  # noqa: F401, I001 - registers space_scene (as in LINT_RULES)
from vidgen.lint import quiz_rule as _quiz_rule  # noqa: F401, I001 - registers quiz_answer (as in LINT_RULES)
from vidgen.lint.findings import Finding
from vidgen.lint.report import report_lines
from vidgen.lint.rules import RULES, SEVERITIES, Issue, Rule, SceneContext, StillContext, rule
from vidgen.lint.run import FAIL_ON, LintResult, lint_project

__all__ = [
    "FAIL_ON",
    "RULES",
    "SEVERITIES",
    "Finding",
    "Issue",
    "LintResult",
    "Rule",
    "SceneContext",
    "StillContext",
    "lint_project",
    "report_lines",
    "rule",
]
