"""Load supported tabular files from the raw data directory into DataFrames."""

from pathlib import Path
from typing import Dict, Optional, Union

import pandas as pd

from src.config import RAW_DATA_DIR


SUPPORTED_EXTENSIONS = {".csv", ".tsv", ".xlsx", ".xls", ".json", ".parquet"}


def load_file(path: Union[str, Path]) -> Dict[str, pd.DataFrame]:
    """Load one supported source file, returning ``table_name: DataFrame`` pairs.

    Excel workbooks with multiple sheets produce one DataFrame per sheet. Sheet
    names are appended to the workbook stem when a workbook has multiple sheets.
    """
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type {suffix!r}: {file_path}")

    if suffix == ".csv":
        return {file_path.stem: pd.read_csv(file_path, sep=None, engine="python")}
    if suffix == ".tsv":
        return {file_path.stem: pd.read_csv(file_path, sep="\t")}
    if suffix in {".xlsx", ".xls"}:
        sheets = pd.read_excel(file_path, sheet_name=None)
        if len(sheets) == 1:
            return {file_path.stem: next(iter(sheets.values()))}
        return {f"{file_path.stem}__{sheet}": frame for sheet, frame in sheets.items()}
    if suffix == ".json":
        try:
            frame = pd.read_json(file_path)
        except ValueError:
            frame = pd.read_json(file_path, lines=True)
        return {file_path.stem: frame}
    return {file_path.stem: pd.read_parquet(file_path)}


def load_all_data(
    data_dir: Optional[Union[str, Path]] = None,
) -> Dict[str, pd.DataFrame]:
    """Load supported files in ``data_dir`` (defaults to ``data/raw``).

    The returned dictionary is keyed by filename stem. Unsupported file types
    are skipped so unrelated files in the raw folder do not stop profiling.
    """
    folder = Path(data_dir) if data_dir is not None else RAW_DATA_DIR
    if not folder.exists():
        raise FileNotFoundError(f"Raw data directory does not exist: {folder}")

    loaded: Dict[str, pd.DataFrame] = {}
    for file_path in sorted(folder.iterdir()):
        if not file_path.is_file() or file_path.name.startswith("~$"):
            continue
        if file_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        for name, frame in load_file(file_path).items():
            if name in loaded:
                raise ValueError(f"Duplicate table name {name!r}; check input filenames/sheets")
            loaded[name] = frame
    return loaded
