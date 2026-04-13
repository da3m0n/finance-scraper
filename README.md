# 📊 Finance Web Scraper

A Python-based tool that scrapes financial statements from [StockAnalysis.com](https://stockanalysis.com) and exports them into a clean, formatted Excel workbook — one sheet per statement.

---

## 🎯 Features

- Scrapes four financial statements per ticker:
  - Income Statement
  - Balance Sheet
  - Cash Flow Statement
  - Financial Ratios
- Outputs a single `.xlsx` file with:
  - Separate sheet per statement
  - Proper numeric and percentage formatting
  - Conditional colour formatting (green/red) on growth rows
  - Frozen header row and fixed column widths
- Supports `annual`, `quarterly`, and `ttm` periods
- Dockerized for consistent, portable environments

---

## 🧱 Tech Stack

| Tool | Purpose |
|---|---|
| Python 3.12 | Runtime |
| requests | HTTP fetching |
| beautifulsoup4 + lxml | HTML parsing |
| pandas | Data manipulation |
| xlsxwriter | Excel formatting |
| Docker | Containerisation |

---

## 📁 Project Structure

```
fin-scraper/
├── src/
│   ├── main.py         # CLI entry point
│   ├── scraper.py      # Core scraping, cleaning, and export logic
│   └── __init__.py
├── output/             # Generated Excel files (git-ignored)
├── requirements.txt    # Python dependencies
├── Dockerfile          # Container definition
├── .dockerignore       # Files excluded from Docker build
├── .gitignore
└── README.md
```

---

## 💻 Local Setup (without Docker)

### Prerequisites
- Python 3.12+

### 1. Clone the repository

```bash
git clone <your-repo-url>
cd fin-scraper
```

### 2. Create and activate a virtual environment

```bash
# Windows
python -m venv .venv
.venv\Scripts\activate

# Mac/Linux
python -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Run the scraper

Run from inside the `src/` directory:

```bash
cd src
python main.py AAPL
```

Or from the project root:

```bash
python src/main.py AAPL
```
Some Example Commands
```bash
python main.py MSFT -p annual -o ../output/aapl.xlsx
python main.py MSFT -p annual -o ../output/aapl.xlsx -p annual
python main.py MSFT -p quarterly AAPL
```

---

## 🐳 Docker Setup

### Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and **running**

### 1. Build the image

Run from the project root (where the `Dockerfile` lives):

```bash
docker build -t finance-scraper .
```

> If you've made code changes and want to ensure the latest version is used, force a clean rebuild:
> ```bash
> docker build --no-cache -t finance-scraper .
> ```

### 2. Run the scraper

```bash
# Windows (PowerShell)
docker run --rm -v "$(pwd)/output:/app/output" finance-scraper python src/main.py AAPL
docker run --rm -v "$(pwd)/output:/app/output" finance-scraper python src/main.py AAPL -p quarterly -o output/test/AAPL_fin.xlsx

# Mac/Linux
docker run --rm -v "$(pwd)/output:/app/output" finance-scraper python src/main.py AAPL
```

Output files will appear in the `output/` folder in your project root.

### 3. Clean up

```bash
# Remove the image
docker rmi finance-scraper

# Remove all unused Docker resources (images, containers, caches)
docker system prune -a
```

---

## ⚙️ CLI Reference

```
python src/main.py <SYMBOL> [OPTIONS]
```

| Argument | Description | Default |
|---|---|---|
| `symbol` | Stock ticker, e.g. `AAPL`, `MSFT`, `MA` | Required |
| `-p`, `--period` | `annual`, `quarterly`, or `ttm` | `quarterly` |
| `-s`, `--statements` | One or more of: `income`, `balance-sheet`, `cash-flow`, `ratios` | All four |
| `-o`, `--output-path` | Custom output path for the `.xlsx` file | `output/<SYMBOL>/<SYMBOL>_Financials_<period>.xlsx` |

### Examples

```bash
# Scrape quarterly financials for Apple (default)
python src/main.py AAPL

# Scrape annual financials for Microsoft
python src/main.py MSFT -p annual

# Scrape only income statement and balance sheet
python src/main.py MA -s income balance-sheet

# Custom output path
python src/main.py AAPL -p annual -o my_output/apple.xlsx
```

---

## 📊 Excel Output

Each run produces a single `.xlsx` file at:
```
output/<SYMBOL>/<SYMBOL>_Financials_<period>.xlsx
```

| Sheet | Contents |
|---|---|
| Income Statement | Revenue, earnings, margins, growth rates |
| Balance Sheet | Assets, liabilities, equity |
| Cash Flow | Operating, investing, financing cash flows |
| Ratios | P/E, P/B, ROE, and other key ratios |

### Formatting

| Element | Format |
|---|---|
| Numbers | Right aligned |
| Percentages | `0.00%`, right aligned |
| Growth rows | Green (positive) / Red (negative) conditional formatting |
| Headers | Frozen top row |
| First column | Fixed 30-character width |

---

## ⚠️ Troubleshooting

### `No module named 'bs4'`
Your Python environment doesn't have the dependencies installed, or you're using the wrong interpreter.
```bash
# Make sure your venv is active, then:
pip install -r requirements.txt
```

### `invalid reference format` (Docker on Windows)
PowerShell's `${PWD}` can expand incorrectly. Use `$(pwd)` instead:
```powershell
docker run --rm -v "$(pwd)/output:/app/output" finance-scraper python src/main.py AAPL
```

### Docker running stale code
Rebuild the image without cache:
```bash
docker build --no-cache -t finance-scraper .
```

### `output/` folder is empty after Docker run
The volume mount path must match where the script writes files. The default output path (`output/<SYMBOL>/...`) is relative to `/app/` inside the container, which maps to your local `output/` folder via `-v "$(pwd)/output:/app/output"`.

### Bot protection / access denied error
StockAnalysis may occasionally block scraper traffic. Wait a few minutes and retry.

---

## 🚀 Future Improvements

- YoY / QoQ comparisons and CAGR calculations
- Embedded charts and a dashboard summary sheet
- Multi-ticker batch scraping
- Intrinsic value / DCF model
- REST API via FastAPI
- Scheduled scraping with notifications

---

## 🏁 Status

| Feature | Status |
|---|---|
| Scraping | ✅ Complete |
| Data cleaning | ✅ Complete |
| Excel export | ✅ Complete |
| Docker support | ✅ Complete |
| Advanced analytics | ⬜ Planned |

---

## 📄 License

MIT
