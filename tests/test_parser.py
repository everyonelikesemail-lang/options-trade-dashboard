from src.parser import parse_robinhood_activity_csvs

def test_parses_quoted_9col_and_ignores_footer_text_anywhere():
    csv = (
        '"Activity Date","Process Date","Settle Date","Instrument","Description","Trans Code","Quantity","Price","Amount"\n'
        '"1/30/2026","1/30/2026","2/2/2026","META","META 2/20/2026 Put $640.00","BTO","1","$2.25","($225.00)"\n'
        '"","","","","","","","","The data provided is for informational purposes only. Please consult..."\n'
    ).encode("utf-8")
    res = parse_robinhood_activity_csvs([csv], ["x.csv"])
    assert len(res["option_fills"]) == 1
