import os
import pandas as pd
from pathlib import Path

def extract_row(row):
    return [cell.value for cell in row.cells]

def export_to_excel5(spreadsheet_name, table_name, header, rows, output_path):
    header_data = [extract_row(r) for r in header]
    row_data = [extract_row(r) for r in rows]

    max_len = max(
        max(len(r) for r in header_data),
        max(len(r) for r in row_data)
    )

    header_data = [r + [""] * (max_len - len(r)) for r in header_data]
    row_data = [r + [""] * (max_len - len(r)) for r in row_data]

    full_data = header_data + row_data

    df = pd.DataFrame(full_data)

    output_path = Path(output_path)

    if output_path.suffix == ".xlsx":
        output_dir = output_path.parent
        file_name = output_path.name
    else:
        output_dir = output_path
        file_name = spreadsheet_name if spreadsheet_name.endswith(".xlsx") else spreadsheet_name + ".xlsx"

    output_dir.mkdir(parents=True, exist_ok=True)
    file_path = output_dir / file_name

    import shutil, tempfile

    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
        tmp_path = tmp.name
    print(f"Start writing: {file_path}")
    with pd.ExcelWriter(tmp_path, engine="xlsxwriter") as writer:
        df.to_excel(writer, index=False, header=False)
    print(f"Done writing: {file_path}")
    shutil.move(tmp_path, file_path)
    #
    # print(pd.__version__)
    # print(xlsxwriter.__version__)

    # with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
    #     df.to_excel(writer,index=False, header=False)
    #     print(type(file_path))
    #     print(file_path)
    #     df.to_excel(file_name, index=False, header=False)



    # print(f"Saved to: {file_path}")