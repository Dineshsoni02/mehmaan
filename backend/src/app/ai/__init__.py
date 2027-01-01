"""The assistant."""

import os

# LangChain brings LangSmith along, which would send every chat to an outside service if one
# of these were set in the environment. Nothing a guest writes may go there.
for _name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2"):
    os.environ[_name] = "false"
