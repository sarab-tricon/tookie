"""Evaluation harness: run a question set through each data engine and compare with gold SQL.

    python -m backend.eval.run_eval --engines builder,sqlgen,hybrid     (needs GROQ_API_KEY and DATABASE_URL)
    python -m backend.eval.run_eval --check-gold                        (database only: validates questions.yaml)
"""
