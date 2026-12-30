"""Everything the app can do, with no web framework, so a server or a browser can host it."""

from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from app.assistant import AIEngine, Answer, Assistant, Citation, cite
from app.config import Settings
from app.gaps import GapLog
from app.models import build_model
from app.policies import load_policies
from app.rag import build_retriever
from app.tools import TOOLS, run_tool

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=600)]


class AskRequest(BaseModel):
    question: Question
    earlier_questions: list[Question] = Field(default=[], max_length=4)


class CalculatorResponse(BaseModel):
    summary: str
    values: dict[str, Any]
    citations: list[Citation]


def explain(error: ValidationError) -> str:
    """A validation error as one readable sentence per problem."""
    return "; ".join(
        " ".join(
            [
                *(str(part).replace("_", " ") for part in e["loc"]),
                e["msg"].removeprefix("Value error, "),
            ]
        )
        for e in error.errors()
    )


class Service:
    def __init__(self, settings: Settings) -> None:
        self._policies = load_policies(settings.policy_dir)
        retriever = build_retriever(settings.retriever, self._policies.clauses.values())
        model = build_model(settings)
        ai = AIEngine(self._policies, retriever, model) if model else None
        self.gaps = GapLog(settings.gap_db, settings.gap_retention_days)
        self._assistant = Assistant(settings, self._policies, self.gaps, retriever, ai)

    def ask(self, request: AskRequest) -> Answer:
        return self._assistant.ask(request.question, request.earlier_questions)

    def list_policies(self) -> list[dict[str, Any]]:
        return [
            {
                "title": p.title,
                "owner": p.owner,
                "effective": p.effective.isoformat(),
                "review_by": p.review_by.isoformat(),
                "clauses": [cite(c).model_dump() for c in p.clauses],
            }
            for p in self._policies.policies
        ]

    def list_calculators(self) -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "title": tool.title,
                "description": tool.description,
                "schema": tool.input_model.model_json_schema(),
            }
            for name, tool in TOOLS.items()
        ]

    def calculate(self, name: str, arguments: Any) -> CalculatorResponse:
        """Raises KeyError for an unknown calculator, ValidationError for bad input."""
        result = run_tool(self._policies, name, arguments)
        return CalculatorResponse(
            summary=result.summary,
            values=result.values,
            citations=[cite(self._policies.clauses[i]) for i in result.clauses],
        )
