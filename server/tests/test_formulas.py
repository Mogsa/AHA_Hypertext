"""A quote never starts or ends in the middle of a formula (found on Wikipedia in the first real walk)."""

from aha.text import contains_quote, whole_formulas

PAGE = (
    "Every linear combination is normal. $\\mathbf X \\sim \\mathcal N_k(\\mu, \\Sigma)$ "
    "Here the covariance matrix is $\\boldsymbol\\Sigma = \\boldsymbol{A} \\boldsymbol{A}^{\\mathrm T}$. "
    "It costs $5 and $10 to print."
)


def test_a_quote_starting_inside_a_formula_loses_the_cut_piece():
    cut = "\\Sigma)$ Here the covariance matrix is $\\boldsymbol\\Sigma = \\boldsymbol{A} \\boldsymbol{A}^{\\mathrm T}$."
    got = whole_formulas(cut, PAGE)
    assert got.startswith("Here the covariance matrix is $\\boldsymbol")
    assert contains_quote(got, PAGE)


def test_a_quote_ending_inside_a_formula_loses_the_cut_piece():
    cut = "Every linear combination is normal. $\\mathbf X \\sim"
    assert whole_formulas(cut, PAGE) == "Every linear combination is normal."


def test_whole_formulas_and_money_are_left_alone():
    whole = "Here the covariance matrix is $\\boldsymbol\\Sigma = \\boldsymbol{A} \\boldsymbol{A}^{\\mathrm T}$."
    assert whole_formulas(whole, PAGE) == whole
    money = "It costs $5 and $10 to print."
    assert whole_formulas(money, PAGE) == money


def test_trimming_that_would_leave_almost_nothing_keeps_the_quote():
    cut = "\\Sigma)$ Here the"
    assert whole_formulas(cut, PAGE) == cut
