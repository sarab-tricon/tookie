"""EXPERIMENT: text-to-SQL for loan questions, as an alternative to the query_loans builder.

Reachable as the "sqlgen" engine (backend/data/sql_engine.py). Try it directly with:  python -m backend.tools.sqlgen "loans in Texas with their cities"
See docs/sqlgen-test.md for the design and how to compare it with the builder.
"""

from .run import answer_question
from .validate import SqlRejected, validate_and_rewrite

__all__ = ["SqlRejected", "answer_question", "validate_and_rewrite"]
