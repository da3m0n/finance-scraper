import argparse

# from scraper import scrape_symbol_to_excel, STATEMENTS
from scraper2 import scrape_symbol_to_excel, STATEMENTS
# from scraper_refactor import scrape_symbol_to_excel, STATEMENTS



def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scrape StockAnalysis financials into an Excel workbook."
    )

    parser.add_argument(
        "symbol",
        help="Stock ticker symbol, e.g. MA, AAPL, MSFT",
    )

    parser.add_argument(
        "-p",
        "--period",
        # choices=["annual", "quarterly", "ttm"],
        default="quarterly",
        help="Financial period type on StockAnalysis (default: quarterly)"
    )

    parser.add_argument(
        "-s",
        "--statements",
        nargs="+",
        choices=["income", "balance-sheet", "cash-flow", "ratios"],
        # default=["income", "balance-sheet", "cash-flow", "ratios"],
        default=["income", "ratios"],
        help="Which statements to scrape (default: income, balance-sheet)"
    )

    parser.add_argument(
        "-o",
        "--output-path",
        # default="output",
        help="Output Excel filename (default: <SYMBOL>_financials_<period>.xlsx)"
    )

    args = parser.parse_args()

    scrape_symbol_to_excel(
        symbol=args.symbol,
        statements=args.statements,
        period=args.period,
        output_path=args.output_path
    )

    print("STATEMENTS keys:", list(STATEMENTS.keys()))

if __name__ == "__main__":
    main()