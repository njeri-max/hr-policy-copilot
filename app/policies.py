"""Load policy files into numbered clauses and the facts the calculators rely on.

A policy file is Markdown with a TOML header between `+++` lines. Every clause is a
`### ID Title` heading. The header's `facts` are the only numbers code may use, and each
one names its clause, so loading fails if the wording and the number ever disagree.
"""

import re
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

_CLAUSE = re.compile(r"^### ([A-Z]{2}-\d+\.\d+) (.+)$", re.MULTILINE)


class PolicyError(ValueError):
    """A policy file is malformed or contradicts itself."""


@dataclass(frozen=True)
class Clause:
    id: str
    title: str
    text: str
    policy: str


@dataclass(frozen=True)
class Policy:
    title: str
    owner: str
    effective: date
    review_by: date
    clauses: tuple[Clause, ...]


@dataclass(frozen=True)
class Fact:
    value: Any
    clause: str


@dataclass(frozen=True)
class PolicySet:
    policies: tuple[Policy, ...]
    clauses: dict[str, Clause]
    facts: dict[str, Fact]


def _appears_in(value: Any, text: str) -> bool:
    if isinstance(value, list):
        return all(_appears_in(v, text) for v in value)
    shown = f"{value:,}" if isinstance(value, int | float) else str(value)
    return re.search(rf"(?<![\d.,]){re.escape(shown)}(?![\d]|[.,]\d)", text) is not None


def _parse(path: Path) -> tuple[Policy, dict[str, Fact]]:
    parts = path.read_text(encoding="utf-8").split("+++\n", 2)
    if len(parts) != 3 or parts[0].strip():
        raise PolicyError(f"{path.name}: expected a TOML header between +++ lines")
    meta = tomllib.loads(parts[1])
    body = parts[2]
    found = list(_CLAUSE.finditer(body))
    if not found:
        raise PolicyError(f"{path.name}: no clauses found")
    clauses = []
    for i, m in enumerate(found):
        end = found[i + 1].start() if i + 1 < len(found) else len(body)
        text = " ".join(body[m.end() : end].split())
        if not text:
            raise PolicyError(f"{path.name}: clause {m[1]} is empty")
        if not m[1].startswith(meta["prefix"] + "-"):
            raise PolicyError(f"{path.name}: clause {m[1]} should start with {meta['prefix']}-")
        clauses.append(Clause(m[1], m[2].strip(), text, meta["title"]))
    facts = {k: Fact(v["value"], v["clause"]) for k, v in meta.get("facts", {}).items()}
    policy = Policy(
        meta["title"], meta["owner"], meta["effective"], meta["review_by"], tuple(clauses)
    )
    return policy, facts


def load_policies(directory: Path) -> PolicySet:
    policies: list[Policy] = []
    clauses: dict[str, Clause] = {}
    facts: dict[str, Fact] = {}
    for path in sorted(directory.glob("*.md")):
        policy, new_facts = _parse(path)
        policies.append(policy)
        for clause in policy.clauses:
            if clause.id in clauses:
                raise PolicyError(f"{path.name}: clause {clause.id} is used twice")
            clauses[clause.id] = clause
        for name, fact in new_facts.items():
            if name in facts:
                raise PolicyError(f"{path.name}: fact {name} is used twice")
            facts[name] = fact
    if not policies:
        raise PolicyError(f"no policy files in {directory}")
    for name, fact in facts.items():
        if fact.clause not in clauses:
            raise PolicyError(f"fact {name} points to missing clause {fact.clause}")
        if not _appears_in(fact.value, clauses[fact.clause].text):
            raise PolicyError(f"fact {name}={fact.value} does not appear in {fact.clause}")
    return PolicySet(tuple(policies), clauses, facts)
