from src.utils import OPTION_DESC_RE

def test_contract_parsing_regex():
    s = "GLD 1/30/2026 Call $460.00"
    m = OPTION_DESC_RE.match(s)
    assert m
    assert m.group("sym") == "GLD"
