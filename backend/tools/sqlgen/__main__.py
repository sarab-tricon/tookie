"""CLI: python -m backend.tools.sqlgen "question"   (needs GROQ_API_KEY and DATABASE_URL in the environment)."""

import sys

from dotenv import load_dotenv

load_dotenv("backend/.env")  # loads the env file; nothing is printed

from .run import answer_question  # noqa: E402

question = " ".join(sys.argv[1:]).strip()
if not question:
    sys.exit('Usage: python -m backend.tools.sqlgen "your question"')
result = answer_question(question)
print("SQL     :", result["sql"])
print("Attempts:", result["attempts"])
for block in result["blocks"]:
    if block["type"] == "table":
        print(" | ".join(block["columns"]))
        for row in block["rows"]:
            print(" | ".join(str(v) for v in row))
    else:
        print(block["text"])
