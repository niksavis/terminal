from __future__ import annotations

import math

LETTERS = 2_000_000
ADVICE = (
    "guard: refusing, because a check could not finish. Split the command into several "
    "commands, or give a long text from a file.\n"
)


class BudgetError(Exception):
    pass


class Budget:
    def __init__(self) -> None:
        self.letters = math.inf

    def refill(self, really: bool = True) -> None:
        self.letters = LETTERS if really else math.inf


BUDGET = Budget()


def fault(error: Exception) -> str:
    if isinstance(error, BudgetError):
        return f"the command grows to more than {LETTERS:,} letters"
    return type(error).__name__
