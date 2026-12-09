# Formal verification

Tests cover only the cases that their author wrote down. Formal verification covers all cases inside a declared scope: each ordering of the steps in a model, each input up to a limit, or each possible input. It pays off most where a defect is expensive and ordinary tests seldom get to it. With this reference you find such a spot in the repository, verify one property there, and leave a verify skill in the project. That skill lets the next agent check its own change against the property. The next agent opens it in the middle of other work, knowing nothing about it. The person must be able to rely on the result without learning the verification tool.

## Find the target in the code

Get the answers from the repository. Ask the person only for what the code cannot show you. If the person pointed at an area or a defect, begin with it.

Look for a guarantee that the code gives its users, where a failure hurts them and where the tests seldom produce the failing case. Take the most important guarantee you find, not the easiest one to verify.

## The question picks the tool

Use the cheapest tool that settles the question: a model checker, a proof assistant, a verifier built on an SMT solver, or something else.

- **Steps that can run in a harmful order** fit a model checker that runs over a small model of the design. TLA+ is the usual choice here, whatever language the code is in.
- **Facts about the code for all inputs,** for example memory safety, overflow or an invariant of a data structure, fit a verifier that reads the code itself.
- **The language has no verifier:** state that, and run the real code on generated inputs instead of a model of the function that you wrote by hand.
- **A property that must hold for any size,** where a limit on the size does not answer the question, may need a proof.

Choose a tool that the maintainers can install and run themselves, and explain your choice to the person. Ask the person before you install a verifier, such as TLC, Java or a prover.

## Signs of a good verification

- **It matches the code.** A reviewer can follow each part of the model or proof to the code it stands for. Each atomic step in the verification is an atomic step in the code. The names are the names that this repository uses.
- **It can fail.** A check that has never failed in front of you proves nothing. For each property, break the guarded code on purpose, for example delete a check or swap two steps, and show the failure.
- **A finding is reported, not hidden.** If the code as it is now breaks the property, report that with the counterexample, told in the terms of the code. Never loosen the property or the model to get a pass. Leave the product code alone unless the person asks for a fix.
- **Its scope is stated.** Name what is verified, with which limits and assumptions, and what is outside it. A pass speaks for the model or the limit only, never for the whole system.
- **A reader needs no tool knowledge.** Give the property in one plain sentence and the harm in another. Tell a counterexample as a few steps in the words of the code.
- **A rerun costs little.** It is one command, with a pinned tool version, fast enough that the next agent runs it on each change that matters.
- **It stays aligned with the code.** For each check, list the files and functions it covers. Also record the last commit where you saw that the verification and the code agree.

## Write the verify skill

Write a skill inside the project. Its frontmatter names the area and says when an agent uses the skill. The skill by itself must let the next agent decide whether its change touches the verified code, run the check, separate a real defect from a fault in the model, and update the verification after a deliberate change. Keep the coverage notes and the last confirmed commit in the skill. The next agent may advance that commit only once it has seen that the verification agrees with the code at the newer commit. Write the real commands, paths and names of this repository, with no placeholders.

## Test the skill before the handover

Act as the next agent once. Make a throwaway edit to the real code so that the property no longer holds, and follow the new skill. The skill must report the break. Then revert the throwaway change and confirm that the check is in its original state again: green, or red only on the findings that you report. Until such a run, the verify skill is only a draft. When the skill does not notice the break, or one of its steps fails to run, repair the skill or the verification, never the throwaway change.

## Hand it over

Tell the person what you verified, the tool and the reason for it, the limits, what the check found in plain words, the command to run it, and what it leaves out. Propose another target only if you saw one nearby. For later upkeep, point to `maintain-verification-skill` and its formal verification reference.
