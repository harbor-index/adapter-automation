"""Items of EvoEval_difficult that are broken in the original (issue evo-eval/evoeval#2).

Each fix is a text replacement in the item's ``canonical_solution``. The verifier computes the
expected outputs from the canonical solution, so the fix changes the expected outputs of the
inputs where the original reference contradicts the item text. The README (Notes & Caveats)
describes each fix and each exclusion. The original side of the parity runs uses the same fixes.
"""

# task_id -> (old text, new text) in canonical_solution
CANONICAL_FIXES: dict[str, tuple[str, str]] = {
    # strlen_custom: the text says `ignore_whitespace` excludes white space; the reference
    # removed only " " (the authors agree in issue #2). Changes 1 of 65 inputs ('\t\n', True, False).
    "EvoEval/23": (
        "string = string.replace(' ', '')",
        "string = ''.join(ch for ch in string if not ch.isspace())",
    ),
    # find_zeros_interval: the text says to return a zero point when poly(start) and poly(end)
    # have opposite signs; the reference's bisection returned None when it did not reach
    # |poly| < 1e-6 (the authors: "a problem with our gt method"). Changes 3 of 23 inputs.
    # The original's special oracle accepts any point in the interval with |poly| <= 2e-2.
    "EvoEval/32": (
        "        if abs(poly(xs, c)) < 1e-6:\n"
        "            return round(c, 2)\n"
        "        else:\n"
        "            return None",
        "        return round(c, 2)",
    ),
}

# task_id -> reason. These items are not converted.
EXCLUDED: dict[str, str] = {
    # smallest_change: the reference is wrong and the docstring example states the same wrong
    # value ([1, 2, 3, 5, 4, 7, 9, 6], 14 needs 4 changes, not 5); no source gives the correct
    # reference (the authors confirm the error in issue #2).
    "EvoEval/73": "reference and docstring example are wrong; no source gives the correct reference",
}


def apply_fixes(item: dict) -> dict:
    """Return the item with the fix of its canonical solution applied (if it has one)."""
    fix = CANONICAL_FIXES.get(item["task_id"])
    if fix is None:
        return item
    old, new = fix
    if item["canonical_solution"].count(old) != 1:
        raise ValueError(f"Fix for {item['task_id']} does not match the pinned data.")
    fixed = dict(item)
    fixed["canonical_solution"] = item["canonical_solution"].replace(old, new)
    return fixed
