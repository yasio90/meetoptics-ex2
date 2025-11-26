import json
import re
from pathlib import Path
from rich.console import Console
from rich.table import Table
from typing import TypedDict, Tuple, List, Literal, Optional, Dict, Any, Union

# --- Constants ---
INPUT_FILE = Path("data") / "products.json"

# List of specs we want to extract and analyze.
SPECS_TO_ANALYZE = [
    "Wavelength range",
    "Aperture dimension",
    "Spatial resolution",
    "Accuracy (Absolute)",
    "Phase and Intensity sampling",
]
SPECS_TO_ANALYZE = [spec.lower() for spec in SPECS_TO_ANALYZE]

# The spec we will use to sort the final table.
SORT_BY_SPEC = "Spatial resolution".lower()


# --- Data Schemas (TypedDicts) ---

class ParsedText(TypedDict):
    """For specs that are purely textual or unparsable."""
    type: Literal["text"]
    raw: str
    value: str

class ParsedNumber(TypedDict):
    """For specs that contain a single numeric value."""
    type: Literal["number"]
    raw: str
    value: float
    unit: Optional[str]
    qualifier: Optional[str]
    extra: Optional[str]


class ParsedRange(TypedDict):
    """For specs that define a numeric range (e.g., '400 - 1100 nm')."""
    type: Literal["range"]
    raw: str
    value: Tuple[float, float]
    unit: Optional[str]
    extra: Optional[str]

    
class ParsedDimension(TypedDict):
    """For specs with multiple dimensions (e.g., '5.02 x 3.75 mm²')."""
    type: Literal["dimension"]
    raw: str
    value: List[float]
    unit: Optional[str]
    extra: Optional[str]

# A Union type for convenience, representing any possible parsed result
ParsedResult = Union[ParsedText, ParsedNumber, ParsedRange, ParsedDimension]


# --- Pre-compiled Regex Patterns ---

# Pattern for ranges, e.g., "400 - 1100 nm"
# Captures two numbers and the trailing unit.
RE_RANGE = re.compile(r"(\d+\.?\d*)\s*-\s*(\d+\.?\d*)\s*(.*)")

# Pattern for dimensions, e.g., "5.02 x 3.75 mm²" or "182 x 136"
# Captures multiple numbers separated by 'x' and the trailing unit.
RE_DIMENSION = re.compile(r"(\d+\.?\d*)\s*(?:x|×)\s*(\d+\.?\d*(?:\s*(?:x|×)\s*\d+\.?\d*)*)\s*(.*)")

# Pattern for single numbers with optional qualifiers, e.g., "< 2 nm RMS", "~ 450 g"
# Captures the qualifier (<, >, ~), the number, and the unit.
RE_NUMBER = re.compile(r"([<~>]?)\s*(\d+\.?\d*)\s*(.*)")

# Pattern to find and separate parenthetical "extra" text from a unit string.
RE_EXTRA = re.compile(r"(.*?)\s*\((.*)\)")


def parse_spec_value(raw_value: str) -> ParsedResult:
    """
    Parses a raw spec string into a structured TypedDict.
    It tries to match the value against regex patterns in a specific order.
    """

    def _extract_extra(unit_str: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
        """Helper to separate the unit from parenthetical 'extra' text."""
        if not unit_str:
            return None, None
        
        extra_match = RE_EXTRA.match(unit_str)
        if extra_match:
            # Return the part before the parenthesis as the unit, and the part inside as extra
            return extra_match.group(1).strip() or None, extra_match.group(2).strip() or None
        
        # If no parenthesis, the whole string is the unit and there's no extra
        return unit_str.strip() or None, None

    # --- Try to match a RANGE ---
    # I realized that there is one product with two ranges in one spec, but I gave up on this case
    match = RE_RANGE.match(raw_value)
    if match:
        try:
            val1 = float(match.group(1))
            val2 = float(match.group(2))
            unit, extra = _extract_extra(match.group(3))
            return ParsedRange(type="range", raw=raw_value, value=(val1, val2), unit=unit, extra=extra)
        except (ValueError, IndexError):
            pass # Fall through if conversion fails

    # --- Try to match a DIMENSION ---
    match = RE_DIMENSION.match(raw_value)
    if match:
        try:
            all_numbers_str = f"{match.group(1)} {match.group(2)}"
            values = [float(n) for n in re.findall(r"\d+\.?\d*", all_numbers_str)]
            unit, extra = _extract_extra(match.group(3))
            return ParsedDimension(type="dimension", raw=raw_value, value=values, unit=unit, extra=extra)
        except (ValueError, IndexError):
            pass

    # --- Try to match a single NUMBER ---
    match = RE_NUMBER.match(raw_value)
    if match:
        try:
            qualifier = match.group(1).strip() or None
            value = float(match.group(2))
            unit, extra = _extract_extra(match.group(3))
            return ParsedNumber(
                type="number", raw=raw_value, value=value, unit=unit, qualifier=qualifier, extra=extra
            )
        except (ValueError, IndexError):
            pass

    # --- Fallback to TEXT ---
    return ParsedText(type="text", raw=raw_value, value=raw_value.strip())


def main():
    """Main function to orchestrate the analysis and display of product data."""
    raw_data = load_data(INPUT_FILE)
    processed_data = process_data(raw_data)
    
    # The key lambda fetches the numeric value, defaulting to negative infinity for missing values.
    processed_data.sort(
        key=lambda p: get_sort_value(p["specs"].get(SORT_BY_SPEC.lower())) or -float('inf'),
        reverse=True
    )
    
    print(f"\nDisplaying data for {len(processed_data)} products, sorted by '{SORT_BY_SPEC}' (descending).")
    display_table(processed_data)
    
    for product in processed_data:
        if product["product_code"] == "SID4 UHR":
            print(product)
            break
    


def load_data(file_path: Path) -> dict:
    """Loads the product data from the JSON file."""
    print(f"Loading data from {file_path}...")
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"Error: The file {file_path} was not found.")
        exit(1)
    except json.JSONDecodeError:
        print(f"Error: Could not decode JSON from {file_path}.")
        exit(1)


def process_data(products: dict) -> List[Dict[str, Any]]:
    """
    Processes the raw product data, parsing the specs we want to analyze.
    """
    processed_list = []
    for product_code, details in products.items():
        product_info = {"product_code": product_code, "specs": {}}
        
        # new dictionary with all keys lowercased for reliable, case-insensitive lookups.
        specs_lower = {k.lower(): v for k, v in details.get("Specs", {}).items()}

        for spec_name in SPECS_TO_ANALYZE:
            raw_value = specs_lower.get(spec_name.lower())
            
            if isinstance(raw_value, str):
                product_info["specs"][spec_name.lower()] = parse_spec_value(raw_value)
        
        processed_list.append(product_info)
    return processed_list


def get_sort_value(parsed_result: Optional[ParsedResult]) -> Optional[float]:
    """
    Extracts a sortable numeric value from a parsed result dictionary.
    Returns None if a numeric value cannot be determined.
    """
    if not parsed_result:
        return None

    # For ranges and dimensions, we sort by the first value in the list/tuple.
    # I just din't want to complicate the sorting logic further.
    if parsed_result["type"] in ("range", "dimension"):
        if parsed_result["value"]:
            return parsed_result["value"][0]
    elif parsed_result["type"] == "number":
        return parsed_result["value"]
    
    return None


def display_table(data: List[Dict[str, Any]]):
    """
    Uses the 'rich' library to display the analyzed data in a formatted table.
    """
    if not data:
        print("No data to display.")
        return

    console = Console()
    table = Table(title="Wavefront Sensor Product Analysis", show_header=True, header_style="bold magenta")

    table.add_column("Product Code", style="cyan", no_wrap=True)
    for spec_name in SPECS_TO_ANALYZE:
        table.add_column(spec_name.title(), justify="right")

    for product in data:
        # We display the raw, original string for maximum readability.
        row_data = [
            product["product_code"],
            *[product["specs"].get(spec, {}).get("raw", "N/A") for spec in SPECS_TO_ANALYZE]
        ]
        table.add_row(*row_data)

    console.print(table)


if __name__ == "__main__":
    main()
